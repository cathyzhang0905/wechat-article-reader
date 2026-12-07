---
name: wechat-article-reader
description: Reads public WeChat Official Account articles (mp.weixin.qq.com links, 微信公众号文章) as clean Markdown with title, account, author and publish date, with no login, token or extra packages. Use when the user shares an mp.weixin.qq.com link, asks to read, summarize, translate, quote or save a WeChat / 公众号 article, or asks what WeChat public accounts say about a topic ("看看公众号上怎么说", "搜一下微信文章", "微信上有没有相关文章"). Web fetch tools usually cannot open these links; this skill can.
summary: Read any public WeChat article from its link, as clean Markdown with title, account and date. No login, no token, nothing to install. Also saves articles as Markdown files with images.
version: 2.0.0
tags: [wechat, weixin, chinese, research, markdown, web-reading, obsidian]
keywords: [wechat article, 微信公众号, 公众号文章, mp.weixin.qq.com, read wechat link, wechat to markdown, chinese research, save wechat article]
use_cases:
  - Summarize or translate a WeChat article from its link
  - Research what Chinese practitioners write about a topic on WeChat public accounts
  - Save WeChat articles as Markdown files, with images, into Obsidian or a notes folder
---

# wechat-article-reader

WeChat articles (`mp.weixin.qq.com`) are where much of the Chinese-language internet
publishes, and most web fetch tools get an empty page or a block from them. This skill
reads them from the user's own machine and returns clean Markdown.

It needs Python 3.8+ and nothing else: no login, no token, no packages to install.

## Read an article

Run the script that ships with this skill (`wechat_article.py`, next to this file):

```bash
python3 wechat_article.py "https://mp.weixin.qq.com/s/XXXXXXXX"
```

The output starts with the title, account name, author, publish time (Beijing time) and
link, then the article as Markdown: headings, bold, lists, quotes, code, tables and links
to other articles are kept.

| Option | What it does |
|---|---|
| several links at once | `python3 wechat_article.py LINK1 LINK2 LINK3` reads them in turn |
| `--max-chars N` | Cut each article in the output after N characters (default 30000; `0` = whole article). Saved files always keep the whole article |
| `--images` | Keep image links in the text (left out by default; the header says how many images there are) |
| `--save FOLDER` | Also save each article as `DATE TITLE.md` in that folder |
| `--download-images` | With `--save`: download the images next to the file, so they still show offline and in Obsidian |
| `--json` | JSON instead of Markdown, for further processing |
| `--delay SECONDS` | Pause between articles (default 1.5) |

## Research a topic on WeChat

When the user asks what WeChat public accounts say about something:

1. Search the web with the topic plus `site:mp.weixin.qq.com`, in Chinese unless the user
   asks otherwise.
2. Pick the 3 to 5 most relevant `mp.weixin.qq.com` links. Prefer recent ones and accounts
   that write first-hand about the topic.
3. Read them in one run: `python3 wechat_article.py LINK1 LINK2 LINK3 --max-chars 8000`
4. Answer from what the articles say. Name the account and date for each point and give
   the link, so the user can check.

Articles often link to earlier articles by the same account; those links are kept in the
output and can be read the same way.

## Save articles to notes

```bash
python3 wechat_article.py "LINK" --save "~/Documents/wechat" --download-images
```

Use this when the user wants to keep an article (Obsidian, a notes folder, an archive).
WeChat blocks its images on other sites, so `--download-images` is what makes them show
(up to 200 images per article). A different article with the same date and title is saved
under a numbered name; saving the same link again updates its file.
Ask the user where to save if they haven't said.

## How to use it well

- Pass the link exactly as the user gave it. Short links (`/s/XXXX`) and long ones
  (`/s?__biz=...&mid=...`) both work; put the link in quotes.
- For a summary, the default length is fine. For translation or close reading of a long
  article, use `--max-chars 0`.
- Read at most about 10 articles in one go. WeChat puts a human check in front of
  networks that ask too fast; the script already pauses between articles.
- Quote the article faithfully and say which account published it and when. Don't present
  an account's opinion as fact.
- Only links on `mp.weixin.qq.com` are accepted. For any other site use the normal web tools.

## When something goes wrong

The script says what happened in plain words. Tell the user the reason; don't retry in a loop.

| Message | What to do |
|---|---|
| "asking for a human check (环境异常)" | Too many requests from this network. Wait a few minutes and try once more, or ask the user to paste the text |
| "The author has deleted this article" / "taken this article down" | Nothing to read. Say so |
| "temporary preview link … expired" | Ask for the permanent link (Share → Copy link in WeChat) |
| "page without article text" | Followers-only, paid or not an article. Ask the user to paste the text |
| "only its caption text is available" | An image, video or audio post: the script returns the caption, not the media |
| "Couldn't reach WeChat" | Network problem on the user's machine. Try again later |

## What it does not do

- It reads public articles only: nothing behind a login, no comments, no read counts.
- It does not search inside WeChat itself; topic research goes through normal web search.
- It does not follow an account or list its new posts.

## Privacy

The script runs on the user's machine and contacts only WeChat's own servers
(`mp.weixin.qq.com` for articles, WeChat's image hosts for `--download-images`), and
refuses a redirect to anywhere else. It sends no account, cookie or personal data, and
keeps no history.
