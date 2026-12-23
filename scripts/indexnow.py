#!/usr/bin/env python3
"""更新したページを IndexNow（Bing など）に知らせる。使い方: indexnow.py [--all]
引数なしなら直前のコミットで変わったページだけ。Google は IndexNow 非対応なので sitemap.xml で見つけてもらう。"""
import json, re, subprocess, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOST, KEY = "gacha-navi.pages.dev", "15d0c6044092a7a483150cd159a666e5"   # KEY は公開してよい値（/<KEY>.txt と一致していればよい）


def main() -> int:
    if "--all" in sys.argv:
        urls = re.findall(r"<loc>(.*?)</loc>", (ROOT / "sitemap.xml").read_text(encoding="utf-8"))
    else:
        out = subprocess.run(["git", "diff", "--name-only", "--diff-filter=AM", "HEAD~1", "HEAD"], cwd=ROOT,
                             capture_output=True, text=True).stdout.split()
        paths = [p[:-5] for p in out if p.endswith(".html") and p != "404.html"]
        urls = [f"https://{HOST}/" + ("" if p == "index" else "guide/" if p == "guide/index" else p) for p in paths]
    if not urls:
        print("[indexnow] 対象なし")
        return 0
    body = json.dumps({"host": HOST, "key": KEY, "keyLocation": f"https://{HOST}/{KEY}.txt", "urlList": urls[:10000]}).encode()
    req = urllib.request.Request("https://api.indexnow.org/indexnow", data=body, headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(f"[indexnow] {len(urls)}件を通知 HTTP {r.status}")
    except Exception as e:  # 通知の失敗でデータ更新全体を失敗させない
        print(f"[indexnow] 通知できませんでした: {e} {getattr(e, 'read', lambda: b'')()[:200]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
