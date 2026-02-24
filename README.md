# RSS 自动阅读与总结脚本

自动抓取 RSS 源的最新文章，使用千问 AI 进行总结，并通过飞书机器人推送。

## 功能特性

1. 解析 OPML 文件提取 RSS 链接
2. 抓取过去 24 小时内更新的文章
3. **智能筛选 AI 相关文章**
4. 调用千问 API 进行智能总结
5. 通过飞书 Webhook 发送精美格式的消息
6. 使用 db.json 记录已推送链接，防止重复推送

## 安装步骤

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置环境变量

创建 `.env` 文件或在命令行设置环境变量：

```bash
# 千问 API Key (必需)
export QWEN_API_KEY="your_qwen_api_key_here"

# 飞书 Webhook URL (可选，脚本中已有默认值)
export FEISHU_WEBHOOK_URL="https://open.feishu.cn/open-apis/bot/v2/hook/your_webhook_url"
```

### 3. 获取千问 API Key

1. 访问 [阿里云百炼平台](https://bailian.console.aliyun.com/)
2. 开通服务并创建 API Key
3. 将 API Key 设置到环境变量 `QWEN_API_KEY`

### 4. 准备 OPML 文件

确保 `hn-popular-blogs-2025.opml` 文件与脚本在同一目录。

## 使用方法

### 方式一：直接运行

```bash
python rss_reader.py
```

### 方式二：设置环境变量后运行

```bash
QWEN_API_KEY="your_key" python rss_reader.py
```

### 方式三：配置定时任务

使用 cron 定时执行：

```bash
# 编辑 crontab
crontab -e

# 添加以下内容（每天 9:00 执行）
0 9 * * * cd /path/to/script && /usr/bin/python3 rss_reader.py >> rss_reader.log 2>&1
```

## 输出示例

飞书机器人将收到格式如下的消息：

```
🤖 AI 技术文章日报

发现了 15 篇 AI 相关新文章

---

### 1. 文章标题

🔗 链接: https://example.com/article
✍️ 作者: 作者名
📅 时间: 2025-02-24T10:30:00

💡 核心要点:
文章讨论了...。作者提出了...。这项研究有助于...

📖 专业术语:
• **Term1**: 解释内容
• **Term2**: 解释内容
---
```

## 文件说明

| 文件 | 说明 |
|------|------|
| `rss_reader.py` | 主脚本文件 |
| `hn-popular-blogs-2025.opml` | RSS 订阅源配置文件 |
| `db.json` | 已推送文章记录（自动生成） |
| `requirements.txt` | Python 依赖包列表 |

## AI 筛选关键词

脚本会自动筛选包含以下关键词的文章：

**通用术语**: AI, machine learning, deep learning, neural network
**模型架构**: transformer, GPT, LLaMA, Claude, diffusion model, LLM
**技术概念**: prompt engineering, fine-tuning, RLHF, attention mechanism
**应用领域**: computer vision, NLP, conversational AI, generative AI
**框架工具**: PyTorch, TensorFlow, Hugging Face, langchain

可在 `rss_reader.py` 的 `AIArticleFilter.AI_KEYWORDS` 中自定义。

## 配置参数

可以在 `main()` 函数中修改以下参数：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `OPML_FILE` | `hn-popular-blogs-2025.opml` | OPML 文件路径 |
| `DB_FILE` | `db.json` | 数据库文件路径 |
| `hours` | `24` | 抓取过去多少小时内的文章 |
| `max_articles` | `20` | 每次最多处理多少篇文章 |

## 注意事项

1. **API 费用**: 千问 API 按调用量收费，建议合理设置定时任务频率
2. **网络环境**: 确保服务器能访问 RSS 源和阿里云 API
3. **飞书限流**: 飞书 Webhook 有频率限制，建议不要过于频繁调用
4. **文章数量**: 默认每次最多处理 20 篇文章，可根据需要调整

## 常见问题

### Q: 如何获取千问 API Key？
A: 访问 https://bailian.console.aliyun.com/ 开通服务并创建 API Key

### Q: 如何创建飞书机器人 Webhook？
A: 在飞书群组中添加自定义机器人，获取 Webhook URL

### Q: 脚本报错 "No module named 'dashscope'"？
A: 运行 `pip install -r requirements.txt` 安装依赖

### Q: 如何只抓取特定源？
A: 编辑 OPML 文件，保留需要的 RSS 源即可

### Q: 如何调整 AI 筛选条件？
A: 修改 `AIArticleFilter.AI_KEYWORDS` 列表

## 许可证

MIT License
