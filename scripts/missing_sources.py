#!/usr/bin/env python3
"""公式サイトから自動収集した新商品（sources ブランチの sources.json）のうち、まだ載っていないものを一覧にする。
使い方: python3 scripts/missing_sources.py            … sources ブランチを取得して照合
        python3 scripts/missing_sources.py FILE.json  … 手元のファイルで照合
同じ商品かどうかは、商品ページのURLか、記号・全半角をそろえた商品名で判断する。
「再発売」だけの商品は [再発売] と付けて分けて出す（新作ではないので、載せなくてよい）。"""
import json, re, subprocess, sys, unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def key(t):
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", t or "").lower())


def load(path):
    d = json.loads(path.read_text(encoding="utf-8"))
    return d["items"] if isinstance(d, dict) else d


def rows(source, items):
    """収集データを (商品名, URL, 事実の一覧) にそろえる。"""
    for i in items:
        if "lines" in i:        # ケンエレファント：お知らせ1ページに複数の商品が並ぶ
            L = i["lines"]
            for n in range(1, len(L)):
                if "発売予定" in L[n]:
                    rest = L[n:n + 3]
                    url = next((x for x in rest if x.startswith("http")), i.get("article", ""))
                    yield L[n - 1], url, [x for x in rest if not x.startswith("http")]
        elif i.get("url"):
            name = i.get("name") or re.split(r"[｜|]", i.get("title", ""))[0]
            yield re.split(r"[｜|]", name)[0].strip(), i["url"], i.get("facts", [])


def main():
    if len(sys.argv) > 1:
        raw = Path(sys.argv[1]).read_text(encoding="utf-8")
    else:
        subprocess.run(["git", "fetch", "-q", "--depth", "1", "origin", "sources"], cwd=ROOT, check=True)
        raw = subprocess.run(["git", "show", "FETCH_HEAD:sources.json"], cwd=ROOT, check=True,
                             capture_output=True, text=True, encoding="utf-8").stdout
    listed = load(ROOT / "data/seed.json") + load(ROOT / "data/gacha.json")
    urls = {u.rstrip("/") for i in listed for u in (i.get("official_url"), i.get("source_url")) if u}
    names = {key(i["name"]) for i in listed}
    new, again = [], []
    for source, v in json.loads(raw)["sources"].items():
        found = list(rows(source, v.get("items", [])))
        print(f"[{source}] 取得{'成功' if v.get('ok') else '失敗（この会社は公式サイトを直接確認すること）'}・{v.get('checked_at', '日時不明')}・{len(found)}件")
        for name, url, facts in found:
            k = key(name)
            if url.rstrip("/") in urls or not k or k in names:
                continue
            near = [i["name"] for i in listed if len(k) >= 6 and (k in key(i["name"]) or key(i["name"]) in k and len(key(i["name"])) >= 6)]
            (again if "再発売" in " ".join(facts) else new).append((source, name, url, facts, sorted(set(near))))
    print(f"\n未掲載の新作: {len(new)}件")
    for source, name, url, facts, near in new:
        print(f"- [{source}] {name}\n    {url}\n    {' / '.join(facts)[:400]}")
        if near:
            print(f"    ※名前が近い掲載済み商品: {'、'.join(near[:3])}（同じ商品なら追加しない）")
    print(f"\n[再発売] {len(again)}件（追加不要）: " + "、".join(a[1] for a in again))


if __name__ == "__main__":
    main()
