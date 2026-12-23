#!/usr/bin/env python3
"""
ガチャ新作カレンダー＆コンプ予約ナビ — 全自動データ更新スクリプト

やること
  1. data/seed.json（メーカー発表ベースの注目アイテム）を読み込む
  2. 楽天市場商品検索APIで各アイテムの「全種コンプセット」最安値・出品数・画像を取得
  3. 「ガチャ 全種 予約」等のキーワードで新着コンプセットを自動発見し、カタログに追加
  4. 発売月を過ぎて一定期間たった自動追加アイテムは削除（カタログを新鮮に保つ）
  5. data/gacha.json を上書き（中身が変わらなければ書き換えない → 無駄コミット防止）

必要な環境変数（GitHub Secrets に登録）
  YAHOO_APP_ID          Yahoo!デベロッパーネットワークの Client ID（楽天が使えない間のメイン。両方あれば両方から取得）
  RAKUTEN_APP_ID        楽天ウェブサービスのアプリID（UUID形式。未設定ならAPIを呼ばずseedのみで出力）
  RAKUTEN_ACCESS_KEY    アクセスキー（pk_ で始まる値。2026年の新APIでは必須。ヘッダで送信）
  RAKUTEN_AFFILIATE_ID  楽天アフィリエイトID（任意。設定するとAPIがアフィリエイトURLを返す）
  RAKUTEN_REFERER       （任意）アプリを「Webアプリケーション型」で登録した場合、許可したサイトURL
                        例: https://gacha-navi.pages.dev/  → Referer / Origin ヘッダに付けて送信
  RAKUTEN_API_ENDPOINT  （任意）APIのURLを差し替える場合のみ（版番号が変わったときなど）

※ 楽天ウェブサービスは2026年に接続先が app.rakuten.co.jp → openapi.rakuten.co.jp へ移行し、
   accessKey 認証が加わりました。旧アプリIDは使えないため、アプリの再登録が必要です。

標準ライブラリのみで動作します（pip install 不要）。
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from catalog import name_key, normalize_maker, plausible_set_price

JST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
SEED_PATH = ROOT / "data" / "seed.json"
OUT_PATH = ROOT / "data" / "gacha.json"

API_ENDPOINT = os.environ.get(
    "RAKUTEN_API_ENDPOINT",
    "https://openapi.rakuten.co.jp/ichibams/api/IchibaItem/Search/20220601",
)
APP_ID = os.environ.get("RAKUTEN_APP_ID", "").strip()
AFFILIATE_ID = os.environ.get("RAKUTEN_AFFILIATE_ID", "").strip()
ACCESS_KEY = os.environ.get("RAKUTEN_ACCESS_KEY", "").strip()
# 新APIは Referer ヘッダー必須（無いと 403 HTTP_REFERRER_MISSING）。未設定ならサイトURLを使う
REFERER = os.environ.get("RAKUTEN_REFERER", "").strip() or "https://gacha-navi.pages.dev/"

YAHOO_APP_ID = os.environ.get("YAHOO_APP_ID", "").strip()
YAHOO_ENDPOINT = "https://shopping.yahooapis.jp/ShoppingWebService/V3/itemSearch"
YAHOO_INTERVAL = 1.1         # Yahoo!は1秒1クエリまで

# 新着コンプセットを発見するための検索クエリ
DISCOVERY_QUERIES = [
    "ガチャ 全種 コンプ 予約",
    "カプセルトイ 全種セット 予約",
    "ガシャポン 全種 コンプリートセット",
    "ガチャガチャ フルコンプ 新作",
]
# 発売月入りのクエリ（今月〜3か月先）。出品タイトルに「2026年12月発売」等が入るので新作を拾いやすい
MONTH_QUERY_TEMPLATES = [
    "ガチャ 全種 {y}年{m}月",
    "カプセルトイ コンプ {y}年{m}月",
    "ガシャポン 全種 {y}年{m}月",
]


def discovery_queries(today: datetime) -> list[str]:
    qs = list(DISCOVERY_QUERIES)
    for k in range(0, 4):
        y, m = today.year + (today.month - 1 + k) // 12, (today.month - 1 + k) % 12 + 1
        qs += [t.format(y=y, m=m) for t in MONTH_QUERY_TEMPLATES]
    return qs


MAX_AUTO_ITEMS = 60          # 自動追加アイテムの上限
AUTO_EXPIRE_DAYS = 120       # 発売月の初日からこの日数を過ぎた自動追加アイテムは削除
REQUEST_INTERVAL = 1.6       # 一括処理は1.5秒以上あけるのが安全
COMP_WORDS = ("全種", "コンプ", "フルセット", "全部セット", "フルコンプ")

MAKER_RULES = [
    ("バンダイ", ("バンダイ", "BANDAI", "ガシャポン")),
    ("タカラトミーアーツ", ("タカラトミーアーツ", "T-ARTS", "タカラトミー")),
    ("キタンクラブ", ("キタンクラブ", "奇譚クラブ", "KITAN")),
    ("ケンエレファント", ("ケンエレファント", "KENELEPHANT")),
    ("ブシロードクリエイティブ", ("ブシロード", "ブシカプ", "BushiCap")),
    ("エポック社", ("エポック",)),
    ("トイズキャビン", ("トイズキャビン",)),
    ("SO-TA", ("SO-TA", "ソータ")),
    ("スタンド・ストーンズ", ("スタンドストーンズ", "スタンド・ストーンズ")),
    ("クオリア", ("クオリア", "QUALIA")),
    ("ターリンインターナショナル", ("ターリン",)),
]

GENRE_RULES = [
    ("ミニチュア家電", ("家電", "炊飯器", "冷蔵庫", "電子レンジ", "ラジカセ", "テレビ", "ミシン", "扇風機", "カメラ", "ゲーム機")),
    ("食品サンプル", ("食品サンプル", "フード", "ラーメン", "寿司", "パン", "スイーツ", "ケーキ", "弁当", "定食")),
    ("企業・作品コラボ", ("コラボ", "公式", "ロゴ", "ビール", "飲料", "お菓子", "×")),
    ("メカ・ロボット", ("ガンダム", "ロボ", "メカ", "ゾイド")),
    ("動物", ("ねこ", "猫", "いぬ", "犬", "うさぎ", "パンダ", "フクロウ", "鳥", "アニマル")),
    ("雑貨・実用", ("ポーチ", "エコバッグ", "ライト", "時計", "キーホルダー", "チャーム")),
    ("人気キャラ", ("ポケモン", "サンリオ", "ちいかわ", "ディズニー", "ワンピース", "アニメ", "鬼滅", "呪術")),
]

NOISE_PATTERNS = [
    r"【[^】]*】", r"\[[^\]]*\]", r"［[^］]*］", r"《[^》]*》", r"〔[^〕]*〕",
    r"正規ライセンス品?", r"メーカー正規品", r"送料無料", r"予約", r"新品", r"即納", r"在庫あり", r"\d{4}年\d{1,2}月(上旬|中旬|下旬)?(発売)?(予定)?",
    r"\d{1,2}月(上旬|中旬|下旬)?(発売)?(予定)?", r"全\s*\d+\s*種(セット)?", r"コンプリート(セット)?",
    r"フルコンプ(セット)?", r"コンプ(セット)?", r"フルセット", r"セット", r"ガチャガチャ", r"ガチャ",
    r"カプセルトイ", r"ガシャポン", r"カプセル(無し|なし|有り|付き)?", r"ミニブック(付き)?", r"台紙(付き)?",
]


def now_jst() -> datetime:
    return datetime.now(JST)


def log(msg: str) -> None:
    print(f"[fetch_gacha] {msg}", flush=True)


# ------------------------------------------------------------------ 楽天API
def rakuten_search(keyword: str, sort: str = "standard", hits: int = 30) -> list[dict]:
    params = {
        "applicationId": APP_ID,
        "keyword": keyword,
        "hits": hits,
        "sort": sort,
        "availability": 1,
        "formatVersion": 2,
        "imageFlag": 1,
    }
    if AFFILIATE_ID:
        params["affiliateId"] = AFFILIATE_ID
    headers = {"User-Agent": "gacha-navi-bot/1.0"}
    if ACCESS_KEY:
        # 解説記事によってクエリ派・ヘッダー派があるため両方で送る（ログにURLは出さないので鍵は漏れない）
        headers["accessKey"] = ACCESS_KEY
        params["accessKey"] = ACCESS_KEY
    if REFERER:
        headers["Referer"] = REFERER
        u = urllib.parse.urlsplit(REFERER)
        headers["Origin"] = f"{u.scheme}://{u.netloc}"
    url = API_ENDPOINT + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=headers)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as res:
                data = json.loads(res.read().decode("utf-8"))
            time.sleep(REQUEST_INTERVAL)
            return data.get("Items", []) or []
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "ignore")[:200]
            if e.code == 429:  # レート制限 → 待って再試行
                time.sleep(3 * (attempt + 1))
                continue
            if e.code in (400, 401, 403):
                # 認証・設定ミスは毎回失敗するので処理を止め、Actions を失敗させて通知を飛ばす
                raise SystemExit(f"楽天API 認証/設定エラー HTTP {e.code}: {body}")
            if e.code == 404:  # 該当なし（旧API）またはパス・版番号の誤り
                log(f"HTTP 404 '{keyword}': {body}")
                time.sleep(REQUEST_INTERVAL)
                return []
            log(f"HTTP {e.code} for '{keyword}': {body}")
            time.sleep(REQUEST_INTERVAL)
            return []
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            log(f"通信エラー '{keyword}': {e}")
            time.sleep(2 * (attempt + 1))
    return []


def unwrap(item: dict) -> dict:
    """formatVersion=1/2 どちらのレスポンスでも同じ形にする"""
    return item.get("Item", item) if isinstance(item, dict) else {}


def first_image(it: dict) -> str | None:
    imgs = it.get("mediumImageUrls") or []
    if not imgs:
        return None
    img = imgs[0]
    if isinstance(img, dict):
        img = img.get("imageUrl")
    if not img:
        return None
    return img.split("?")[0] + "?_ex=300x300"


def is_comp_set(name: str) -> bool:
    return any(w in name for w in COMP_WORDS) or re.search(r"全\s*\d{1,2}\s*種", name) is not None


# ------------------------------------------------------------------ 解析ユーティリティ
def normalize_name(raw: str) -> str:
    s = raw
    for p in NOISE_PATTERNS:
        s = re.sub(p, " ", s)
    s = re.sub(r"[!！?？★☆♪◆◇■□●○※/／|｜]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" -_・,、。")
    return s[:60]


def guess_maker(text: str) -> str:
    for maker, kws in MAKER_RULES:
        if any(k.lower() in text.lower() for k in kws):
            return maker
    return "その他メーカー"


def guess_genre(text: str) -> str:
    for genre, kws in GENRE_RULES:
        if any(k in text for k in kws):
            return genre
    return "その他"


def guess_kinds(text: str) -> int | None:
    m = re.search(r"全\s*(\d{1,2})\s*種", text)
    return int(m.group(1)) if m else None


def guess_release(text: str, today: datetime) -> tuple[str, str]:
    m = re.search(r"(20\d{2})年\s*(\d{1,2})月\s*(上旬|中旬|下旬)?", text)
    if m:
        y, mo, part = int(m.group(1)), int(m.group(2)), m.group(3) or ""
    else:
        m = re.search(r"(\d{1,2})月\s*(上旬|中旬|下旬)?\s*(発売|入荷|予定)", text)
        if not m:
            return today.strftime("%Y-%m"), "発売中・時期未定"
        mo, part = int(m.group(1)), m.group(2) or ""
        if not 1 <= mo <= 12:
            return today.strftime("%Y-%m"), "発売中・時期未定"
        y = today.year + (1 if mo < today.month - 2 else 0)
    if not 1 <= mo <= 12:
        return today.strftime("%Y-%m"), "発売中・時期未定"
    return f"{y:04d}-{mo:02d}", f"{y}年{mo}月{part}"


def similar(a: str, b: str) -> bool:
    a2, b2 = a.replace(" ", ""), b.replace(" ", "")
    if not a2 or not b2:
        return False
    if a2 in b2 or b2 in a2:
        return True
    return difflib.SequenceMatcher(None, a2, b2).ratio() >= 0.72


def stable_id(text: str) -> str:
    return "auto-" + hashlib.sha1(text.replace(" ", "").encode("utf-8")).hexdigest()[:10]


# ------------------------------------------------------------------ メイン処理
# ------------------------------------------------------------------ Yahoo!ショッピングAPI
def yahoo_search(keyword: str, sort: str = "-score", hits: int = 30) -> list[dict]:
    params = {"appid": YAHOO_APP_ID, "query": keyword, "results": hits, "sort": sort,
              "in_stock": "true", "image_size": 300}
    url = YAHOO_ENDPOINT + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "gacha-navi-bot/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as res:
                data = json.loads(res.read().decode("utf-8"))
            time.sleep(YAHOO_INTERVAL)
            return data.get("hits", []) or []
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "ignore")[:200]
            if e.code == 429:
                time.sleep(3 * (attempt + 1))
                continue
            if e.code in (400, 401, 403):
                raise SystemExit(f"Yahoo!API 認証/設定エラー HTTP {e.code}: {body}")
            log(f"Yahoo HTTP {e.code} '{keyword}': {body}")
            time.sleep(YAHOO_INTERVAL)
            return []
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            log(f"Yahoo 通信エラー '{keyword}': {e}")
            time.sleep(2 * (attempt + 1))
    return []


# ------------------------------------------------------------------ 楽天/Yahoo! の結果を同じ形にそろえる
def offers(keyword: str, cheapest_first: bool) -> list[dict]:
    """[{shop, name, price, url, image, caption}] を返す。使えるAPIだけ呼ぶ"""
    out: list[dict] = []
    if APP_ID:
        for raw in rakuten_search(keyword, sort="+itemPrice" if cheapest_first else "-updateTimestamp"):
            r = unwrap(raw)
            out.append({"shop": "rakuten", "name": r.get("itemName", ""), "price": r.get("itemPrice"),
                        "url": r.get("affiliateUrl") or r.get("itemUrl"), "image": first_image(r),
                        "caption": (r.get("itemCaption") or "")[:300]})
    if YAHOO_APP_ID:
        for h in yahoo_search(keyword, sort="+price" if cheapest_first else "-score"):
            img = (h.get("exImage") or {}).get("url") or (h.get("image") or {}).get("medium")
            out.append({"shop": "yahoo", "name": h.get("name", ""), "price": h.get("price"),
                        "url": h.get("url"), "image": img, "caption": (h.get("description") or "")[:300]})
    return [o for o in out if o["name"] and o["price"]]


def key_token(text: str) -> str:
    base = re.sub(r"全\s*\d+\s*種", "", text).strip()
    return unicodedata.normalize("NFKC", max(base.split(), key=len) if base.split() else base).lower()


def relevant(o: dict, token: str) -> bool:
    """コンプセットで、かつ商品の一番特徴的な語を含む出品だけを採用（別商品の写真が出るのを防ぐ）"""
    title = unicodedata.normalize("NFKC", o["name"]).lower()
    return is_comp_set(o["name"]) and (not token or token in title)


# ------------------------------------------------------------------ 仮画像（予約受付中・NO IMAGE など）の除外
IMAGE_CANDIDATES: dict[str, list[str]] = {}
PLACEHOLDER_PATH = ROOT / "data" / "placeholder_images.json"
SAME_IMAGE_LIMIT = 3   # 中身が同じ画像がこの数以上の商品に付いていたら仮画像とみなす


def image_hash(url: str, cache: dict) -> str | None:
    if url not in cache:
        cache[url] = None
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "gacha-navi-bot/1.0"})
            with urllib.request.urlopen(req, timeout=15) as res:
                cache[url] = hashlib.sha1(res.read()).hexdigest()
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(0.1)
    return cache[url]


def drop_placeholders(items: list[dict]) -> None:
    known = load_json(PLACEHOLDER_PATH, {"urls": [], "hashes": []})
    cache: dict = {}
    bad_urls = set(known["urls"])
    bad = set(known["hashes"]) | {h for u in known["urls"] if (h := image_hash(u, cache))}
    owners: dict[str, set] = {}
    for it in items:
        if it.get("image") and (h := image_hash(it["image"], cache)):
            owners.setdefault(h, set()).add(it["id"])
    bad |= {h for h, ids in owners.items() if len(ids) >= SAME_IMAGE_LIMIT}
    is_bad = lambda u: u in bad_urls or image_hash(u, cache) in bad

    dropped = swapped = 0
    for it in items:
        if not it.get("image") or it.get("image_fixed") or not is_bad(it["image"]):
            continue
        new = next((u for u in IMAGE_CANDIDATES.get(it["id"], []) if not is_bad(u)), None)
        m = it.get("market") or {}
        for box in (it, m):
            box.pop("image", None)
            if new and (box is it or m):
                box["image"] = new
        if not m:
            it.pop("market", None)
        swapped += bool(new)
        dropped += not new
    log(f"仮画像: 別の写真に差し替え {swapped}件 / 写真なしに変更 {dropped}件 / 指紋 {len(bad)}種")
    if bad != set(known["hashes"]):
        known["hashes"] = sorted(bad)
        PLACEHOLDER_PATH.write_text(json.dumps(known, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def market_of(found: list[dict], item: dict) -> dict:
    """価格・件数は全種セットとして妥当な出品だけで集計（箱売りを除く）。写真は箱売りの出品のものも使う"""
    m: dict = {}
    for shop in ("rakuten", "yahoo"):
        xs = [o for o in found if o["shop"] == shop and plausible_set_price(item, o["price"], o["name"])]
        if xs:
            c = min(xs, key=lambda o: o["price"])
            m[f"{shop}_min_price"], m[f"{shop}_count"], m[f"{shop}_url"] = c["price"], len(xs), c["url"]
    IMAGE_CANDIDATES[item["id"]] = imgs = [o["image"] for o in sorted(found, key=lambda o: (o["shop"] != "rakuten", o["price"])) if o["image"]]
    if imgs:
        m["image"] = imgs[0]
    return m


def enrich_seed(seed: list[dict]) -> None:
    for item in seed:
        kw = item.get("search_keyword") or item["name"]
        token = key_token(kw)
        found = [o for o in offers(kw, cheapest_first=True) if relevant(o, token)]
        if not found:
            item.pop("market", None)
            continue
        item["market"] = market_of(found, item)
        if not item.get("image_fixed") and item["market"].get("image"):
            item["image"] = item["market"]["image"]
        log(f"✔ {item['name']}: " + " / ".join(
            f"{s} {item['market'][s + '_count']}件 {item['market'][s + '_min_price']}円〜"
            for s in ("rakuten", "yahoo") if item["market"].get(s + "_count")))


def discover(existing: list[dict], previous_auto: list[dict], today: datetime) -> list[dict]:
    auto: list[dict] = []
    seed_keys = {name_key(e["name"]) for e in existing}
    # 前回までに見つけた自動アイテムを引き継ぐ（期限切れは除外）
    for it in previous_auto:
        try:
            rel = datetime.strptime(it["release"] + "-01", "%Y-%m-%d").replace(tzinfo=JST)
        except (KeyError, ValueError):
            continue
        # 手動登録(seed)に同じ商品が入ったら、自動追加側は外す
        if (today - rel).days <= AUTO_EXPIRE_DAYS and name_key(it["name"]) not in seed_keys:
            auto.append(it)

    names = [e["name"] for e in existing] + [a["name"] for a in auto]
    seen_today: dict[str, list[dict]] = {}
    for q in discovery_queries(today):
        for o in offers(q, cheapest_first=False):
            if not is_comp_set(o["name"]):
                continue
            name = normalize_name(o["name"])
            if len(name) < 4:
                continue
            match = next((a for a in auto if similar(a["name"], name)), None)
            if match:
                lst = seen_today.setdefault(match["id"], [])
                if all(x["url"] != o["url"] for x in lst):
                    lst.append(o)
                continue
            if any(similar(n, name) for n in names):
                continue
            release, release_label = guess_release(o["name"], today)
            if release_label == "発売中・時期未定":
                continue  # 発売月が書かれていない出品は古い商品や雑多な出品が多いので採用しない
            text = o["name"] + " " + o["caption"]
            shop_label = "楽天市場" if o["shop"] == "rakuten" else "Yahoo!ショッピング"
            new = {
                "id": stable_id(name),
                "name": name,
                "maker": guess_maker(text),
                "genre": guess_genre(text),
                "release": release,
                "release_label": release_label,
                "price": None,
                "kinds": guess_kinds(o["name"]),
                "lineup": [],
                "description": f"{shop_label}で全種コンプセットの予約・販売が始まっている新着アイテムです（自動取得）。",
                "tags": ["自動取得"],
                "search_keyword": name,
                "image": o["image"],
                "auto": True,
                "first_seen": today.strftime("%Y-%m-%d"),
            }
            auto.append(new)
            names.append(name)
            seen_today[new["id"]] = [o]
            log(f"＋ 新着: {name}")
    for a in auto:  # 今日見つかった出品で価格・画像を更新
        if seen_today.get(a["id"]):
            a["market"] = market_of(seen_today[a["id"]], a)
            if a["market"].get("image") and not a.get("image"):
                a["image"] = a["market"]["image"]
    auto.sort(key=lambda a: (a.get("first_seen", ""), a["release"]), reverse=True)
    return auto[:MAX_AUTO_ITEMS]


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def main() -> int:
    today = now_jst()
    seed = load_json(SEED_PATH, [])
    if not seed:
        log("data/seed.json が読めません")
        return 1
    previous = load_json(OUT_PATH, {})
    previous_items = previous.get("items", []) if isinstance(previous, dict) else []
    previous_auto = [i for i in previous_items if i.get("auto")]

    if not (APP_ID or YAHOO_APP_ID):
        log("RAKUTEN_APP_ID / YAHOO_APP_ID とも未設定のため、seed.json のみで出力します")
        items = seed
    else:
        enrich_seed(seed)
        auto = discover(seed, previous_auto, today)
        items = seed + auto
        drop_placeholders(items)
        log(f"seed {len(seed)}件 + 自動 {len(auto)}件")

    prev_added = {i["id"]: i.get("added_at") for i in previous_items}
    for it in items:
        it["maker"] = normalize_maker(it.get("maker", ""))
        # 掲載日（「新しく載った順」とNEW表示に使う）
        it["added_at"] = prev_added.get(it["id"]) or it.get("first_seen") or today.strftime("%Y-%m-%d")

    items.sort(key=lambda x: (x.get("release", ""), x.get("name", "")), reverse=True)

    if previous_items == items:
        log("変更なし。ファイルは更新しません")
        return 0

    out = {
        "updated_at": today.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "count": len(items),
        "items": items,
    }
    OUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log(f"data/gacha.json を更新しました（{len(items)}件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
