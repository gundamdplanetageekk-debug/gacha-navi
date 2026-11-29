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
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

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

# 新着コンプセットを発見するための検索クエリ
DISCOVERY_QUERIES = [
    "ガチャ 全種 コンプ 予約",
    "カプセルトイ 全種セット 予約",
    "ガシャポン 全種 コンプリートセット",
    "ガチャガチャ フルコンプ 新作",
]
MAX_AUTO_ITEMS = 40          # 自動追加アイテムの上限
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
    r"送料無料", r"予約", r"新品", r"即納", r"在庫あり", r"\d{4}年\d{1,2}月(上旬|中旬|下旬)?(発売)?(予定)?",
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
def enrich_seed(seed: list[dict]) -> None:
    for item in seed:
        kw = item.get("search_keyword") or item["name"]
        results = [unwrap(r) for r in rakuten_search(kw, sort="+itemPrice")]
        comp = [r for r in results if is_comp_set(r.get("itemName", ""))]
        if not comp:
            item.pop("market", None)
            continue
        cheapest = min(comp, key=lambda r: r.get("itemPrice") or 10**9)
        item["market"] = {
            "rakuten_min_price": cheapest.get("itemPrice"),
            "rakuten_count": len(comp),
            "rakuten_url": cheapest.get("affiliateUrl") or cheapest.get("itemUrl"),
            "image": first_image(cheapest),
        }
        if not item.get("image") and item["market"]["image"]:
            item["image"] = item["market"]["image"]
        log(f"✔ {item['name']}: {len(comp)}件 / 最安 {cheapest.get('itemPrice')}円")


def discover(existing: list[dict], previous_auto: list[dict], today: datetime) -> list[dict]:
    auto: list[dict] = []
    # 前回までに見つけた自動アイテムを引き継ぐ（期限切れは除外）
    for it in previous_auto:
        try:
            rel = datetime.strptime(it["release"] + "-01", "%Y-%m-%d").replace(tzinfo=JST)
        except (KeyError, ValueError):
            continue
        if (today - rel).days <= AUTO_EXPIRE_DAYS:
            auto.append(it)

    names = [e["name"] for e in existing] + [a["name"] for a in auto]
    for q in DISCOVERY_QUERIES:
        for raw in rakuten_search(q, sort="-updateTimestamp"):
            r = unwrap(raw)
            title = r.get("itemName", "")
            if not is_comp_set(title):
                continue
            name = normalize_name(title)
            if len(name) < 4:
                continue
            match = next((a for a in auto if similar(a["name"], name)), None)
            if match:  # 既知 → 価格だけ更新
                p = r.get("itemPrice")
                m = match.setdefault("market", {})
                if p and (not m.get("rakuten_min_price") or p < m["rakuten_min_price"]):
                    m["rakuten_min_price"] = p
                    m["rakuten_url"] = r.get("affiliateUrl") or r.get("itemUrl")
                continue
            if any(similar(n, name) for n in names):
                continue
            release, release_label = guess_release(title, today)
            text = title + " " + (r.get("itemCaption") or "")[:300]
            new = {
                "id": stable_id(name),
                "name": name,
                "maker": guess_maker(text),
                "genre": guess_genre(text),
                "release": release,
                "release_label": release_label,
                "price": None,
                "kinds": guess_kinds(title),
                "lineup": [],
                "description": "楽天市場で全種コンプセットの予約・販売が始まっている新着アイテムです（自動取得）。",
                "tags": ["自動取得"],
                "search_keyword": name,
                "image": first_image(r),
                "auto": True,
                "first_seen": today.strftime("%Y-%m-%d"),
                "market": {
                    "rakuten_min_price": r.get("itemPrice"),
                    "rakuten_count": 1,
                    "rakuten_url": r.get("affiliateUrl") or r.get("itemUrl"),
                    "image": first_image(r),
                },
            }
            auto.append(new)
            names.append(name)
            log(f"＋ 新着: {name}")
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

    if not APP_ID:
        log("RAKUTEN_APP_ID 未設定のため、seed.json のみで出力します")
        items = seed
    else:
        enrich_seed(seed)
        auto = discover(seed, previous_auto, today)
        items = seed + auto
        log(f"seed {len(seed)}件 + 自動 {len(auto)}件")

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
