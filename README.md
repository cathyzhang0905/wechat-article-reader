# wechat-article-reader

**Read WeChat Official Account articles (微信公众号文章) from your AI agent.** Paste an
`mp.weixin.qq.com` link and get clean Markdown back, with title, account, author and
publish date. No login, no token, nothing to install.

**让 AI 助手能读微信公众号文章。** 把 `mp.weixin.qq.com` 链接发给它，拿回干净的 Markdown，
带标题、公众号、作者和发布时间。不用登录，不用 token，不用装任何依赖。

Works as an [Agent Skill](https://agentskills.io) in Claude Code, Codex and other agents
that read `SKILL.md`, and as a plain command-line tool.

---

## Why / 为什么需要

When you give an AI agent a WeChat article link, it usually gets an empty page or a block:
WeChat refuses requests from data-centre servers. This skill reads the article **from your
own machine**, so WeChat answers as it would for a normal visit.

把公众号链接直接发给 AI，多数时候它读不到：微信会拦截来自机房服务器的请求。这个技能在**你自己的
电脑上**读取文章，微信会像对待普通访问一样返回内容。

## What it does / 能做什么

| | English | 中文 |
|---|---|---|
| 📖 Read | Any public article, as Markdown: headings, bold, lists, quotes, code, tables, links | 读任意公开文章，输出 Markdown，保留标题、加粗、列表、引用、代码、表格、链接 |
| 🏷 Details | Title, account, author, publish time | 标题、公众号、作者、发布时间 |
| 🔍 Research | Find articles on a topic with web search, read the best ones, answer with sources | 按话题搜公众号文章，读最相关的几篇，带出处回答 |
| 💾 Save | Save as a Markdown file with images downloaded, ready for Obsidian | 存成 Markdown 文件并下载图片，可直接放进 Obsidian |
| 🧱 Clear errors | Deleted, taken down, expired link, human check: says which one | 文章已删除、被下架、链接过期、触发验证，都会说清楚是哪种 |

## Install / 安装

Needs Python 3.8+. There are no packages to install.

```bash
# Option 1: the skills installer
npx skills add cathyzhang0905/wechat-article-reader

# Option 2: clone into your agent's skills folder (Claude Code shown)
git clone https://github.com/cathyzhang0905/wechat-article-reader ~/.claude/skills/wechat-article-reader
```

Upgrading from v1? The virtualenv, `setup.sh` and `article_cache.json` are no longer used
and can be deleted.

## Use it / 使用

Just ask your agent:

```
帮我总结这篇文章：https://mp.weixin.qq.com/s/xxxxxxxx
Translate this WeChat article into English: https://mp.weixin.qq.com/s/xxxxxxxx
看看公众号上最近怎么讨论 AI Agent 的定价
把这篇文章存到我的 Obsidian：https://mp.weixin.qq.com/s/xxxxxxxx
```

Or run it yourself:

```bash
python3 wechat_article.py "https://mp.weixin.qq.com/s/xxxxxxxx"
python3 wechat_article.py LINK1 LINK2 --max-chars 8000
python3 wechat_article.py LINK --save ~/Documents/wechat --download-images
python3 wechat_article.py LINK --json
```

| Option | What it does |
|---|---|
| `--max-chars N` | Cut each article in the output after N characters (default 30000; `0` = whole article). Saved files always keep the whole article |
| `--images` | Keep image links in the text |
| `--save FOLDER` | Also save each article as `DATE TITLE.md` |
| `--download-images` | With `--save`: download images next to the file (up to 200 per article) |
| `--json` | JSON output |
| `--delay SECONDS` | Pause between articles (default 1.5) |

## FAQ

**Does it need a WeChat account or a token? / 需要微信账号或 token 吗？**
No. It reads the public page, the same one a browser gets. / 不需要，读的就是浏览器能打开的公开页面。

**What can't it read? / 哪些读不了？**
Followers-only and paid content (you get the free preview), deleted or taken-down articles,
comments and read counts. / 仅粉丝可见和付费内容（只能读到试读部分）、已删除或被下架的文章、评论和阅读数。

**I got "环境异常" / a human check. / 提示「环境异常」怎么办？**
WeChat slows down networks that ask too fast. Wait a few minutes. The script already pauses
between articles and retries once as a different browser. / 微信会限制请求过快的网络，等几分钟再试。
脚本已经在每篇之间停顿，并会换一种浏览器标识重试一次。

**Does it send my data anywhere? / 会把我的数据发到别处吗？**
It contacts only WeChat's own servers, sends no cookie or account, and keeps no history. /
只访问微信自己的服务器，不带 cookie 和账号，不留历史记录。

**Can it follow an account and tell me what's new? / 能订阅公众号、每天告诉我有什么新文章吗？**
Not this skill; it reads links you give it. / 这个技能不做，它只读你给的链接。

---

## License

MIT

---

## About the builder

Built by **Cathy** ([@cathyzhang0905](https://github.com/cathyzhang0905)) — AI-native PM. Senior PM at DiDi, pivoting to AI-native product roles. I build tools at the intersection of [agent oversight](https://github.com/cathyzhang0905/agent-cockpit) and [personal information processing](https://github.com/cathyzhang0905).

Interested in **agent collaboration / vertical agents / AI PM workflows / eval methodology**? Open an issue or reach me at [@cathyzhang0905](https://github.com/cathyzhang0905).
