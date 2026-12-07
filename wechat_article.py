#!/usr/bin/env python3
"""Read public WeChat Official Account articles (mp.weixin.qq.com) as clean Markdown.

No login, no token, no extra packages: Python 3.8+ standard library only.

    python3 wechat_article.py "https://mp.weixin.qq.com/s/XXXX"
    python3 wechat_article.py URL1 URL2 --max-chars 8000
    python3 wechat_article.py URL --save ~/Notes/wechat --download-images
    python3 wechat_article.py URL --json

It only ever contacts WeChat's own article and image hosts.
"""
import argparse
import gzip
import html as htmllib
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urlsplit

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
# WeChat sometimes puts a human check in front of one browser type but not another.
FALLBACK_AGENT = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
                  "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1")
CAPTCHA_MARKS = ("wappoc_appmsgcaptcha", "环境异常", "完成验证后即可继续访问")
ARTICLE_HOST = "mp.weixin.qq.com"
IMAGE_HOST_ENDINGS = (".qpic.cn", ".qlogo.cn")
TIMEOUT = 20
BEIJING = timezone(timedelta(hours=8))
MAX_PAGE_BYTES = 30 * 1024 * 1024
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGES_SAVED = 200
BODY_ID = re.compile(r"""\bid\s*=\s*["']?js_content(?=["'\s>])""")   # the article container, however it is quoted


def is_article_host(host):
    return host == ARTICLE_HOST


def is_image_host(host):
    return host.endswith(IMAGE_HOST_ENDINGS)

# What WeChat shows instead of the article, and what to tell the user.
BLOCK_PAGES = [
    (CAPTCHA_MARKS,
     "WeChat is asking for a human check (\"环境异常\") because of too many requests from this "
     "network. Wait a few minutes and try again, or ask the user to paste the article text."),
    (("该内容已被发布者删除", "此内容已被发布者删除"),
     "The author has deleted this article."),
    (("此内容因违规无法查看", "此内容被投诉且经审核涉嫌侵权", "该内容因违规无法查看"),
     "WeChat has taken this article down, so it can no longer be read."),
    (("此账号已被屏蔽", "此帐号已被屏蔽", "该公众号已被封禁", "此帐号已自主注销", "此账号已自主注销"),
     "This account is blocked or closed, so its articles can no longer be read."),
    (("链接已过期", "临时链接已失效"),
     "This is a temporary preview link and it has expired. Ask for the article's permanent share link."),
    (("参数错误",),
     "WeChat says the link is malformed (\"参数错误\"). Copy the full link again from the article's share menu."),
]


class ReadError(Exception):
    pass


# ───────────────────────── fetching ─────────────────────────

def clean_url(raw):
    """Accept what people actually paste: missing scheme, &amp;, trailing punctuation."""
    url = htmllib.unescape(raw.strip().strip("<>\"'“”‘’"))
    url = url.rstrip("，。；、）)】》」.,;")
    if url.startswith("//"):
        url = "https:" + url
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    if url.lower().startswith("http://"):
        url = "https://" + url[7:]
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if not is_article_host(host) or parts.username or parts.password:
        raise ReadError(f"Not a WeChat article link (host is \"{host or '?'}\"). "
                        "This tool only reads links on mp.weixin.qq.com.")
    return url


class GuardedRedirects(urllib.request.HTTPRedirectHandler):
    """Every redirect hop must stay on https and on an allowed host."""

    def __init__(self, allowed):
        self.allowed = allowed

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urlsplit(newurl)
        if parts.scheme != "https" or not self.allowed((parts.hostname or "").lower()):
            raise ReadError("WeChat tried to send this request to another site; stopped for safety.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_get(url, allowed=is_article_host, referer=None, limit=MAX_PAGE_BYTES, agent=USER_AGENT):
    parts = urlsplit(url)
    if parts.scheme != "https" or not allowed((parts.hostname or "").lower()):
        raise ReadError("Refusing to contact a host this tool doesn't know.")
    headers = {"User-Agent": agent, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
    if referer:
        headers["Referer"] = referer
    opener = urllib.request.build_opener(GuardedRedirects(allowed))
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=headers)
            with opener.open(req, timeout=TIMEOUT) as resp:
                data = resp.read(limit + 1)
                if len(data) > limit:
                    raise ReadError("The page is unexpectedly large; gave up.")
                if data[:2] == b"\x1f\x8b":
                    data = gzip.decompress(data)
                return data, resp.geturl(), resp.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                raise ReadError(f"WeChat says this page doesn't exist (HTTP {e.code}). Check the link.")
            last = f"HTTP {e.code}"
        except ReadError:
            raise
        except Exception as e:   # timeouts, DNS, resets
            last = e.__class__.__name__
        if attempt < 2:
            time.sleep(1.5 * (attempt + 1))
    raise ReadError(f"Couldn't reach WeChat ({last}). Check the network connection and try again.")


# ───────────────────────── HTML → Markdown ─────────────────────────

VOID = {"br", "img", "hr", "input", "meta", "link", "wbr", "source", "area", "col", "embed"}
SKIPPED = {"script", "style", "noscript", "template", "iframe", "button", "select", "textarea"}
BLOCKS = {"p", "div", "section", "figure", "figcaption", "article", "header", "footer",
          "table", "dl", "dt", "dd", "center", "fieldset"}
BOLD_STYLE = re.compile(r"font-weight\s*:\s*(bold|bolder|[6-9]00)", re.I)
HIDDEN_STYLE = re.compile(r"display\s*:\s*none", re.I)
KEPT = re.compile("\x00(\\d+)\x00")


class Done(Exception):
    pass


class BodyParser(HTMLParser):
    """Turns the article container (id="js_content") into Markdown."""

    def __init__(self, container_id, with_images):
        super().__init__(convert_charrefs=True)
        self.container_id = container_id
        self.with_images = with_images
        self.stack = []        # open elements inside the container
        self.images = []
        self.result = None
        self.kept = []         # code, stored verbatim so later clean-up can't change it
        self.header_done = False

    # every open element collects its own text, then hands it to its parent when it closes
    def _open(self, tag, kind, extra=None):
        self.stack.append({"tag": tag, "kind": kind, "buf": [], "extra": extra})

    def _write(self, text):
        if self.stack:
            self.stack[-1]["buf"].append(text)

    def _in(self, kind):
        return any(e["kind"] == kind for e in self.stack)

    def _keep(self, text):
        self.kept.append(text)
        return f"\x00{len(self.kept) - 1}\x00"

    def _lists(self):
        return [e for e in self.stack if e["kind"] == "list"]

    def _close_open(self, kinds, stop_kinds):
        """HTML lets <li>, <td> and <tr> end without a closing tag: close the open one first."""
        for el in reversed(self.stack):
            if el["kind"] in stop_kinds:
                return
            if el["kind"] in kinds:
                while self.stack and self._close() is not el:
                    pass
                return

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if not self.stack:
            if a.get("id") == self.container_id:
                self._open(tag, "root")
            return
        if self._in("skip"):
            if tag not in VOID:
                self._open(tag, "skip")
            return
        style = a.get("style") or ""
        if tag == "br":
            self._write("\n")
        elif tag == "hr":
            self._write("\n\n---\n\n")
        elif tag == "img":
            src = a.get("data-src") or a.get("src") or ""
            if src.startswith("//"):
                src = "https:" + src
            if src.startswith("http") and not re.search(r"[\s()<>]", src):
                self.images.append(src)
                if self.with_images:
                    self._write(f"\n\n![image {len(self.images)}]({src})\n\n")
        elif tag in VOID:
            pass
        elif tag in SKIPPED or HIDDEN_STYLE.search(style):
            self._open(tag, "skip")
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._open(tag, "heading", max(2, int(tag[1])))
        elif tag in ("strong", "b") or (tag in ("span", "font") and BOLD_STYLE.search(style)):
            self._open(tag, "bold")
        elif tag == "a":
            self._open(tag, "link", a.get("href") or "")
        elif tag == "blockquote":
            self._open(tag, "quote")
        elif tag == "pre":
            self._open(tag, "pre")
        elif tag == "code":
            self._open(tag, "code")
        elif tag in ("ul", "ol"):
            self._open(tag, "list", 0)
        elif tag == "li":
            self._close_open(("item",), ("list", "root"))
            self._open(tag, "item")
        elif tag == "tr":
            self._close_open(("row",), ("table", "root"))
            self._open(tag, "row")
        elif tag in ("td", "th"):
            self._close_open(("cell",), ("row", "table", "root"))
            self._open(tag, "cell")
        elif tag == "table":
            self._open(tag, "table")
        elif tag in BLOCKS:
            self._open(tag, "block")
        else:
            self._open(tag, "inline")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack and self.stack[-1]["tag"] == tag:
            self._close()

    def handle_endtag(self, tag):
        if tag in VOID or not any(e["tag"] == tag for e in self.stack):
            return
        while self.stack:
            if self._close()["tag"] == tag:
                break

    def handle_data(self, data):
        if not self.stack or self._in("skip"):
            return
        data = data.replace("\x00", "")
        if self._in("pre"):
            self._write(data)
        else:
            self._write(re.sub(r"[ \t\r\n\f\v]+", " ", data))

    def _close(self):
        el = self.stack.pop()
        text, kind, tag = "".join(el["buf"]), el["kind"], el["tag"]
        if kind == "skip":
            out = ""
        elif kind == "heading":
            title = " ".join(text.replace("**", "").split())
            out = f"\n\n{'#' * el['extra']} {title}\n\n" if title else ""
        elif kind == "bold":
            core = text.strip()
            if core and "\n" not in core and "**" not in core and not self._in("bold") \
                    and not self._in("heading") and not self._in("pre") and not self._in("code"):
                lead = text[:len(text) - len(text.lstrip())]
                tail = text[len(text.rstrip()):]
                out = f"{lead}**{core}**{tail}"
            else:
                out = text
        elif kind == "link":
            label, href = " ".join(text.split()), el["extra"].strip()
            if href.startswith("//"):
                href = "https:" + href
            if href.startswith("http") and label and "![" not in text and label != href \
                    and not re.search(r"[\s()<>]", href) and not self._in("pre") and not self._in("code"):
                out = f"[{label}]({href})"
            else:
                out = text
        elif kind == "quote":
            lines = tidy(text).split("\n")
            out = "\n\n" + "\n".join(("> " + l) if l else ">" for l in lines) + "\n\n" if text.strip() else ""
        elif kind == "pre":
            code = KEPT.sub(lambda m: self.kept[int(m.group(1))].strip("`"), text).replace("\xa0", " ").strip("\n")
            fence = "`" * max(3, max((len(run) for run in re.findall(r"`+", code)), default=0) + 1)
            out = "\n\n" + self._keep(f"{fence}\n{code}\n{fence}") + "\n\n" if code.strip() else ""
        elif kind == "code":
            core = text.strip()
            if self._in("pre") or not core or "\n" in core or "`" in core or "\x00" in core:
                out = text
            else:
                out = text.replace(core, self._keep(f"`{core}`"), 1)
        elif kind == "list":
            out = f"\n\n{text}\n\n" if not self._lists() else f"{text}\n"
        elif kind == "item":
            body = tidy(text).replace("\n", "\n  ")
            owner = next((e for e in reversed(self.stack) if e["kind"] == "list"), None)
            mark = "-"
            if owner is not None and owner["tag"] == "ol":
                owner["extra"] += 1
                mark = f"{owner['extra']}."
            out = f"\n{mark} {body}" if body else ""
        elif kind == "cell":
            out = " " + " ".join(tidy(text).split()).replace("|", "\\|") + " |"
        elif kind == "row":
            out = f"\n|{text}" if text.strip() else ""
            if out and not self.header_done:
                out += "\n|" + "---|" * max(1, text.count(" |"))
                self.header_done = True
        elif kind == "table":
            self.header_done = False
            out = f"\n\n{text.strip()}\n\n"
        elif kind == "block":
            out = f"\n\n{text}\n\n"
        else:
            out = text
        if self.stack:
            self._write(out)
        else:
            self.result = out
            raise Done()
        return el

    def finish(self):
        """For pages whose container never closes."""
        try:
            while self.stack:
                self._close()
        except Done:
            pass
        return self.result or ""

    def restore(self, text):
        """Put the code back, repeating a quote or list prefix on every line of a code block."""
        def block(m):
            prefix = m.group(1)
            return "\n".join((prefix + line) if line else prefix.rstrip() for line in self.kept[int(m.group(2))].split("\n"))
        text = re.sub("(?m)^([ >]*)\x00(\\d+)\x00$", block, text)
        return KEPT.sub(lambda m: self.kept[int(m.group(1))], text)


def tidy(text):
    text = text.replace("\xa0", " ").replace("​", "").replace("﻿", "")
    keep = []
    for line in text.split("\n"):
        bare = re.sub(r"\*\*( ?)\*\*", r"\1", line.strip())   # editors split one bold run into many spans
        bare = re.sub(r" {2,}", " ", bare)
        indent = len(line) - len(line.lstrip(" "))
        # only list items and their continuation lines are ever indented by two or more
        keep.append(" " * (indent - indent % 2) + bare if indent >= 2 and bare else bare)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(keep)).strip()


def body_markdown(page, with_images):
    marker = BODY_ID.search(page)
    if not marker:
        return "", []
    start = page.rfind("<", 0, marker.start())
    parser = BodyParser("js_content", with_images)
    try:
        parser.feed(page[start:])
        parser.close()
        text = parser.finish()
    except Done:
        text = parser.result or ""
    return parser.restore(tidy(text)), parser.images


# ───────────────────────── metadata ─────────────────────────

def first(page, *patterns):
    for pattern in patterns:
        m = re.search(pattern, page, re.S)
        if m and m.group(1).strip():
            return m.group(1).strip()
    return ""


def js_unescape(value):
    value = re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), value)
    value = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), value)
    return htmllib.unescape(value.replace("\\n", "\n").replace('\\"', '"').replace("\\'", "'"))


def metadata(page):
    meta = lambda prop: htmllib.unescape(first(
        page, rf'<meta\s+property="{prop}"\s+content="([^"]*)"', rf'<meta\s+name="{prop}"\s+content="([^"]*)"'))
    title = meta("og:title") or htmllib.unescape(re.sub(r"<[^>]+>", "", first(
        page, r'id="activity-name"[^>]*>(.*?)</h1>')))
    account = js_unescape(first(page, r'var nickname = htmlDecode\("([^"]*)"\)',
                                r'id="js_name"[^>]*>\s*([^<]+)'))
    stamp = first(page, r'var ct = "(\d{9,11})"', r"var ct = '(\d{9,11})'", r'"create_time"\s*:\s*"?(\d{9,11})')
    published = ""
    if stamp:
        published = datetime.fromtimestamp(int(stamp), BEIJING).strftime("%Y-%m-%d %H:%M")
    else:
        published = first(page, r"createTime = '([^']+)'")
    return {
        "title": " ".join(title.split()),
        "account": account.strip(),
        "author": meta("author").strip(),
        "published": published,
        "description": js_unescape(meta("og:description")).strip(),
        "kind": first(page, r'var item_show_type = "?(\d+)'),
    }


KINDS = {"5": "video post", "7": "audio post", "8": "image post", "10": "short text post", "11": "repost"}


def load_page(url, agent):
    data, final_url, _ = http_get(url, agent=agent)
    page = data.decode("utf-8-sig", errors="replace")
    # only look for "blocked" wording when there is no article on the page
    return page, final_url if BODY_ID.search(page) else final_url + page[:200000]


def read_article(raw_url, with_images=False):
    url = clean_url(raw_url)
    page, probe = load_page(url, USER_AGENT)
    if any(mark in probe for mark in CAPTCHA_MARKS):
        time.sleep(2)
        page, probe = load_page(url, FALLBACK_AGENT)
    for needles, message in BLOCK_PAGES:
        if any(n in probe for n in needles):
            raise ReadError(message)
    info = metadata(page)
    text, images = body_markdown(page, with_images)
    note = ""
    if not text:
        kind = KINDS.get(info["kind"])
        if info["description"] and (kind or info["title"]):
            text = info["description"]
            note = (f"This is a{'n' if (kind or 'x')[0] in 'aei' else ''} {kind or 'non-article post'}: "
                    "only its caption text is available, not the media.")
        else:
            raise ReadError("WeChat returned a page without article text. The link may be for followers "
                            "only, expired, or not an article. Ask the user to paste the text instead.")
    elif "js_pay_preview" in page or "pay_preview_wrp" in page:
        note = "This is a paid article: only the free preview part is included."
    info.update(url=url, text=text, images=images, note=note, chars=len(text))
    if not info["title"]:
        info["title"] = text.split("\n", 1)[0][:60]
    return info


# ───────────────────────── output ─────────────────────────

def cut(text, limit):
    if not limit or len(text) <= limit:
        return text, False
    end = text.rfind("\n", int(limit * 0.8), limit)
    return text[: end if end > 0 else limit].rstrip(), True


def as_markdown(info, limit, for_file=False):
    text, was_cut = cut(info["text"], limit)
    head = [f"# {info['title']}", ""]
    for label, key in (("Account", "account"), ("Author", "author"), ("Published", "published")):
        if info[key]:
            head.append(f"- {label}: {info[key]}" + (" (Beijing time)" if key == "published" else ""))
    head.append(f"- Link: {info['url']}")
    if not for_file:
        size = f"- Length: {info['chars']:,} characters"
        if info["images"]:
            size += f", {len(info['images'])} images"
        head.append(size)
    if info["note"]:
        head.append(f"- Note: {info['note']}")
    out = "\n".join(head) + "\n\n" + text
    if was_cut:
        out += (f"\n\n[Cut here: showing the first {len(text):,} of {info['chars']:,} characters. "
                "Run again with --max-chars 0 for the whole article.]")
    return out


WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"{p}{n}" for p in ("COM", "LPT") for n in range(1, 10)}


def safe_name(title):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", title)
    name = " ".join(name.split())[:80].strip(" .") or "wechat-article"
    return "_" + name if name.split(".")[0].upper() in WINDOWS_RESERVED else name


def image_extension(url, content_type):
    fmt = (re.search(r"wx_fmt=(\w+)", url) or re.search(r"/mmbiz_(\w+)/", url))
    ext = (fmt.group(1) if fmt else content_type.split("/")[-1].split(";")[0]).lower()
    return {"jpeg": "jpg", "svg+xml": "svg"}.get(ext, ext if ext in ("jpg", "png", "gif", "webp", "svg") else "jpg")


def free_path(folder, stem, link):
    """The file for this article: reuse it when it already holds the same link, never overwrite another article."""
    for n in range(1, 100):
        name = stem if n == 1 else f"{stem} ({n})"
        path = folder / f"{name}.md"
        if path.is_symlink() or (folder / f"{name}.assets").is_symlink():
            raise ReadError(f"Won't save over a symbolic link: {path}")
        if not path.exists():
            return name, path
        try:
            if f"- Link: {link}\n" in path.read_text(encoding="utf-8", errors="replace")[:4000]:
                return name, path
        except OSError:
            pass
    raise ReadError("Too many saved articles share this title; choose another folder.")


def save_article(info, folder, download):
    folder = Path(folder).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    stem, path = free_path(folder, safe_name(f"{info['published'][:10]} {info['title']}".strip()), info["url"])
    text, saved, failed = info["text"], 0, 0
    if download and info["images"]:
        image_dir = folder / f"{stem}.assets"
        image_dir.mkdir(exist_ok=True)
        failed = max(0, len(info["images"]) - MAX_IMAGES_SAVED)
        for n, src in enumerate(info["images"][:MAX_IMAGES_SAVED], 1):
            try:
                data, _, ctype = http_get(src, allowed=is_image_host, referer="https://mp.weixin.qq.com/",
                                          limit=MAX_IMAGE_BYTES)
                target = image_dir / f"{n:03d}.{image_extension(src, ctype)}"
                if target.is_symlink():
                    raise ReadError("symbolic link")
                target.write_bytes(data)
                text = text.replace(f"({src})", f"({quote(image_dir.name + '/' + target.name)})")
                saved += 1
            except (ReadError, OSError):
                failed += 1
    path.write_text(as_markdown(dict(info, text=text), 0, for_file=True) + "\n", encoding="utf-8")
    return path, saved, failed


def main():
    p = argparse.ArgumentParser(
        description="Read public WeChat Official Account articles (mp.weixin.qq.com) as Markdown.")
    p.add_argument("urls", nargs="+", metavar="URL", help="one or more WeChat article links")
    p.add_argument("--max-chars", type=int, default=30000, metavar="N",
                   help="cut each article in the output after N characters (default 30000; 0 = no limit). "
                        "Saved files always keep the whole article")
    p.add_argument("--images", action="store_true", help="keep image links in the text")
    p.add_argument("--save", metavar="FOLDER", help="also save each article as a Markdown file in FOLDER")
    p.add_argument("--download-images", action="store_true",
                   help="with --save: download the images next to the file so they still show offline")
    p.add_argument("--json", action="store_true", help="print JSON instead of Markdown")
    p.add_argument("--delay", type=float, default=1.5, metavar="SECONDS",
                   help="pause between articles (default 1.5)")
    args = p.parse_args()
    if args.max_chars < 0:
        p.error("--max-chars can't be negative")
    if args.download_images and not args.save:
        p.error("--download-images needs --save FOLDER")
    if not 0 <= args.delay <= 60:
        p.error("--delay must be between 0 and 60 seconds")

    urls = list(dict.fromkeys(args.urls))
    results, failures = [], 0
    for n, raw in enumerate(urls):
        if n:
            time.sleep(args.delay)
        try:
            info = read_article(raw, with_images=args.images or bool(args.save))
            if args.save:
                path, saved, failed = save_article(info, args.save, args.download_images)
                info["saved_to"] = str(path)
                info["images_saved"], info["images_failed"] = saved, failed
                if not args.images:    # the file keeps images; the chat output stays text-only
                    info["text"] = re.sub(r"\n*!\[image \d+\]\([^)]*\)\n*", "\n\n", info["text"]).strip()
                    info["chars"] = len(info["text"])
            results.append(info)
        except ReadError as e:
            failures += 1
            results.append({"url": raw, "error": str(e)})
        except Exception as e:   # never show a traceback to the user
            failures += 1
            results.append({"url": raw, "error": f"Unexpected problem while reading this page "
                                                 f"({e.__class__.__name__}: {e})."})

    if args.json:
        for r in results:
            if "text" in r:
                r["text"], r["cut"] = cut(r["text"], args.max_chars)
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        blocks = []
        for r in results:
            if "error" in r:
                blocks.append(f"❌ Couldn't read {r['url']}\n   {r['error']}")
                continue
            block = as_markdown(r, args.max_chars)
            if r.get("saved_to"):
                extra = ""
                if args.download_images:
                    extra = f" ({r['images_saved']} images saved" + \
                            (f", {r['images_failed']} not saved and still point to WeChat" if r["images_failed"] else "") + ")"
                block += f"\n\n[Saved to {r['saved_to']}{extra}]"
            blocks.append(block)
        print("\n\n════════════════════════════════════════\n\n".join(blocks))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        sys.exit(130)
