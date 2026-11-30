#!/usr/bin/env python3
"""
静的ページ生成（SEO用） — fetch_gacha.py の後に実行

  - items/<id>.html     商品ごとの個別ページ（検索流入用）
  - sitemap.xml / robots.txt
  - index.html          全商品へのリンク一覧（クローラー用）と予備データを最新化

アフィリエイトIDやサイトURLは index.html 冒頭の CONFIG から読み取るので、
設定は今までどおり CONFIG の1か所だけで済みます。標準ライブラリのみで動作します。
"""
from __future__ import annotations

import html
import json
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "index.html"
DATA = ROOT / "data" / "gacha.json"
ITEMS_DIR = ROOT / "items"

esc = lambda s: html.escape(str(s if s is not None else ""), quote=True)


# ------------------------------------------------------------------ CONFIG 読み取り
def read_config(src: str) -> dict:
    def grab(key: str, default: str = "") -> str:
        m = re.search(rf'\b{key}\s*:\s*"([^"]*)"', src)
        return m.group(1) if m else default

    vc = re.search(r'valuecommerce\s*:\s*\{\s*sid\s*:\s*"([^"]*)"\s*,\s*pid\s*:\s*"([^"]*)"', src)
    return {
        "site_name": grab("siteName", "ガチャ新作カレンダー＆コンプ予約ナビ"),
        "site_url": grab("siteUrl", "https://gacha-navi.pages.dev").rstrip("/"),
        "rakuten": grab("rakutenAffiliateId"),
        "amazon": grab("amazonTag"),
        "vc_sid": vc.group(1) if vc else "",
        "vc_pid": vc.group(2) if vc else "",
        "comp_suffix": grab("compSuffix", "コンプ"),
        "ga4": grab("ga4Id"),
    }


# ------------------------------------------------------------------ リンク生成（index.html と同じ規則）
def keyword_of(item: dict, cfg: dict) -> str:
    base = re.sub(r"全\s*\d+\s*種", "", item.get("search_keyword") or item["name"]).strip()
    return f"{base} {cfg['comp_suffix']}".strip()


def rakuten_url(item, cfg):
    target = "https://search.rakuten.co.jp/search/mall/" + urllib.parse.quote(keyword_of(item, cfg)) + "/"
    if not cfg["rakuten"]:
        return target
    t = urllib.parse.quote(target, safe="")
    return f"https://hb.afl.rakuten.co.jp/hgc/{cfg['rakuten']}/?pc={t}&m={t}"


def amazon_url(item, cfg):
    q = {"k": keyword_of(item, cfg)}
    if cfg["amazon"]:
        q["tag"] = cfg["amazon"]
    return "https://www.amazon.co.jp/s?" + urllib.parse.urlencode(q)


def yahoo_url(item, cfg):
    target = "https://shopping.yahoo.co.jp/search?p=" + urllib.parse.quote(keyword_of(item, cfg))
    if not (cfg["vc_sid"] and cfg["vc_pid"]):
        return target
    return ("https://ck.jp.ap.valuecommerce.com/servlet/referral?sid=" + cfg["vc_sid"] + "&pid=" + cfg["vc_pid"]
            + "&vc_url=" + urllib.parse.quote(target, safe=""))


MAPS = "https://www.google.com/maps/search/?api=1&query="
STORE_CHAINS = [  # Googleマップで検索する専門店チェーン（index.html の #stores と揃える）
    ("ガシャポンバンダイオフィシャルショップ", "ガシャポンバンダイオフィシャルショップ"),
    ("ガシャポンのデパート", "ガシャポンのデパート"),
    ("ガチャガチャの森", "ガチャガチャの森"),
    ("#C-pla", "C-pla カプセルトイ"),
]


def where_section(item: dict, cfg: dict) -> str:
    name = item["name"]
    base = re.sub(r"全\s*\d+\s*種", "", item.get("search_keyword") or name).strip()
    btns = [f'<a class="main" target="_blank" rel="noopener" href="{MAPS}{urllib.parse.quote("ガチャガチャ専門店")}">🗺 近くのガチャ専門店を地図で見る</a>']
    official = ""
    if item["maker"] == "バンダイ":
        # 公式検索は複数語だと0件になるため、いちばん長い語（作品名やシリーズ名）1語で検索。seed.json に gashapon_keyword を書けば優先
        kw = item.get("gashapon_keyword") or max(base.split(), key=len)
        q = urllib.parse.quote(kw)
        official = (f'<p>バンダイの商品は、公式サイトの「ガシャポンどこ？」で取扱店を調べられます。'
                    f'公式専門店の「ガシャポンバンダイオフィシャルショップ」はバンダイの新商品をすべて扱っています。</p>')
        btns.insert(0, f'<a class="main" target="_blank" rel="noopener" href="https://gashapon.jp/products/result.php?free={q}">ガシャポン公式で取扱店を調べる</a>')
    btns += [f'<a target="_blank" rel="noopener" href="{MAPS}{urllib.parse.quote(q)}">{esc(label)}</a>' for label, q in STORE_CHAINS]
    return f"""<section class="where" id="where">
    <h2>{esc(name)}はどこで売ってる？</h2>
    {official}
    <p>カプセルトイの設置状況はお店ごとに違い、発売直後は売り切れも多いです。お店で回したい人は、近くのガチャガチャ専門店をGoogleマップでチェックしてみてください（スマホなら現在地のまわりが表示されます）。</p>
    <div class="store-btns">{''.join(btns)}</div>
    <p class="note">見つからない・何度回してもダブる…という場合は、全種コンプセットが確実です。</p>
    <a class="shop rakuten wide" rel="sponsored noopener" target="_blank" href="{esc(rakuten_url(item, cfg))}">楽天で全種コンプセットを探す →</a>
  </section>"""


MAKER_OFFICIAL = {
    "タカラトミーアーツ": "https://www.takaratomy-arts.co.jp/items/gacha/",
    "キタンクラブ": "https://kitan.jp/products/",
    "ケンエレファント": "https://www.kenelephant.co.jp/",
    "ブシロードクリエイティブ": "https://capsule.bushiroad-creative.com/",
}


def official_link(item: dict) -> tuple[str, str] | None:
    """アフィリエイトなしのメーカー公式リンク。seed の official_url を優先"""
    if item.get("official_url"):
        return item["official_url"], "公式サイトで商品を見る"
    if item["maker"] == "バンダイ":
        base = re.sub(r"全\s*\d+\s*種", "", item.get("search_keyword") or item["name"]).strip()
        kw = max(base.split(), key=len) if base.split() else base
        return "https://gashapon.jp/products/result.php?free=" + urllib.parse.quote(kw), "ガシャポン公式で見る"
    if item["maker"] in MAKER_OFFICIAL:
        return MAKER_OFFICIAL[item["maker"]], "メーカー公式サイトで見る"
    return None


def expected_pulls(n: int) -> float:
    return n * sum(1 / i for i in range(1, n + 1))


def month_label(ym: str) -> str:
    y, m = ym.split("-")
    return f"{y}年{int(m)}月"


# ------------------------------------------------------------------ 個別ページ
PAGE_CSS = """
:root{--bg:#fff8f3;--ink:#2b2420;--sub:#7a6d65;--line:#f0e3da;--brand:#ff5a5f;--brand-d:#e0444a;--accent:#ffb400}
*{box-sizing:border-box}body{margin:0;font-family:"Hiragino Kaku Gothic ProN","Hiragino Sans","Noto Sans JP",Meiryo,sans-serif;background:var(--bg);color:var(--ink);line-height:1.7}
a{color:inherit}.wrap{max-width:760px;margin:0 auto;padding:0 14px}
.top{background:linear-gradient(135deg,#ff5a5f,#ff8a5b);color:#fff;padding:12px 0}
.top a{text-decoration:none;font-weight:bold}.top small{display:block;font-size:.7rem;opacity:.9}
.crumb{font-size:.75rem;color:var(--sub);margin:12px 0}.crumb a{color:var(--sub)}
.card{background:#fff;border:1px solid var(--line);border-radius:16px;overflow:hidden;box-shadow:0 2px 10px rgba(80,40,20,.07)}
.thumb{aspect-ratio:16/10;background:#fdeee6;display:flex;align-items:center;justify-content:center}
.thumb img{width:100%;height:100%;object-fit:contain;background:#fff}
.capsule{width:120px;height:120px;border-radius:50%;background:var(--accent);position:relative;overflow:hidden}
.capsule::after{content:"";position:absolute;left:0;right:0;bottom:0;height:50%;background:#fff}
.body{padding:16px}
h1{font-size:1.3rem;line-height:1.4;margin:4px 0 10px}
.badge{display:inline-block;font-size:.72rem;font-weight:bold;border-radius:6px;padding:2px 8px;background:var(--accent);color:#3a2a00;margin-right:4px}
table{width:100%;border-collapse:collapse;font-size:.88rem;margin:10px 0}
th,td{border-bottom:1px solid var(--line);padding:8px 6px;text-align:left;vertical-align:top}th{width:7em;color:var(--sub);font-weight:normal}
.dupe{background:#fff4e0;border-left:4px solid var(--accent);border-radius:8px;padding:10px 12px;font-size:.88rem;margin:12px 0}
.dupe strong{color:#b56b00}.market{color:#2bb5a0;font-weight:bold;font-size:.88rem}
.cta-copy{font-weight:bold;color:var(--brand-d);margin:14px 0 8px}
.shops{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px}
.shop{display:flex;flex-direction:column;align-items:center;justify-content:center;text-decoration:none;color:#fff;border-radius:12px;padding:10px 4px;font-weight:bold;font-size:.85rem;line-height:1.3;min-height:54px;text-align:center}
.shop small{font-weight:normal;font-size:.7rem;opacity:.9}.rakuten{background:#bf0000}.amazon{background:#232f3e}.amazon small{color:#ff9900;opacity:1}.yahoo{background:#ff0033}
.official-btn{display:block;text-align:center;margin-top:10px;border:1.5px solid var(--line);border-radius:12px;padding:10px;font-size:.85rem;font-weight:bold;text-decoration:none;background:#fffdfb}
.share{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 4px}.sns{border-radius:999px;padding:6px 14px;font-size:.8rem;font-weight:bold;text-decoration:none;color:#fff}.x{background:#000}.line{background:#06c755}.threads{background:#101010}.insta{background:linear-gradient(45deg,#f9ce34,#ee2a7b 50%,#6228d7);border:none;cursor:pointer;font-family:inherit}
.src{font-size:.75rem;color:var(--sub);text-align:right}
h2{font-size:1.05rem;margin:28px 0 10px}
.rel{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.rel a{display:block;background:#fff;border:1px solid var(--line);border-radius:12px;padding:10px;text-decoration:none;font-size:.85rem;line-height:1.4}
.rel a span{display:block;color:var(--sub);font-size:.72rem;margin-top:4px}
.where{background:#fff;border:1px solid var(--line);border-radius:16px;padding:14px 16px;margin-top:18px}
.where h2{margin:0 0 8px}.where p{font-size:.85rem;margin:0 0 10px}.where .note{color:var(--sub);font-size:.8rem;margin-top:12px}
.store-btns{display:flex;flex-wrap:wrap;gap:8px}
.store-btns a{border:1.5px solid var(--line);border-radius:999px;padding:6px 12px;font-size:.8rem;text-decoration:none;background:#fffdfb}
.store-btns a.main{background:var(--ink);color:#fff;border-color:var(--ink);font-weight:bold}
.shop.wide{display:block;margin-top:6px;padding:12px}
.back{display:block;text-align:center;margin:24px 0;background:var(--ink);color:#fff;text-decoration:none;border-radius:999px;padding:12px;font-weight:bold}
footer{background:#2b2420;color:#d9cdc5;font-size:.72rem;padding:20px 0 34px;margin-top:20px}footer p{margin:0 0 8px}
"""


def item_page(item: dict, items: list[dict], cfg: dict, today: datetime) -> str:
    site, name = cfg["site_url"], item["name"]
    url = f"{site}/items/{item['id']}"
    rel_label = item.get("release_label") or month_label(item["release"])
    kinds = f"全{item['kinds']}種" if item.get("kinds") else ""
    price = f"1回{item['price']}円" if item.get("price") else ""
    spec = "・".join(x for x in (kinds, price) if x)
    title = f"{name}｜{spec + '・' if spec else ''}{rel_label}発売｜ガチャ新作カレンダー"
    desc = (f"{item['maker']}のガチャ「{name}」（{rel_label}発売{('・' + spec) if spec else ''}）の情報まとめ。"
            f"{(item.get('description') or '')[:60]} どこで売ってるか（取扱店・近くの専門店）の探し方と、全種コンプセットの通販リンクを掲載。")
    img = item.get("image") or (item.get("market") or {}).get("image")
    og_img = img or f"{site}/og.png"
    now_ym = today.strftime("%Y-%m")
    badge = "予約受付中" if item["release"] > now_ym else ("今月発売" if item["release"] == now_ym else "発売中")

    rows = [("メーカー", esc(item["maker"])), ("ジャンル", esc(item["genre"])), ("発売時期", esc(rel_label)),
            ("価格", esc(f"1回{item['price']}円（税込）") if item.get("price") else "未発表"),
            ("種類", esc(kinds) if kinds else "未発表")]
    if item.get("lineup"):
        rows.append(("ラインナップ", esc("、".join(item["lineup"]))))
    table = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)

    dupe = ""
    if item.get("kinds") and item["kinds"] >= 2:
        p = expected_pulls(item["kinds"])
        cost = f"（約{round(p) * item['price']:,}円）" if item.get("price") else ""
        dupe = (f'<div class="dupe">自力で全{item["kinds"]}種そろえるには<strong>平均約{p:.1f}回</strong>{cost}かかる計算です。'
                f"ダブりが出る前に、全種コンプセットの価格と比べてみましょう。</div>")
    m = item.get("market") or {}
    mk = [f'{label} {m.get(k + "_count", 1)}件・{m[k + "_min_price"]:,}円〜'
          for k, label in (("rakuten", "楽天"), ("yahoo", "Yahoo!")) if m.get(k + "_min_price")]
    market = f'<p class="market">🛒 コンプセット出品中：{" ／ ".join(mk)}</p>' if mk else ""

    share_text = f"【{rel_label}発売】{name}（{item['maker']}）{spec}\nダブる前に全種コンプをチェック👇"
    x_url = "https://x.com/intent/post?" + urllib.parse.urlencode(
        {"text": share_text, "url": url, "hashtags": "ガチャガチャ,カプセルトイ,ガチャ新作"})
    line_url = "https://social-plugins.line.me/lineit/share?" + urllib.parse.urlencode({"url": url, "text": share_text})
    threads_url = "https://www.threads.com/intent/post?" + urllib.parse.urlencode({"text": share_text, "url": url})

    related = [i for i in items if i["id"] != item["id"] and (i["maker"] == item["maker"] or i["genre"] == item["genre"])]
    related.sort(key=lambda i: (i["maker"] != item["maker"], abs(int(i["release"].replace("-", "")) - int(item["release"].replace("-", "")))))
    rel_html = "".join(
        f'<a href="/items/{esc(i["id"])}">{esc(i["name"])}<span>{esc(i["maker"])}・{esc(i.get("release_label") or month_label(i["release"]))}</span></a>'
        for i in related[:6])

    ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "トップ", "item": site + "/"},
            {"@type": "ListItem", "position": 2, "name": item["maker"], "item": f"{site}/?maker={urllib.parse.quote(item['maker'])}"},
            {"@type": "ListItem", "position": 3, "name": name, "item": url},
        ],
    }
    ga = ""
    if cfg["ga4"]:
        ga = (f'<script async src="https://www.googletagmanager.com/gtag/js?id={esc(cfg["ga4"])}"></script>'
              f"<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments)}}gtag('js',new Date());gtag('config','{esc(cfg['ga4'])}');</script>")
    rel_attr = 'rel="sponsored noopener" target="_blank"'
    thumb = (f'<img src="{esc(img)}" alt="{esc(name)} 全種コンプセット" loading="lazy" referrerpolicy="no-referrer">'
             if img else '<div class="capsule"></div>')
    source = (f'<p class="src"><a href="{esc(item["source_url"])}" target="_blank" rel="noopener">情報元</a></p>'
              if item.get("source_url") else "")

    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{esc(url)}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="{esc(cfg['site_name'])}">
<meta property="og:title" content="{esc(name)}（{esc(rel_label)}発売）">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(url)}">
<meta property="og:image" content="{esc(og_img)}">
<meta name="twitter:card" content="{'summary' if img else 'summary_large_image'}">
<meta name="theme-color" content="#ff5a5f">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<style>{PAGE_CSS}</style>
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
{ga}
</head>
<body>
<div class="top"><div class="wrap"><a href="/">{esc(cfg['site_name'])}<small>今月・来月のカプセルトイ新作を、ダブる前にチェック</small></a></div></div>
<main class="wrap">
  <nav class="crumb"><a href="/">トップ</a> › <a href="/?maker={esc(urllib.parse.quote(item['maker']))}">{esc(item['maker'])}</a> › {esc(name)}</nav>
  <article class="card">
    <div class="thumb">{thumb}</div>
    <div class="body">
      <span class="badge">{badge}</span><span class="badge" style="background:#fbefe7;color:#7a6d65">{esc(item['genre'])}</span>
      <h1>{esc(name)}</h1>
      <p>{esc(item.get('description') or '')}</p>
      <table>{table}</table>
      {dupe}
      {market}
      <p class="cta-copy">回してダブる前に全種コンプを予約する →</p>
      <div class="shops">
        <a class="shop rakuten" {rel_attr} href="{esc(rakuten_url(item, cfg))}">楽天市場<small>コンプを探す</small></a>
        <a class="shop amazon" {rel_attr} href="{esc(amazon_url(item, cfg))}">Amazon<small>コンプを探す</small></a>
        <a class="shop yahoo" {rel_attr} href="{esc(yahoo_url(item, cfg))}">Yahoo!<small>コンプを探す</small></a>
      </div>
      {(lambda o: f'<a class="official-btn" href="{esc(o[0])}" target="_blank" rel="noopener">🔗 {esc(o[1])}</a>' if o else '')(official_link(item))}
      <div class="share"><a class="sns x" href="{esc(x_url)}" target="_blank" rel="noopener">𝕏</a><a class="sns line" href="{esc(line_url)}" target="_blank" rel="noopener">LINE</a><a class="sns threads" href="{esc(threads_url)}" target="_blank" rel="noopener">Threads</a><button class="sns insta" type="button" data-text="{esc(share_text)}" data-url="{esc(url)}" onclick="shareInsta(this)">Instagram</button></div>
      <script>
      function shareInsta(b){{var t=b.dataset.text,u=b.dataset.url;
        if(navigator.share){{navigator.share({{text:t,url:u}}).catch(function(){{}});return;}}
        var s=t+"\\n"+u;(navigator.clipboard?navigator.clipboard.writeText(s):Promise.reject()).then(function(){{alert("コピーしました。インスタのストーリーズのリンクスタンプやDMに貼り付けてください");}},function(){{prompt("このテキストをコピーしてください",s);}});}}
      </script>
      {source}
    </div>
  </article>
  {where_section(item, cfg)}
  {f'<h2>{esc(item["maker"])}・同ジャンルのガチャ</h2><div class="rel">{rel_html}</div>' if rel_html else ''}
  <a class="back" href="/">ガチャ新作カレンダーをすべて見る →</a>
</main>
<footer><div class="wrap">
  <p><b>PR</b> 当サイトはアフィリエイト広告（楽天アフィリエイト、Amazonアソシエイト、バリューコマース）を利用しています。Amazonのアソシエイトとして、当サイトは適格販売により収入を得ています。</p>
  <p>発売時期・価格・ラインナップは変更になる場合があります。最新情報は各メーカー公式サイトでご確認ください。コンプセットは販売店が独自に組んだセット商品です。</p>
  <p><a href="https://developers.rakuten.com/" target="_blank" rel="noopener">Supported by Rakuten Developers</a></p>
  <p>© {today.year} {esc(cfg['site_name'])}</p>
</div></footer>
</body>
</html>
"""


# ------------------------------------------------------------------ index.html 更新
def update_index(src: str, items: list[dict], data: dict) -> str:
    by_month: dict[str, list[dict]] = {}
    for it in sorted(items, key=lambda i: (i["release"], i["name"]), reverse=True):
        by_month.setdefault(it["release"], []).append(it)
    blocks = []
    for ym, its in by_month.items():
        links = "".join(f'<li><a href="items/{esc(i["id"])}">{esc(i["name"])}</a>（{esc(i["maker"])}）</li>' for i in its)
        blocks.append(f"<h3>{month_label(ym)}発売</h3><ul>{links}</ul>")
    link_html = "<!--ITEM_LINKS_START-->" + "".join(blocks) + "<!--ITEM_LINKS_END-->"
    src = re.sub(r"<!--ITEM_LINKS_START-->.*?<!--ITEM_LINKS_END-->", lambda _: link_html, src, flags=re.S)
    fallback = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    src = re.sub(r'(<script type="application/json" id="fallback-data">).*?(</script>)',
                 lambda m: m.group(1) + fallback + m.group(2), src, count=1, flags=re.S)
    return src


def write_if_changed(path: Path, text: str) -> bool:
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def main() -> int:
    today = datetime.now(JST)
    src = INDEX.read_text(encoding="utf-8")
    cfg = read_config(src)
    data = json.loads(DATA.read_text(encoding="utf-8"))
    items = [i for i in data.get("items", []) if i.get("id") and re.fullmatch(r"\d{4}-\d{2}", i.get("release", ""))]

    changed = 0
    keep = set()
    for it in items:
        p = ITEMS_DIR / f"{it['id']}.html"
        keep.add(p.name)
        # 日付（年）だけの差分で毎日書き換わらないよう、本文が変わったときだけ書く
        changed += write_if_changed(p, item_page(it, items, cfg, today))
    if ITEMS_DIR.exists():  # カタログから消えた商品のページは削除
        for p in ITEMS_DIR.glob("*.html"):
            if p.name not in keep:
                p.unlink()
                changed += 1

    site = cfg["site_url"]
    lastmod = (data.get("updated_at") or today.isoformat())[:10]
    urls = [f"  <url><loc>{site}/</loc><lastmod>{lastmod}</lastmod><changefreq>daily</changefreq><priority>1.0</priority></url>"]
    urls += [f"  <url><loc>{site}/items/{esc(i['id'])}</loc><changefreq>weekly</changefreq></url>" for i in items]
    sitemap = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(urls) + "\n</urlset>\n"
    changed += write_if_changed(ROOT / "sitemap.xml", sitemap)
    changed += write_if_changed(ROOT / "robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {site}/sitemap.xml\n")
    changed += write_if_changed(INDEX, update_index(src, items, data))

    print(f"[build_pages] 商品ページ {len(items)}件 / 変更ファイル {changed}件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
