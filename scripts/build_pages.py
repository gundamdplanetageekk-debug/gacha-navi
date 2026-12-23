#!/usr/bin/env python3
"""
静的ページ生成（SEO用） — fetch_gacha.py の後に実行

  - items/<id>.html     商品ごとの個別ページ（検索流入用）
  - sitemap.xml / robots.txt
  - month/ maker/ theme/ guide/  まとめページと読み物（hubs.py）
  - index.html          まとめページへのリンクを最新化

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

import hubs
from catalog import MAKER_SLUGS, expected_pulls, item_text, norm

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
    <a class="shop rakuten wide" rel="sponsored noopener" target="_blank" href="{esc(rakuten_url(item, cfg))}">【PR】楽天で全種コンプセットを探す →</a>
  </section>"""


def official_link(item: dict) -> tuple[str, str] | None:
    """メーカー公式の商品個別ページが確認できたものだけ（トップページ等には飛ばさない）"""
    if item.get("official_url"):
        return item["official_url"], "公式サイトで商品を見る"
    return None


def month_label(ym: str) -> str:
    y, m = ym.split("-")
    return f"{y}年{int(m)}月"


# ------------------------------------------------------------------ 個別ページ


def item_page(item: dict, items: list[dict], cfg: dict, today: datetime, ctx: dict) -> str:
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
    selling = any((item.get("market") or {}).get(f"{s}_min_price") for s in ("rakuten", "yahoo"))
    badge = ("予約受付中" if selling else "発売予定") if item["release"] > now_ym else ("今月発売" if item["release"] == now_ym else "発売中")

    rows = [("メーカー", esc(item["maker"])), ("ジャンル", esc(item["genre"])), ("発売時期", esc(rel_label)),
            ("価格", esc(f"1回{item['price']}円（税込）") if item.get("price") else "未発表"),
            ("種類", esc(kinds) if kinds else "未発表")]
    if item.get("lineup"):
        rows.append(("ラインナップ", esc("、".join(item["lineup"]))))
    table = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)

    dupe = ""
    if item.get("kinds") and item["kinds"] >= 2:
        p = expected_pulls(item["kinds"])
        calc = f"/guide/complete?n={item['kinds']}" + (f"&amp;p={item['price']}" if item.get("price") else "")
        cost = f"（約{round(p * item['price'], -2):,.0f}円）" if item.get("price") else ""
        dupe = (f'<div class="dupe">自力で全{item["kinds"]}種そろえるには<strong>平均約{p:.1f}回</strong>{cost}かかる計算です。'
                f"ダブりが出る前に、全種コンプセットの価格と比べてみましょう。<br><a href='{calc}'>持っている種類を入れて計算する →</a></div>")
    m = item.get("market") or {}
    mk = [f'{label} {m.get(k + "_count", 1)}件・{m[k + "_min_price"]:,}円〜'
          for k, label in (("rakuten", "楽天"), ("yahoo", "Yahoo!")) if m.get(k + "_min_price")]
    market = f'<p class="market">🛒 コンプセット出品中：{" ／ ".join(mk)}</p>' if mk else ""

    share_text = f"【{rel_label}発売】{name}（{item['maker']}）{spec}\nダブる前に全種コンプをチェック👇"
    x_url = "https://x.com/intent/post?" + urllib.parse.urlencode(
        {"text": share_text, "url": url, "hashtags": "ガチャガチャ,カプセルトイ,ガチャ新作"})
    line_url = "https://social-plugins.line.me/lineit/share?" + urllib.parse.urlencode({"url": url, "text": share_text})
    threads_url = "https://www.threads.com/intent/post?" + urllib.parse.urlencode({"text": share_text, "url": url})

    mine = ctx["themes_of"].get(item["id"], set())
    ym = lambda i: int(i["release"][:4]) * 12 + int(i["release"][5:])
    def closeness(i):  # 同じ作品 → 同じメーカー → 同じジャンル の順に近いものを出す
        return (-len(mine & ctx["themes_of"].get(i["id"], set())), i["maker"] != item["maker"], i["genre"] != item["genre"],
                not i.get("image"), abs(ym(i) - ym(item)), i["name"])
    related = sorted((i for i in items if i["id"] != item["id"]), key=closeness)[:6]
    slug = MAKER_SLUGS.get(item["maker"])
    maker_href = f"/maker/{slug}" if f"maker/{slug}" in ctx["paths"] else f"/?maker={urllib.parse.quote(item['maker'])}"
    links = [(f"{month_label(item['release'])}発売のガチャ", f"/month/{item['release']}")]
    links += [(f"{item['maker']}の新作", maker_href)] if maker_href.startswith("/maker") else []
    links += [(f"{c['label']}のガチャ", f"/theme/{hubs.theme_slug(c)}") for c, h in ctx["themes"] if c["label"] in mine]
    rel_html = hubs.tiles(related)

    ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "トップ", "item": site + "/"},
            {"@type": "ListItem", "position": 2, "name": item["maker"], "item": site + maker_href},
            {"@type": "ListItem", "position": 3, "name": name, "item": url},
        ],
    }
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
<link rel="stylesheet" href="/assets/page.css">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>{cfg['ga_html']}
</head>
<body>
<div class="top"><div class="wrap"><a href="/">{esc(cfg['site_name'])}<small>ガチャ新作をダブる前にチェック</small></a></div></div>
<main class="wrap">
  <nav class="crumb"><a href="/">トップ</a> › <a href="{esc(maker_href)}">{esc(item['maker'])}</a> › {esc(name)}</nav>
  <article class="card">
    <div class="thumb">{thumb}</div>
    <div class="body">
      <span class="badge">{badge}</span><span class="badge" style="background:#fbefe7;color:#7a6d65">{esc(item['genre'])}</span>
      <h1>{esc(name)}</h1>
      <p>{esc(item.get('description') or '')}</p>
      <table>{table}</table>
      {dupe}
      {market}
      <p class="cta-copy"><span class="pr-tag">PR</span>回してダブる前に全種コンプを予約する →</p>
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
  <h2>あわせて見たいガチャ</h2>{rel_html}
  {hubs.pills(links)}
  <a class="back" href="/">ガチャ新作カレンダーをすべて見る →</a>
</main>
{hubs.footer(cfg)}
</body>
</html>
"""


# ------------------------------------------------------------------ index.html 更新
def update_index(src: str, nav: dict, today: datetime) -> str:
    """トップページの「まとめページ」リンク集と、今月・来月へのショートカットを最新にする"""
    now = today.strftime("%Y-%m")
    y0, m0 = today.year, today.month
    y, m = today.year + today.month // 12, today.month % 12 + 1
    have = {h for _, h in nav["month"]}
    quick = [(f"{lab}（{int(k[5:])}月）の新作", f"/month/{k}") for lab, k in (("今月", now), ("来月", f"{y}-{m:02d}")) if f"/month/{k}" in have]
    quick += [("コンプ確率計算", "/guide/complete"), ("ガチャの読み物", "/guide/")]
    blocks = "".join(f"<h3>{t}</h3>{hubs.pills(nav[k])}" for t, k in
                     (("発売月から探す", "month"), ("作品・テーマから探す", "theme"), ("メーカーから探す", "maker")))
    # タイトルに今の年月を入れる（「今月のガチャガチャ」「新作 予定」で探す人向け）
    title = f"ガチャガチャ新作カレンダー【{y0}年{m0}月・{m}月の発売予定】｜ガチャ新作カレンダー＆コンプ予約ナビ"
    src = re.sub(r"<title>.*?</title>", lambda _: f"<title>{title}</title>", src, count=1, flags=re.S)
    for tag, body in (("ITEM_LINKS", blocks), ("QUICK_NAV", "".join(f'<a href="{h}">{esc(t)}</a>' for t, h in quick))):
        src = re.sub(rf"<!--{tag}_START-->.*?<!--{tag}_END-->", lambda _: f"<!--{tag}_START-->{body}<!--{tag}_END-->", src, flags=re.S)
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

    cfg["ga_html"] = "" if not cfg["ga4"] else (
        f'<script async src="https://www.googletagmanager.com/gtag/js?id={esc(cfg["ga4"])}"></script>'
        f"<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments)}}gtag('js',new Date());gtag('config','{esc(cfg['ga4'])}');</script>")
    cats = json.loads((ROOT / "data" / "categories.json").read_text(encoding="utf-8")).get("categories", [])
    pages, nav = hubs.build(items, cats, cfg, today)
    themes_of: dict[str, set] = {}
    for c, hit in nav["themes"]:
        for i in hit:
            themes_of.setdefault(i["id"], set()).add(c["label"])
    ctx = {"themes": nav["themes"], "themes_of": themes_of, "paths": set(pages)}

    changed = 0
    for path, text in pages.items():
        changed += write_if_changed(ROOT / f"{path}.html", text)
    for d in ("month", "maker", "theme"):  # 対象がなくなったまとめページは削除
        for p in (ROOT / d).glob("*.html"):
            if f"{d}/{p.stem}" not in pages:
                p.unlink()
                changed += 1
    keep = set()
    for it in items:
        p = ITEMS_DIR / f"{it['id']}.html"
        keep.add(p.name)
        # 日付（年）だけの差分で毎日書き換わらないよう、本文が変わったときだけ書く
        changed += write_if_changed(p, item_page(it, items, cfg, today, ctx))
    if ITEMS_DIR.exists():  # カタログから消えた商品のページは削除
        for p in ITEMS_DIR.glob("*.html"):
            if p.name not in keep:
                p.unlink()
                changed += 1

    site = cfg["site_url"]
    lastmod = (data.get("updated_at") or today.isoformat())[:10]
    urls = [f"  <url><loc>{site}/</loc><lastmod>{lastmod}</lastmod><changefreq>daily</changefreq><priority>1.0</priority></url>"]
    hub_paths = [p for p in pages if p not in ("404", "about")]
    urls += [f"  <url><loc>{site}/{'guide/' if p == 'guide/index' else p}</loc><changefreq>{'monthly' if p.startswith('guide') else 'daily'}</changefreq><priority>0.8</priority></url>" for p in hub_paths]
    urls += [f"  <url><loc>{site}/items/{esc(i['id'])}</loc>{'<lastmod>' + i['added_at'] + '</lastmod>' if i.get('added_at') else ''}<changefreq>weekly</changefreq></url>" for i in items]
    sitemap = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(urls) + "\n</urlset>\n"
    changed += write_if_changed(ROOT / "sitemap.xml", sitemap)
    changed += write_if_changed(ROOT / "robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {site}/sitemap.xml\n")
    changed += write_if_changed(INDEX, update_index(src, nav, today))

    print(f"[build_pages] 商品ページ {len(items)}件 / まとめ・読み物 {len(pages)}件 / 変更ファイル {changed}件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
