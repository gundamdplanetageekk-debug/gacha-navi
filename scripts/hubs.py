"""まとめページの生成：発売月別 /month/ 、メーカー別 /maker/ 、作品・テーマ別 /theme/ 、読み物 /guide/ 、404、運営情報"""
from __future__ import annotations

import hashlib
import html
import json
import re
import statistics
from collections import Counter
from datetime import datetime

from catalog import MAKER_SLUGS, expected_pulls, item_text, norm, pulls_for

esc = lambda s: html.escape(str(s if s is not None else ""), quote=True)
MIN_MAKER, MIN_THEME = 5, 3   # これより少ないメーカー・テーマは専用ページを作らない


def month_label(ym: str) -> str:
    y, m = ym.split("-")
    return f"{y}年{int(m)}月"


def theme_slug(cat: dict) -> str:
    return cat.get("slug") or "t-" + hashlib.sha1(cat["label"].encode()).hexdigest()[:8]


def themes_with_items(cats: list[dict], items: list[dict]) -> list[tuple[dict, list[dict]]]:
    texts = [(i, item_text(i)) for i in items]
    out = []
    for c in cats:
        if c.get("active") is False:
            continue
        ws = [norm(w) for w in c.get("words", [])]
        hit = [i for i, t in texts if any(w in t for w in ws)]
        if len(hit) >= MIN_THEME:
            out.append((c, hit))
    return out


def page(cfg: dict, *, path: str, title: str, desc: str, body: str, crumbs: list[tuple[str, str]],
         ld: list[dict] | None = None, noindex: bool = False) -> str:
    site = cfg["site_url"]
    url = f"{site}/{path}"
    bread = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": n, "name": name, "item": site + href}
        for n, (name, href) in enumerate([("トップ", "/")] + crumbs, 1)]}
    lds = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False).replace("</", "<" + chr(92) + "/")}</script>'
                  for x in [bread] + (ld or []))
    nav = " › ".join(['<a href="/">トップ</a>'] + [f'<a href="{esc(h)}">{esc(n)}</a>' for n, h in crumbs[:-1]] + [esc(crumbs[-1][0])])
    robots = '<meta name="robots" content="noindex">' if noindex else f'<link rel="canonical" href="{esc(url)}">'
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
{robots}
<meta property="og:type" content="website">
<meta property="og:site_name" content="{esc(cfg['site_name'])}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(url)}">
<meta property="og:image" content="{site}/og.png">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#ff5a5f">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/assets/page.css">
{lds}{cfg.get('ga_html', '')}
</head>
<body>
<div class="top"><div class="wrap"><a href="/">{esc(cfg['site_name'])}<small>ガチャ新作をダブる前にチェック</small></a></div></div>
<main class="wrap">
  <nav class="crumb">{nav}</nav>
{body}
  <a class="back" href="/">ガチャ新作カレンダーをすべて見る →</a>
</main>
{footer(cfg)}
</body>
</html>
"""


def footer(cfg: dict) -> str:
    return f"""<footer><div class="wrap">
  <p class="flinks"><a href="/guide/">ガチャの読み物</a><a href="/guide/complete">コンプ確率計算</a><a href="/about">運営・プライバシー</a><a href="/about#contact">お問い合わせ</a></p>
  <p><b>PR</b> 当サイトはアフィリエイト広告（楽天アフィリエイト、Amazonアソシエイト、バリューコマース）を利用しています。Amazonのアソシエイトとして、当サイトは適格販売により収入を得ています。</p>
  <p>発売時期・価格・ラインナップは変更になる場合があります。最新情報は各メーカー公式サイトでご確認ください。コンプセットは販売店が独自に組んだセット商品です。</p>
  <p><a href="https://developers.rakuten.com/" target="_blank" rel="noopener">Supported by Rakuten Developers</a></p>
  <p>© {esc(cfg['site_name'])}</p>
</div></footer>"""


def tile(i: dict, show_maker: bool = True, show_month: bool = True) -> str:
    img = i.get("image") or (i.get("market") or {}).get("image")
    pic = (f'<img src="{esc(img)}" alt="" loading="lazy" referrerpolicy="no-referrer">' if img
           else f'<span class="noimg">{esc(i["maker"][:1])}</span>')
    spec = "・".join(x for x in (f"{i['price']:,}円" if i.get("price") else "", f"全{i['kinds']}種" if i.get("kinds") else "") if x)
    meta = "・".join(x for x in (i["maker"] if show_maker else "",
                                 (i.get("release_label") or month_label(i["release"])) if show_month else "") if x)
    return (f'<a class="tile" href="/items/{esc(i["id"])}"><span class="pic">{pic}</span>'
            f'<span class="t"><b>{esc(i["name"])}</b><small>{esc(meta)}</small>{f"<em>{esc(spec)}</em>" if spec else ""}</span></a>')


def tiles(items: list[dict], **kw) -> str:
    return '<div class="tiles">' + "".join(tile(i, **kw) for i in items) + "</div>"


def photo_first(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda i: (not i.get("image"), i["name"]))


def item_list_ld(cfg, items):
    return {"@context": "https://schema.org", "@type": "ItemList", "numberOfItems": len(items), "itemListElement": [
        {"@type": "ListItem", "position": n, "name": i["name"], "url": f"{cfg['site_url']}/items/{i['id']}"}
        for n, i in enumerate(items[:100], 1)]}


def price_facts(items: list[dict]) -> str:
    ps = [i["price"] for i in items if i.get("price")]
    if len(ps) < 3:
        return ""
    top, n = Counter(ps).most_common(1)[0]
    return f"1回の価格は{min(ps):,}〜{max(ps):,}円で、いちばん多いのは{top:,}円（価格が分かっている{len(ps)}件中{n}件）です。"


def pills(links: list[tuple[str, str]], current: str = "") -> str:
    return '<div class="pills">' + "".join(
        f'<a href="{esc(h)}"{" class=on" if h == current else ""}>{esc(t)}</a>' for t, h in links) + "</div>"


def build(items: list[dict], cats: list[dict], cfg: dict, today: datetime) -> tuple[dict[str, str], dict]:
    """{相対パス: HTML} と、index.html・商品ページで使うリンク情報を返す"""
    out: dict[str, str] = {}
    now = today.strftime("%Y-%m")
    months = sorted({i["release"] for i in items})
    by_month = {m: photo_first([i for i in items if i["release"] == m]) for m in months}
    makers = [(m, n) for m, n in Counter(i["maker"] for i in items).most_common() if n >= MIN_MAKER and m in MAKER_SLUGS]
    themes = themes_with_items(cats, items)

    month_links = [(f"{month_label(m)}（{len(by_month[m])}）", f"/month/{m}") for m in months if m >= now]
    maker_links = [(f"{m}（{n}）", f"/maker/{MAKER_SLUGS[m]}") for m, n in makers]
    theme_links = [(f"{c['label']}（{len(h)}）", f"/theme/{theme_slug(c)}") for c, h in themes]
    more = (f"<h2>発売月から探す</h2>{pills(month_links)}<h2>作品・テーマから探す</h2>{pills(theme_links)}"
            f"<h2>メーカーから探す</h2>{pills(maker_links)}")

    for m in months:
        its = by_month[m]
        mk = Counter(i["maker"] for i in its).most_common(3)
        lead = (f"{month_label(m)}に発売{'予定' if m >= now else 'された'}のガチャガチャ（カプセルトイ）を{len(its)}件まとめました。"
                f"掲載数が多いのは{'、'.join(f'{a}（{b}件）' for a, b in mk)}。{price_facts(its)}")
        i = months.index(m)
        nb = [(f"← {month_label(months[i-1])}", f"/month/{months[i-1]}")] if i else []
        nb += [(f"{month_label(months[i+1])} →", f"/month/{months[i+1]}")] if i + 1 < len(months) else []
        secs = "".join(f"<h2>{esc(g)}（{len(x)}件）</h2>{tiles(x, show_month=False)}" for g, x in
                       sorted(((g, [i for i in its if i['genre'] == g]) for g in {i['genre'] for i in its}), key=lambda t: (-len(t[1]), t[0])))
        out[f"month/{m}"] = page(
            cfg, path=f"month/{m}", title=f"{month_label(m)}のガチャガチャ新作一覧【{len(its)}件】｜発売予定スケジュール",
            desc=f"{month_label(m)}発売のガチャガチャ（カプセルトイ）新作{len(its)}件を価格・種類数・写真つきで一覧に。{mk[0][0]}ほか各メーカーの新作をジャンル別に探せます。",
            crumbs=[(f"{month_label(m)}のガチャ新作", f"/month/{m}")], ld=[item_list_ld(cfg, its)],
            body=f"<h1>{month_label(m)}のガチャガチャ新作・発売スケジュール</h1><p class=lead>{esc(lead)}</p>{pills(nb)}{secs}{more}")

    def grouped(its: list[dict], **kw) -> str:
        ms = sorted({i["release"] for i in its})
        ms = [m for m in ms if m >= now] + [m for m in reversed(ms) if m < now]
        return "".join(f"<h2>{month_label(m)}発売（{sum(i['release'] == m for i in its)}件）</h2>"
                       + tiles(photo_first([i for i in its if i["release"] == m]), show_month=False, **kw) for m in ms)

    for m, n in makers:
        its = [i for i in items if i["maker"] == m]
        nxt = sum(i["release"] > now for i in its)
        slug = MAKER_SLUGS[m]
        out[f"maker/{slug}"] = page(
            cfg, path=f"maker/{slug}", title=f"{m}のガチャガチャ新作・発売予定一覧【{n}件】",
            desc=f"{m}のガチャガチャ（カプセルトイ）新作・発売予定{n}件を発売月別に一覧。価格・種類数・ラインナップと、全種コンプセットの探し方もチェックできます。",
            crumbs=[(m, f"/maker/{slug}")], ld=[item_list_ld(cfg, its)],
            body=f"<h1>{esc(m)}のガチャガチャ新作・発売予定</h1><p class=lead>{esc(m)}のカプセルトイを{n}件掲載中（来月以降の発売予定は{nxt}件）。{price_facts(its)}</p>"
                 f"{grouped(its, show_maker=False)}{more}")

    for c, its in themes:
        slug, label = theme_slug(c), c["label"]
        mk = Counter(i["maker"] for i in its).most_common(3)
        out[f"theme/{slug}"] = page(
            cfg, path=f"theme/{slug}", title=f"{label}のガチャガチャ新作・発売予定まとめ【{len(its)}件】",
            desc=f"{label}のガチャガチャ（カプセルトイ）新作・発売予定{len(its)}件を発売月別にまとめました。価格・全何種か・写真を一覧でチェックできます。",
            crumbs=[(label, f"/theme/{slug}")], ld=[item_list_ld(cfg, its)],
            body=f"<h1>{esc(label)}のガチャガチャ新作・発売予定</h1><p class=lead>{esc(label)}に関連するカプセルトイを{len(its)}件掲載中。メーカーは{esc('、'.join(f'{a}（{b}件）' for a, b in mk))}など。{price_facts(its)}</p>"
                 f"{grouped(its)}{more}")

    out.update(guides(items, cfg, more))
    return out, {"month": month_links, "maker": maker_links, "theme": theme_links, "themes": themes}


# ------------------------------------------------------------------ 読み物
def guides(items: list[dict], cfg: dict, more: str) -> dict[str, str]:
    out = {}
    rows = "".join(
        f"<tr><th>全{n}種</th><td>{expected_pulls(n):.1f}回</td><td>{pulls_for(n, .5)}回</td><td>{pulls_for(n, .9)}回</td>"
        f"<td>{round(expected_pulls(n) * 400, -2):,.0f}円</td></tr>" for n in range(3, 13))
    G = [("ガチャの読み物", "/guide/")]
    out["guide/complete"] = page(
        cfg, path="guide/complete", title="ガチャガチャのコンプ確率計算ツール｜全種そろうまで何回？いくらかかる？",
        desc="ガチャガチャを全種コンプするまでの平均回数・費用と、「あと何回でそろう確率」を計算できる無料ツール。全3〜12種の早見表つき。",
        crumbs=G + [("コンプ確率計算ツール", "/guide/complete")],
        body=f"""<h1>ガチャのコンプ確率計算ツール</h1>
<p class=lead>種類数と価格を入れると、全種そろうまでの回数と費用の目安が出ます。すでに持っている種類がある場合も計算できます。</p>
<section class="calc" id="calc">
  <div class="fields">
    <label>全部で何種類？<input id="cn" type="number" inputmode="numeric" min="1" max="40" value="5"></label>
    <label>1回の価格（円）<input id="cp" type="number" inputmode="numeric" min="0" step="100" value="400"></label>
    <label>もう持っている種類<input id="ck" type="number" inputmode="numeric" min="0" max="40" value="0"></label>
    <label>あと何回まわす？<input id="ct" type="number" inputmode="numeric" min="0" max="500" value="10"></label>
  </div>
  <output id="cres" aria-live="polite"></output>
</section>
<h2>種類数別の早見表</h2>
<div class="scroll"><table class="grid-t"><tr><th>種類数</th><th>平均</th><th>50%の人がそろう</th><th>90%の人がそろう</th><th>平均の費用<br>（1回400円）</th></tr>{rows}</table></div>
<h2>最後の1種がなかなか出ない理由</h2>
<p>1個目は何が出ても「持っていない種類」ですが、残りが1種になると、全5種なら当たりは5回に1回だけです。平均でみると、最後の1種を引くだけで5回かかります。そろうほどダブりが増えるので、費用の多くは終盤にかかります。</p>
<p>そのため「途中まで回して、残りは交換するか単品で買う」「最初から全種セットを買う」という選び方もあります。セットの見方は<a href="/guide/comp-set">コンプセットの選び方</a>にまとめました。</p>
<h2>計算の前提</h2>
<ul><li>どの種類も同じ確率で出て、毎回の結果が前の結果に影響されないものとして計算しています。</li>
<li>実際の機械は中身の数に限りがあり、入り方にも偏りがあるので、結果は前後します。シークレットや封入数の少ない種類がある商品では、この計算より多くかかります。</li></ul>
<script src="/assets/calc.js"></script>{more}""")

    rs = [i["market"]["yahoo_min_price"] / (i["price"] * i["kinds"]) for i in items
          if i.get("price") and i.get("kinds") and (i.get("market") or {}).get("yahoo_min_price")]
    stat = ""
    if len(rs) >= 10:
        med = statistics.median(rs)
        under = sum(r <= 1.1 for r in rs)
        stat = (f"<p>当サイトに載っている商品のうち、定価と種類数が分かり、Yahoo!ショッピングにコンプセットの出品がある{len(rs)}件で比べると、"
                f"<b>最安値は定価合計の約{med:.2f}倍（中央値）</b>でした。{under}件は定価合計の1.1倍以内です（送料は含まず、箱売りとみられる高額な出品は除いています）。</p>")
    out["guide/comp-set"] = page(
        cfg, path="guide/comp-set", title="ガチャの全種コンプセットの選び方｜相場と買う前の確認ポイント",
        desc="ガチャガチャの全種コンプセットはいくらが妥当？定価合計との比べ方、箱売りとの違い、予約品やカプセルの有無など、買う前に見ておきたい点をまとめました。",
        crumbs=G + [("コンプセットの選び方", "/guide/comp-set")],
        body=f"""<h1>ガチャの全種コンプセットの選び方</h1>
<p class=lead>「全種セット」「コンプ」として売られているのは、販売店が1種ずつそろえて組んだセットです。メーカーの商品ではないので、内容と値段は店によって違います。</p>
<h2>相場は「1回の価格 × 種類数」と比べる</h2>
<p>たとえば1回400円・全5種なら、定価の合計は2,000円です。まずこの金額と比べると、高いか安いかを判断しやすくなります。</p>{stat}
<p>自分で回した場合は、全5種でも平均11回ほどかかります。1回400円なら約4,600円なので、定価合計より少し高いセットでも、ダブりを含めた費用よりは安く済むことがあります。種類数ごとの目安は<a href="/guide/complete">コンプ確率計算ツール</a>で出せます。</p>
<h2>買う前に確認したいこと</h2>
<ul>
<li><b>「全◯種」がそろっているか</b>：「5種セット」とだけある場合、全8種のうちの5種ということもあります。シークレットの有無も商品説明で確認を。</li>
<li><b>箱売りではないか</b>：「1BOX」「50個入り」などは、同じ種類が重なって入った業務用の箱です。1セットの数倍の値段になります。</li>
<li><b>予約品かどうか</b>：発売前の商品は、届くのが数か月先になることがあります。ほかの商品と一緒に注文すると、発送がまとめて遅れる場合もあります。</li>
<li><b>送料込みの金額</b>：本体が安くても、送料を足すと順位が変わります。</li>
<li><b>カプセル・ミニブックの有無</b>：カプセルを外して送る店が多く、ミニブック（ラインナップの紙）が付くかどうかも店によって違います。</li>
<li><b>注文の取り消し</b>：予約品はキャンセルできない店もあるので、条件を先に見ておくと安心です。</li></ul>
<h2>セットより自分で回すほうが向いている場合</h2>
<p>欲しいのが1〜2種だけなら、単品で買うか、店頭で何回か回すほうが安く済むことがあります。何が出るか分からない楽しさが目的なら、予算を決めて回すのもガチャらしい選び方です。</p>{more}""")

    out["guide/where"] = page(
        cfg, path="guide/where", title="ガチャガチャの新作はどこで回せる？目当ての商品の探し方",
        desc="欲しいガチャガチャがどこの店にあるか調べる方法を、バンダイ公式の取扱店検索、大型専門店、SNSの順に紹介。見つからないときの選択肢もまとめました。",
        crumbs=G + [("お店での探し方", "/guide/where")],
        body=f"""<h1>ガチャの新作はどこで回せる？目当ての商品の探し方</h1>
<p class=lead>ガチャは同じ商品でも、置いてある店と時期がばらばらです。当てずっぽうで回るより、次の順に調べると見つけやすくなります。</p>
<h2>1. バンダイの商品は公式サイトで調べる</h2>
<p>バンダイの「ガシャポン」は、公式サイトの<a href="https://gashapon.jp/shop/gplus.php" target="_blank" rel="noopener">ガシャポンどこ？</a>で、商品名や店名から取扱店を探せます。店によって入荷日が違い、売り切れていることもあるので、出かける当日にもう一度見ておくと確実です。</p>
<h2>2. 台数の多い専門店を先に見る</h2>
<p>新作が早くそろいやすいのは、機械の台数が多い専門店です。スマホなら、下のボタンで現在地のまわりの店が地図に出ます。</p>
<div class="store-btns"><a class="main" target="_blank" rel="noopener" href="https://www.google.com/maps/search/?api=1&amp;query=%E3%82%AC%E3%83%81%E3%83%A3%E3%82%AC%E3%83%81%E3%83%A3%E5%B0%82%E9%96%80%E5%BA%97">🗺 近くのガチャ専門店</a>
<a target="_blank" rel="noopener" href="https://www.google.com/maps/search/?api=1&amp;query=%E3%82%AC%E3%82%B7%E3%83%A3%E3%83%9D%E3%83%B3%E3%81%AE%E3%83%87%E3%83%91%E3%83%BC%E3%83%88">ガシャポンのデパート</a>
<a target="_blank" rel="noopener" href="https://www.google.com/maps/search/?api=1&amp;query=%E3%82%AC%E3%83%81%E3%83%A3%E3%82%AC%E3%83%81%E3%83%A3%E3%81%AE%E6%A3%AE">ガチャガチャの森</a>
<a target="_blank" rel="noopener" href="https://www.google.com/maps/search/?api=1&amp;query=C-pla+%E3%82%AB%E3%83%97%E3%82%BB%E3%83%AB%E3%83%88%E3%82%A4">#C-pla</a></div>
<h2>3. SNSで「商品名 ＋ 地名」を検索する</h2>
<p>店のアカウントが入荷を知らせていたり、回した人が場所を書いていたりします。投稿の日付が新しいものほど、まだ残っている見込みがあります。</p>
<h2>4. 発売時期の幅を知っておく</h2>
<p>「12月発売」とあっても、店に並ぶ日はそれぞれです。「上旬」「下旬」まで発表されている商品は、当サイトの商品ページにも載せています。発売月に見つからなければ、少し待つと別の店に入ることもあります。</p>
<h2>見つからないときは</h2>
<p>再入荷や再販を待つほか、通販で全種セットや単品を探す方法があります。<a href="/guide/comp-set">コンプセットの選び方</a>も参考にしてください。</p>{more}""")

    cards = "".join(f'<a class="gcard" href="{h}"><b>{t}</b><span>{d}</span></a>' for t, h, d in [
        ("コンプ確率計算ツール", "/guide/complete", "全種そろうまで何回？いくら？を計算できます。早見表つき"),
        ("コンプセットの選び方", "/guide/comp-set", "相場の見方と、箱売り・予約品など買う前の確認ポイント"),
        ("お店での探し方", "/guide/where", "目当てのガチャがある店を見つける4つの方法")])
    out["guide/index"] = page(cfg, path="guide/", title="ガチャの読み物｜コンプ確率・コンプセット・お店の探し方",
                              desc="ガチャガチャを楽しむための読み物。コンプ確率の計算ツール、全種コンプセットの相場と選び方、お店での探し方をまとめています。",
                              crumbs=G, body=f"<h1>ガチャの読み物</h1><div class=gcards>{cards}</div>{more}")

    out["about"] = page(
        cfg, path="about", title="運営情報・プライバシーポリシー", desc="当サイトの情報の集め方、広告（アフィリエイト）、プライバシーについて。",
        crumbs=[("運営情報・プライバシーポリシー", "/about")],
        body="""<h1>運営情報・プライバシーポリシー</h1>
<h2>掲載情報について</h2>
<p>新作情報は、メーカーの公式サイト・プレスリリースと、ニュースサイトの記事をもとに載せています。各商品ページの「情報元」から元のページを確認できます。価格や種類数が発表されていない商品は「未発表」と表示しています。</p>
<p>商品写真、コンプセットの価格と件数は、通販サイトが提供するAPIから自動で取得したもので、取得した時点の情報です。購入前に、リンク先の表示を必ず確認してください。</p>
<p>当サイトは個人が運営する情報サイトで、各メーカー・販売店とは関係ありません。商品名・画像の権利は、それぞれの権利者に帰属します。</p>
<h2>広告について</h2>
<p>当サイトは、楽天アフィリエイト、Amazonアソシエイト・プログラム、バリューコマースに参加しています。「PR」の表示がある通販サイトへのリンクから商品が購入されると、当サイトに報酬が支払われることがあります。購入者の支払額は変わりません。Amazonのアソシエイトとして、当サイトは適格販売により収入を得ています。</p>
<h2>プライバシーについて</h2>
<ul><li>「お気に入り」は、お使いのブラウザの中だけに保存されます。当サイトには送信されません。</li>
<li>通販サイトへのリンクを開くと、リンク先や広告配信事業者が、成果を計測するためにCookieなどを使うことがあります。Cookieはブラウザの設定で無効にできます。</li>
<li>商品写真は通販サイトのサーバーから直接読み込むため、表示する際にIPアドレスなどの接続情報が送られます。</li>
<li>サイトの配信にはCloudflareを使っています。配信・安全対策・アクセス数の把握のため、接続情報が処理されることがあります。</li>
<li>お問い合わせにはGoogleフォームを使っています。送っていただいた内容は、お問い合わせへの対応だけに使います。</li></ul>
<h2 id="contact">お問い合わせ</h2>
<p>掲載内容の誤り、画像や権利に関するご連絡などは、<a href="https://docs.google.com/forms/d/e/1FAIpQLSddAYVCr4TuU74S0BGtOX9zdLJe8iRvfyeT_Y-63JjhSPq4xQ/viewform" target="_blank" rel="noopener">お問い合わせフォーム</a>からお送りください。商品の在庫や購入については、各販売店にお問い合わせください。</p>""")
    out["404"] = page(cfg, path="404", title="ページが見つかりません", desc="お探しのページは見つかりませんでした。", noindex=True,
                      crumbs=[("ページが見つかりません", "/")],
                      body=f"<h1>ページが見つかりません</h1><p class=lead>掲載期間が終わった商品か、URLが変わった可能性があります。下の一覧から探してみてください。</p>{more}")
    return out
