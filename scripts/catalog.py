"""カタログ共通ルール（fetch_gacha.py と build_pages.py の両方から使う）"""
from __future__ import annotations

import re
import unicodedata

# メーカー名の表記ゆれ → 正式な1つの表記
MAKER_ALIASES = {
    "BRIGHT LINK": "ブライトリンク",
    "HOTLINE": "ホットライン",
    "AMUSE": "アミューズ",
    "RAINBOW": "レインボー",
    "YELL": "エール",
    "IKIMON": "いきもん",
    "Muzzle": "マズル",
    "HMA": "エイチエムエー",
    "ULTRA NEW PLANNING": "ウルトラニュープランニング",
    "Qualia": "クオリア",
    "Qualia（クオリア）": "クオリア",
    "エポック": "エポック社",
    "スタンドストーンズ": "スタンド・ストーンズ",
    "ターリン": "ターリン・インターナショナル",
    "ターリンインターナショナル": "ターリン・インターナショナル",
    "SO-TA": "スタジオソータ",
    "STUDIO SO-TA": "スタジオソータ",
}

# 個別ページ /maker/<slug> のURL。ここに無いメーカーは専用ページを作らない
MAKER_SLUGS = {
    "バンダイ": "bandai", "タカラトミーアーツ": "takaratomy-arts", "ケンエレファント": "kenelephant",
    "キタンクラブ": "kitan-club", "ブシロードクリエイティブ": "bushiroad-creative", "アミューズ": "amuse",
    "夢屋": "yumeya", "ターリン・インターナショナル": "tarlin", "トイズキャビン": "toys-cabin",
    "レインボー": "rainbow", "ブライトリンク": "bright-link", "ベネリック": "benelic",
    "スタンド・ストーンズ": "stand-stones", "クオリア": "qualia", "ホットライン": "hotline",
    "ピーナッツクラブ": "peanuts-club", "アイピーフォー": "ip4", "フリュー": "furyu",
    "エポック社": "epoch", "スタジオソータ": "so-ta", "いきもん": "ikimon",
}


def normalize_maker(name: str) -> str:
    return MAKER_ALIASES.get((name or "").strip(), (name or "").strip())


# 「全種コンプセット」として妥当な価格帯。定価合計（1回の価格×種類数）の何倍までを認めるか。
# 3倍以上の出品は、ほぼ「箱売り（同じ商品が何十個も入った1箱）」なので最安値として表示しない
SET_RATIO_MIN, SET_RATIO_MAX = 0.45, 2.3
BOX_WORDS = re.compile(r"箱売|大人買い|カートン|1BOX|１BOX|\d+\s*個入|\d+\s*回分", re.I)


def set_price_range(item: dict) -> tuple[float, float]:
    base = (item.get("price") or 400) * (item.get("kinds") or 7)
    return base * SET_RATIO_MIN, base * SET_RATIO_MAX


def plausible_set_price(item: dict, price: int | None, title: str = "") -> bool:
    if not price or (title and BOX_WORDS.search(title)):
        return False
    lo, hi = set_price_range(item)
    return lo <= price <= hi


def clean_market(item: dict) -> None:
    """すでに保存済みの market から、箱売りとみられる価格を取り除く（画像は残す）"""
    m = item.get("market")
    if not m:
        return
    for shop in ("rakuten", "yahoo"):
        if m.get(f"{shop}_min_price") and not plausible_set_price(item, m[f"{shop}_min_price"]):
            for k in ("min_price", "count", "url"):
                m.pop(f"{shop}_{k}", None)
    if not m:
        item.pop("market", None)


def norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").lower()


def name_key(name: str) -> str:
    return re.sub(r"[\W_]", "", norm(name))


def item_text(it: dict) -> str:
    return norm(" ".join([it["name"], it.get("genre") or "", it.get("description") or "",
                          *(it.get("tags") or []), *(it.get("lineup") or [])]))


def expected_pulls(n: int) -> float:
    """全n種が同じ確率で出るとき、全種そろうまでの平均回数"""
    return n * sum(1 / i for i in range(1, n + 1))


def pulls_for(n: int, target: float) -> int:
    """全種そろう確率が target を超える最小の回数"""
    p = [0.0] * (n + 1)
    p[0], t = 1.0, 0
    while p[n] < target:
        t += 1
        p = [(p[k] * k / n) + (p[k - 1] * (n - k + 1) / n if k else 0) for k in range(n + 1)]
    return t
