#!/usr/bin/env python3
"""
RSS 自动阅读与总结脚本
功能：
1. 解析 OPML 文件提取 RSS 链接
2. 抓取过去 24 小时内更新的文章
3. 筛选 AI 相关文章
4. 使用千问 API 总结文章
5. 通过飞书 Webhook 发送结果
6. 记录已推送的链接防止重复
"""

import os
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Optional
from urllib.parse import urlparse

import feedparser
import requests
import dashscope
from dashscope import Generation
import xml.etree.ElementTree as ET

# 北京时区（UTC+8）
BEIJING_TZ = timezone(timedelta(hours=8))


def format_beijing_time(dt: datetime) -> str:
    """将 datetime 转换为北京时间字符串"""
    if dt.tzinfo is None:
        # 如果没有时区信息，假设是 UTC 时间
        dt = dt.replace(tzinfo=timezone.utc)
    # 转换为北京时间
    beijing_dt = dt.astimezone(BEIJING_TZ)
    # 返回格式化的时间字符串
    return beijing_dt.strftime('%Y-%m-%d %H:%M:%S')


# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class OPMLParser:
    """解析 OPML 文件"""

    def __init__(self, opml_file: str):
        self.opml_file = opml_file

    def parse(self) -> List[Dict[str, str]]:
        """解析 OPML 文件，返回 RSS 源列表"""
        rss_feeds = []
        try:
            tree = ET.parse(self.opml_file)
            root = tree.getroot()

            # 查找所有 type="rss" 的 outline 元素
            for outline in root.findall('.//{http://www.w3.org/1999/02/22-rdf-syntax-ns#}outline[@type="rss"]'):
                xml_url = outline.get('xmlUrl')
                title = outline.get('title', outline.get('text', 'Unknown'))
                if xml_url:
                    rss_feeds.append({
                        'title': title,
                        'url': xml_url
                    })

            # 尝试不带命名空间的解析
            if not rss_feeds:
                for outline in root.findall('.//outline[@type="rss"]'):
                    xml_url = outline.get('xmlUrl')
                    title = outline.get('title', outline.get('text', 'Unknown'))
                    if xml_url:
                        rss_feeds.append({
                            'title': title,
                            'url': xml_url
                        })

            logger.info(f"从 OPML 文件中解析出 {len(rss_feeds)} 个 RSS 源")
            return rss_feeds

        except Exception as e:
            logger.error(f"解析 OPML 文件失败: {e}")
            return []


class ArticleFetcher:
    """抓取 RSS 文章"""

    def __init__(self):
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (compatible; RSS-Reader/1.0)'
        }

    def fetch_recent_articles(self, rss_feeds: List[Dict[str, str]], hours: int = 24) -> List[Dict]:
        """
        抓取指定时间内的文章
        :param rss_feeds: RSS 源列表
        :param hours: 过去多少小时内
        :return: 文章列表
        """
        articles = []
        cutoff_time = datetime.now() - timedelta(hours=hours)
        total_feeds = len(rss_feeds)

        for idx, feed in enumerate(rss_feeds, 1):
            # if idx >= 10:
            #     break
            logger.info(f"正在抓取 [{idx}/{total_feeds}]: {feed['title']}")
            try:
                response = requests.get(feed['url'], headers=self.headers, timeout=30)
                response.raise_for_status()

                parsed_feed = feedparser.parse(response.content)

                for entry in parsed_feed.entries:
                    # 获取发布时间
                    published = None
                    if hasattr(entry, 'published_parsed') and entry.published_parsed:
                        published = datetime(*entry.published_parsed[:6])
                    elif hasattr(entry, 'updated_parsed') and entry.updated_parsed:
                        published = datetime(*entry.updated_parsed[:6])

                    # 只保留指定时间内发布的文章
                    if published and published > cutoff_time:
                        # 获取文章内容
                        content = ""
                        if hasattr(entry, 'content') and entry.content:
                            content = entry.content[0].value if isinstance(entry.content, list) else entry.content
                        elif hasattr(entry, 'summary'):
                            content = entry.summary
                        elif hasattr(entry, 'description'):
                            content = entry.description

                        articles.append({
                            'title': entry.get('title', 'Untitled'),
                            'url': entry.get('link', ''),
                            'published': format_beijing_time(published),
                            'published_iso': published.isoformat(),  # 保留 ISO 格式用于比较
                            'author': entry.get('author', feed['title']),
                            'content': self._clean_html(content),
                            'source': feed['title']
                        })

            except Exception as e:
                logger.warning(f"抓取 {feed['title']} 失败: {e}")
                continue

        logger.info(f"共抓取到 {len(articles)} 篇文章")
        return articles

    def _clean_html(self, html_content: str) -> str:
        """清理 HTML 标签，保留纯文本"""
        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(html_content, 'html.parser')
            return soup.get_text(separator=' ', strip=True)[:5000]  # 限制长度
        except ImportError:
            import re
            return re.sub(r'<[^>]+>', ' ', html_content).strip()[:5000]


class AIArticleFilter:
    """筛选 AI 相关文章"""

    # AI 相关关键词列表
    AI_KEYWORDS = [
        # --- 通用 AI 与 核心概念 ---
        'artificial intelligence', 'machine learning', 'deep learning', 'AI',
        'neural network', 'neural networks', 'deep neural', 'AGI', 'ASI',
        'general intelligence', 'artificial consciousness',

        # --- 模型、架构与新兴技术 (2025-2026 热门) ---
        'transformer', 'GPT', 'LLaMA', 'Claude', 'Gemini', 'diffusion model',
        'large language model', 'LLM', 'foundation model', 'multimodal',
        'MoE', 'Mixture of Experts', 'LoRA', 'Qlora', 'VLA', 'VAM',
        'o1', 'o3', 'Reasoning Model', 'Scaling Law', 'Sora', 'Video Generation',
        'Long Context', 'Tokenization', 'World Model',

        # --- 技术术语与工程 ---
        'prompt engineering', 'fine-tuning', 'RLHF', 'reinforcement learning',
        'supervised learning', 'unsupervised learning', 'transfer learning',
        'attention mechanism', 'self-attention', 'semantic', 'embedding',
        'vector database', 'RAG', 'retrieval augmented', 'inference',
        'quantization', 'knowledge distillation', 'CoT', 'Chain of Thought',
        'In-context learning', 'Agentic Workflow',

        # --- 应用领域 ---
        'computer vision', 'natural language processing', 'NLP',
        'conversational AI', 'chatbot', 'generative AI', 'GenAI',
        'text generation', 'image generation', 'speech-to-text',
        'autonomous driving', 'embodied AI', 'humanoid robot',

        # --- 框架、工具与基础设施 ---
        'PyTorch', 'TensorFlow', 'Hugging Face', 'langchain', 'LlamaIndex',
        'vLLM', 'DeepSpeed', 'Ollama', 'TensorRT', 'FlashAttention',

        # --- 全球核心机构与模型品牌 (深度完善) ---
        # 顶级大厂/实验室
        'DeepSeek', 'OpenAI', 'Google DeepMind', 'Meta AI', 'Microsoft Research',
        'Anthropic', 'Mistral', 'Cohere', 'Perplexity', 'Grok', 'xAI',
        # 国内领军 (独角兽及大厂)
        'Qwen', 'Tongyi', 'Zhipu', 'GLM', 'Moonshot', 'Kimi', 'Baichuan',
        'StepFun', 'Minimax', '01.AI', 'Yi', 'DeepRoute', 'Tencent Hunyuan',
        'ByteDance', 'Doubao', 'Seedance', 'Baidu ERNIE', 'PaddlePaddle',
        # 算力与底层
        'Nvidia', 'CUDA', 'H100', 'B200', 'Blackwell', 'AMD Instinct', 'TSMC',

        # --- 中文补充 (防止部分源只写中文) ---
        '人工智能', '机器学习', '深度学习', '大模型', '多模态', '生成式AI',
        '神经网络', '强化学习', '提示工程', '算力', '智能体'
    ]

    def __init__(self):
        # 编译正则表达式，不区分大小写
        import re
        self.keyword_patterns = [
            re.compile(rf'\b{re.escape(keyword)}\b', re.IGNORECASE)
            for keyword in self.AI_KEYWORDS
        ]

    def is_ai_related(self, article: Dict) -> bool:
        """
        判断文章是否与 AI 相关
        :param article: 文章字典
        :return: True if AI related
        """
        # 合并标题、内容和来源进行判断
        text_to_check = f"{article.get('title', '')} {article.get('content', '')} {article.get('source', '')}".lower()

        # 检查是否包含任何 AI 关键词
        for pattern in self.keyword_patterns:
            if pattern.search(text_to_check):
                logger.debug(f"文章 '{article['title']}' 匹配关键词: {pattern.pattern}")
                return True

        return False

    def filter_articles(self, articles: List[Dict]) -> List[Dict]:
        """
        筛选出 AI 相关的文章
        :param articles: 文章列表
        :return: AI 相关的文章列表
        """
        ai_articles = [a for a in articles if self.is_ai_related(a)]
        logger.info(f"筛选出 {len(ai_articles)}/{len(articles)} 篇 AI 相关文章")
        return ai_articles


class ArticleSummarizer:
    """使用千问 API 总结文章"""

    def __init__(self, api_key: str):
        dashscope.api_key = api_key

    def summarize_article(self, article: Dict) -> Optional[Dict]:
        """
        调用千问 API 总结文章
        返回包含总结和术语解释的字典
        """
        prompt = f"""请总结以下文章，要求：
1. 用 3 句话概括文章的核心贡献或主要观点
2. 只列出文章中与 AI（人工智能）相关的专业术语并解释（中英文对照），包括但不限于：VLA、VAM、模型名称、LLM、多模态大模型、GPT、提示工程、微调、RLHF、计算机视觉、自然语言处理等。如果文章中没有 AI 相关术语，则返回空列表。

文章标题: {article['title']}
作者: {article['author']}
来源: {article['source']}
发布时间: {article['published']}

文章内容:
{article['content'][:8000]}

请以 JSON 格式返回，格式如下:
{{
    "summary": "三句话的核心贡献总结",
    "terms": [
        {{"term": "AI术语1", "explanation": "解释"}},
        {{"term": "AI术语2", "explanation": "解释"}}
    ]
}}
"""

        try:
            response = Generation.call(
                model='qwen-max',
                prompt=prompt,
                max_tokens=2000,
                result_format='message'
            )

            if response.status_code == 200:
                content = response.output.choices[0].message.content

                # 提取 JSON 部分
                import re
                json_match = re.search(r'\{[\s\S]*\}', content)
                if json_match:
                    result = json.loads(json_match.group())
                    return {
                        'summary': result.get('summary', content),
                        'terms': result.get('terms', [])
                    }
                else:
                    return {
                        'summary': content,
                        'terms': []
                    }
            else:
                logger.error(f"千问 API 调用失败: {response.message}")
                return {
                    'summary': f"API 调用失败: {response.message}",
                    'terms': []
                }

        except Exception as e:
            logger.error(f"总结文章失败 ({article['title']}): {e}")
            return {
                'summary': f"总结失败: {str(e)}",
                'terms': []
            }


class FeishuNotifier:
    """发送通知到飞书"""

    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url

    def send_message(self, articles: List[Dict]):
        """发送文章摘要到飞书"""
        if not articles:
            logger.info("没有新文章需要推送")
            return

        # 构建飞书卡片消息
        card = self._build_card(articles)

        try:
            response = requests.post(
                self.webhook_url,
                json=card,
                headers={'Content-Type': 'application/json'}
            )
            response.raise_for_status()
            logger.info(f"成功发送 {len(articles)} 篇文章到飞书")

        except Exception as e:
            logger.error(f"发送飞书消息失败: {e}")

    def _build_card(self, articles: List[Dict]) -> Dict:
        """构建飞书卡片消息格式"""
        # 只发送前 10 篇文章，避免消息过长
        display_articles = articles[:10]

        elements = []

        # 添加标题
        elements.append({
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": f"**🤖 AI 技术文章日报**\n\n发现了 {len(articles)} 篇 AI 相关新文章（以下展示前 {len(display_articles)} 篇）\n\n---\n"
            }
        })

        # 添加每篇文章
        for idx, article in enumerate(display_articles, 1):
            summary_data = article.get('summary_data', {})
            summary = summary_data.get('summary', '无总结')
            terms = summary_data.get('terms', [])

            # 构建术语说明
            terms_text = ""
            if terms:
                terms_text = "\n**📖 专业术语:**\n"
                for term_item in terms:
                    terms_text += f"• **{term_item.get('term', 'N/A')}**: {term_item.get('explanation', '')}\n"

            article_md = f"""
### {idx}. {article['title']}

**🔗 链接:** [{article['url']}]({article['url']})
**✍️ 作者:** {article['author']}
**📅 时间:** {article['published']}

**💡 核心要点:**
{summary}
{terms_text}
---
"""
            elements.append({
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": article_md
                }
            })

        # 如果有更多文章，添加提示
        if len(articles) > len(display_articles):
            elements.append({
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": f"\n\n...还有 {len(articles) - len(display_articles)} 篇文章未显示"
                }
            })

        return {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {
                        "tag": "plain_text",
                        "content": f"🤖 AI 技术文章 - {datetime.now().strftime('%Y-%m-%d')}"
                    },
                    "template": "blue"
                },
                "elements": elements
            }
        }


class SentDB:
    """管理已推送文章的数据库"""

    def __init__(self, db_file: str = "db.json"):
        self.db_file = db_file
        self.data = self._load()

    def _load(self) -> Dict:
        """加载数据库"""
        default_data = {'sent_urls': [], 'last_update': None}

        if os.path.exists(self.db_file):
            try:
                with open(self.db_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    # 确保数据结构正确
                    if not isinstance(data, dict):
                        logger.warning(f"数据库格式错误，使用默认数据")
                        return default_data
                    # 确保 sent_urls 键存在
                    if 'sent_urls' not in data:
                        data['sent_urls'] = []
                    # 确保 last_update 键存在
                    if 'last_update' not in data:
                        data['last_update'] = None
                    # 确保 sent_urls 是列表
                    if not isinstance(data['sent_urls'], list):
                        data['sent_urls'] = []
                    return data
            except json.JSONDecodeError as e:
                logger.warning(f"数据库 JSON 解析失败: {e}，使用默认数据")
                return default_data
            except Exception as e:
                logger.warning(f"加载数据库失败: {e}，使用默认数据")
                return default_data
        return default_data

    def _save(self):
        """保存数据库"""
        try:
            with open(self.db_file, 'w', encoding='utf-8') as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"保存数据库失败: {e}")

    def is_sent(self, url: str) -> bool:
        """检查文章是否已推送"""
        return url in self.data['sent_urls']

    def mark_sent(self, urls: List[str]):
        """标记文章为已推送"""
        self.data['sent_urls'].extend(urls)
        self.data['last_update'] = datetime.now().isoformat()
        self._save()

    def cleanup_old_entries(self, days: int = 30):
        """清理旧的记录，避免数据库无限增长"""
        cutoff = datetime.now() - timedelta(days=days)
        # 这里简化处理，只保留最近的 5000 条
        if len(self.data['sent_urls']) > 5000:
            self.data['sent_urls'] = self.data['sent_urls'][-5000:]
            self._save()


def main():
    """主函数"""

    # 配置参数
    OPML_FILE = "hn-popular-blogs-2025.opml"
    DB_FILE = "db.json"
    WEBHOOK_URL = os.getenv("FEISHU_WEBHOOK_URL")
    QWEN_API_KEY = os.getenv("QWEN_API_KEY")

    if not QWEN_API_KEY:
        logger.error("请设置 QWEN_API_KEY 环境变量")
        return

    logger.info("=" * 60)
    logger.info("RSS 自动阅读与总结脚本启动")
    logger.info("=" * 60)

    # 1. 解析 OPML 文件
    logger.info("步骤 1: 解析 OPML 文件...")
    parser = OPMLParser(OPML_FILE)
    rss_feeds = parser.parse()
    if not rss_feeds:
        logger.error("未找到任何 RSS 源")
        return

    # 2. 抓取最新文章
    logger.info("步骤 2: 抓取最新文章...")
    fetcher = ArticleFetcher()
    articles = fetcher.fetch_recent_articles(rss_feeds, hours=24)

    if not articles:
        logger.info("没有新文章")
        return

    # 3. 过滤已推送的文章
    logger.info("步骤 3: 过滤已推送文章...")
    sent_db = SentDB(DB_FILE)
    new_articles = [a for a in articles if not sent_db.is_sent(a['url'])]

    if not new_articles:
        logger.info("没有新文章需要处理")
        return

    logger.info(f"发现 {len(new_articles)} 篇新文章")

    # 4. 筛选 AI 相关文章
    logger.info("步骤 4: 筛选 AI 相关文章...")
    ai_filter = AIArticleFilter()
    ai_articles = ai_filter.filter_articles(new_articles)

    if not ai_articles:
        logger.info("没有 AI 相关文章")
        return

    logger.info(f"发现 {len(ai_articles)} 篇 AI 相关文章")

    # 5. 调用千问 API 总结文章
    logger.info("步骤 5: 使用千问 API 总结文章...")
    summarizer = ArticleSummarizer(QWEN_API_KEY)

    # 限制处理数量，避免 API 调用过多
    max_articles = 20
    articles_to_summarize = ai_articles[:max_articles]

    for idx, article in enumerate(articles_to_summarize, 1):
        logger.info(f"总结文章 [{idx}/{len(articles_to_summarize)}]: {article['title']}")
        summary_result = summarizer.summarize_article(article)
        article['summary_data'] = summary_result

    # 6. 发送到飞书
    logger.info("步骤 6: 发送到飞书...")
    notifier = FeishuNotifier(WEBHOOK_URL)
    notifier.send_message(articles_to_summarize)

    # 7. 标记为已推送
    logger.info("步骤 7: 更新数据库...")
    sent_db.mark_sent([a['url'] for a in articles_to_summarize])
    sent_db.cleanup_old_entries()

    logger.info("=" * 60)
    logger.info("脚本执行完成")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
