#!/usr/bin/env python3
"""
公式サイトの新商品情報を集めて sources.json に書き出す（定期タスクの下調べ用）。

方針:
  - 対象は、自動取得を禁止する記載が見当たらなかったサイトだけ（2026-12-10 確認）。
    gashapon.jp は利用条件で自動取得を禁止しているため、追加しないこと。
  - robots.txt に従う。リクエストは間隔を空け、詳細ページは新しいものだけ読む。
  - 保存するのは商品URL・商品名・発売時期や価格を含む短い行だけ（本文や画像は保存しない）。
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

UA = "gacha-navi-bot/1.0 (+https://gacha-navi.pages.dev)"
JST = timezone(timedelta(hours=9))
DELAY = 3
MAX_DETAILS = 15          # 1回の実行で読む詳細ページ数（サイトごと）
FACT = re.compile(r"発売|価格|円|全\s*\d+\s*種")
robots: dict[str, urllib.robotparser.RobotFileParser] = {}


class Page(HTMLParser):
    """リンク（URL, 表示文字）と、本文の行を取り出す"""

    def __init__(self, base: str):
        super().__init__()
        self.base, self.links, self.lines, self.title = base, [], [], ""
        self._skip, self._href, self._buf, self._in_title = 0, None, [], False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "a" and a.get("href"):
            self._href, self._buf = urllib.parse.urljoin(self.base, a["href"]), []
        elif tag == "img" and self._href and a.get("alt"):
            self._buf.append(a["alt"])

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self._skip = max(0, self._skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag == "a" and self._href:
            self.links.append((self._href, " ".join(self._buf).strip()))
            self._href = None

    def handle_data(self, data):
        text = " ".join(data.split())
        if not text or self._skip:
            return
        if self._in_title:
            self.title += text
            return
        self.lines.append(text)
        if self._href:
            self._buf.append(text)


def allowed(url: str) -> bool:
    u = urllib.parse.urlsplit(url)
    host = f"{u.scheme}://{u.netloc}"
    if host not in robots:
        rp = urllib.robotparser.RobotFileParser()
        req = urllib.request.Request(host + "/robots.txt", headers={"User-Agent": UA})
        # robots.txt が読めないサイトは取得しない
        with urllib.request.urlopen(req, timeout=30) as r:
            rp.parse(r.read().decode("utf-8", "replace").splitlines())
        robots[host] = rp
    return robots[host].can_fetch(UA, url)


def get(url: str) -> Page:
    if not allowed(url):
        raise RuntimeError(f"robots.txt で禁止: {url}")
    time.sleep(DELAY)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ja"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
        charset = r.headers.get_content_charset()
        final = r.geturl()
    if not charset:
        m = re.search(rb'charset=["\']?([\w-]+)', raw[:3000])
        charset = m.group(1).decode() if m else "utf-8"
    page = Page(final)
    page.feed(raw.decode(charset, "replace"))
    return page


def facts(page: Page) -> list[str]:
    out: list[str] = []
    for i, line in enumerate(page.lines):
        if FACT.search(line) and len(line) <= 80:
            # 「価格」だけの見出しなら、次の行の値も拾う
            if len(line) <= 8 and i + 1 < len(page.lines):
                line = f"{line} {page.lines[i + 1][:60]}"
            if line not in out:
                out.append(line)
    return out[:14]


def product_list(list_urls: list[str], pattern: str, old: dict) -> list[dict]:
    found: dict[str, str] = {}
    for url in list_urls:
        for href, text in get(url).links:
            href = href.split("#")[0]
            if re.search(pattern, href):
                found[href] = found.get(href) or text[:80]
    if not found:
        raise RuntimeError("商品リンクが見つかりません（ページ構造が違う可能性）")
    today = datetime.now(JST).strftime("%Y-%m-%d")
    items, budget = [], MAX_DETAILS
    for href, text in found.items():
        item = old.get(href) or {"url": href, "name": text, "first_seen": today}
        if "facts" not in item and budget:
            budget -= 1
            try:
                page = get(href)
                item.update(title=page.title[:100], facts=facts(page), fetched_at=today)
            except Exception as e:  # 1件の失敗で全体を止めない
                print(f"  詳細を読めません {href}: {e}", file=sys.stderr)
        items.append(item)
    return items


def kenele(old: dict) -> list[dict]:
    """ケンエレは「新商品はこちら」記事に数か月分がまとまっている"""
    top = get("https://kenelephant.co.jp/")
    article = next((h for h, t in top.links if "新商品" in t and "カプセルトイ" in t),
                   "https://kenelephant.co.jp/topics210325/")
    page = get(article)
    lines = [l for l in page.lines if len(l) <= 80]
    links = [(h, t[:80]) for h, t in page.links if re.search(r"kenelestore\.jp/products/", h)]
    if not links:
        raise RuntimeError("記事に商品リンクが見つかりません")
    return [{"article": article, "lines": lines[:400], "links": links}]


SOURCES = {
    "kitan": lambda old: product_list(["https://kitan.jp/products/"], r"^https://kitan\.jp/products/[^/?]+/$", old),
    "takaratomy_arts": lambda old: product_list(["https://www.takaratomy-arts.co.jp/items/gacha/"],
                                                r"takaratomy-arts\.co\.jp/items/item\.html\?", old),
    "kenelephant": kenele,
}


def main(path: str) -> int:
    try:
        with open(path, encoding="utf-8") as f:
            prev = json.load(f)["sources"]
    except (OSError, ValueError, KeyError):
        prev = {}
    result, ok = {}, 0
    for name, fn in SOURCES.items():
        old = {i["url"]: i for i in prev.get(name, {}).get("items", []) if "url" in i}
        now = datetime.now(JST).isoformat(timespec="seconds")
        try:
            items = fn(old)
            result[name] = {"ok": True, "checked_at": now, "items": items}
            ok += 1
            print(f"{name}: {len(items)}件")
        except Exception as e:
            result[name] = {"ok": False, "checked_at": now, "error": str(e),
                            "items": prev.get(name, {}).get("items", [])}
            print(f"{name}: 失敗 {e}", file=sys.stderr)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"sources": result}, f, ensure_ascii=False, indent=1)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "sources.json"))
