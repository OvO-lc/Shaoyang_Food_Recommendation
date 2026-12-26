"""数据层：加载原始 CSV，清洗、归一化、合并 WGS-84 坐标、抽取口味标签。

设计原则（与数据集"采集说明"保持一致）：
- 缺失一律保留为空 / None，绝不猜测填充（价格、坐标）。
- 坐标展示统一为 WGS-84；GCJ-02 记录用近似反算转换，坐标系不明的记录标注提示。
- 隐私：仅商户公开信息，无顾客个人信息。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

import pandas as pd

from . import config

# ---------------------------------------------------------------
# GCJ-02 -> WGS-84 近似转换（与 src/coordinate_processing.py 一致）
# ---------------------------------------------------------------
_PI = math.pi
_EE = 0.00669342162296594323
_A = 6378245.0


def _transform_lat(x, y):
    ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * _PI) + 20.0 * math.sin(2.0 * x * _PI)) * 2.0 / 3.0
    ret += (20.0 * math.sin(y * _PI) + 40.0 * math.sin(y / 3.0 * _PI)) * 2.0 / 3.0
    ret += (160.0 * math.sin(y / 12.0 * _PI) + 320 * math.sin(y * _PI / 30.0)) * 2.0 / 3.0
    return ret


def _transform_lon(x, y):
    ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * _PI) + 20.0 * math.sin(2.0 * x * _PI)) * 2.0 / 3.0
    ret += (20.0 * math.sin(x * _PI) + 40.0 * math.sin(x / 3.0 * _PI)) * 2.0 / 3.0
    ret += (150.0 * math.sin(x / 12.0 * _PI) + 300.0 * math.sin(x / 30.0 * _PI)) * 2.0 / 3.0
    return ret


def gcj02_to_wgs84(lat: float, lon: float):
    dlat = _transform_lat(lon - 105.0, lat - 35.0)
    dlon = _transform_lon(lon - 105.0, lat - 35.0)
    radlat = lat / 180.0 * _PI
    magic = math.sin(radlat)
    magic = 1 - _EE * magic * magic
    sqrtmagic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((_A * (1 - _EE)) / (magic * sqrtmagic) * _PI)
    dlon = (dlon * 180.0) / (_A / sqrtmagic * math.cos(radlat) * _PI)
    return lat - dlat, lon - dlon


# ---------------------------------------------------------------
# 门店数据结构
# ---------------------------------------------------------------
@dataclass
class Store:
    store_id: str
    store_name: str
    food_name: str
    food_category: str
    district_county: str
    town_street: str
    detailed_address: str
    price: Optional[float]
    price_source: str
    taste_features: str
    spiciness_level: str
    spicy_value: Optional[int]
    signature_dishes: str
    culture: str
    lat: Optional[float]
    lon: Optional[float]
    coord_note: str
    business_status: str
    source_name: str
    source_url: str
    verification_status: str
    verification_date: str
    remarks: str
    tags: List[str] = field(default_factory=list)
    culture_score: float = 0.0
    authenticity: float = 0.5
    embed_text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _s(value) -> str:
    """安全转字符串，NaN -> ''。"""
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    text = str(value).strip()
    return "" if text.lower() == "nan" else text


def _f(value) -> Optional[float]:
    text = _s(value)
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _spicy_value(level: str) -> Optional[int]:
    return config.SPICY_MAP.get(level)


def _extract_tags(text: str) -> List[str]:
    hits: List[str] = []
    for tag, keys in config.TASTE_LEXICON.items():
        if any(key in text for key in keys):
            hits.append(tag)
    return hits


def _culture_score(culture: str, verification: str) -> float:
    """风土指数：背景文本丰富度（0~1）* 0.7 + 核验可信度 * 0.3。"""
    length = len(culture)
    richness = min(1.0, length / 80.0)  # 约 80 字即视为丰富
    auth = {"已核验": 1.0, "部分核验": 0.8, "待核验": 0.5, "无法核验": 0.3}.get(verification, 0.5)
    return round(richness * 0.7 + auth * 0.3, 4)


def _load_coord_review() -> Dict[str, Dict[str, Any]]:
    """读取坐标复核表，按 store_id 建立 WGS-84 坐标索引。"""
    index: Dict[str, Dict[str, Any]] = {}
    if not config.COORD_REVIEW_CSV.exists():
        return index
    df = pd.read_csv(config.COORD_REVIEW_CSV, encoding="utf-8-sig").fillna("")
    for _, r in df.iterrows():
        index[_s(r.get("store_id"))] = {
            "wgs_lat": _f(r.get("wgs84_latitude")),
            "wgs_lon": _f(r.get("wgs84_longitude")),
            "orig_lat": _f(r.get("original_latitude")),
            "orig_lon": _f(r.get("original_longitude")),
            "system": _s(r.get("coordinate_system")),
            "status": _s(r.get("conversion_status")),
        }
    return index


def _resolve_coords(store_id, raw_lat, raw_lon, review_index):
    """综合复核表与原始坐标，返回 (lat, lon, note)。统一到 WGS-84。"""
    rec = review_index.get(store_id)
    if rec:
        status = rec["status"]
        if status in ("已转换（近似反算）", "无需转换") and rec["wgs_lat"] is not None:
            note = "WGS-84（GCJ-02 近似反算）" if "转换" in status else "WGS-84（原始）"
            return rec["wgs_lat"], rec["wgs_lon"], note
        if status == "待人工确认" and rec["orig_lat"] is not None:
            # 坐标系未确认：展示原始坐标，明确提示
            return rec["orig_lat"], rec["orig_lon"], "坐标系待确认（展示原始坐标，存在偏移风险）"
        if rec["orig_lat"] is not None:
            return rec["orig_lat"], rec["orig_lon"], "坐标系待确认（展示原始坐标，存在偏移风险）"
    # 复核表中没有 -> 看原始坐标，按 GCJ-02 近似转换用于展示
    if raw_lat is not None and raw_lon is not None:
        lat, lon = gcj02_to_wgs84(raw_lat, raw_lon)
        return round(lat, 6), round(lon, 6), "WGS-84（GCJ-02 近似反算）"
    return None, None, "无坐标（地图未收录独立 POI）"


def load_stores() -> List[Store]:
    if not config.RAW_CSV.exists():
        raise FileNotFoundError(f"找不到数据文件：{config.RAW_CSV}")

    df = pd.read_csv(config.RAW_CSV, encoding="utf-8-sig").fillna("")
    review_index = _load_coord_review()

    stores: List[Store] = []
    for _, r in df.iterrows():
        sid = _s(r.get("store_id"))
        category = _s(r.get("food_category"))
        taste = _s(r.get("taste_features"))
        dishes = _s(r.get("signature_dishes"))
        culture = _s(r.get("local_culture_background"))
        name = _s(r.get("store_name"))
        food = _s(r.get("food_name"))
        level = _s(r.get("spiciness_level"))
        verification = _s(r.get("verification_status"))

        lat = _f(r.get("latitude"))
        lon = _f(r.get("longitude"))
        lat, lon, coord_note = _resolve_coords(sid, lat, lon, review_index)

        combined = " ".join([name, food, category, taste, dishes, culture])
        tags = _extract_tags(combined)

        # 用于向量嵌入的文档：把门店所有与"口味/文化"相关的文本拼起来
        embed_text = "；".join(
            part for part in [food, category, taste, dishes, culture, "、".join(tags), level]
            if part
        )

        stores.append(Store(
            store_id=sid,
            store_name=name,
            food_name=food,
            food_category=category,
            district_county=_s(r.get("district_county")),
            town_street=_s(r.get("town_street")),
            detailed_address=_s(r.get("detailed_address")),
            price=_f(r.get("per_capita_price_cny")),
            price_source=_s(r.get("price_source")),
            taste_features=taste,
            spiciness_level=level or "未知",
            spicy_value=_spicy_value(level),
            signature_dishes=dishes,
            culture=culture,
            lat=lat,
            lon=lon,
            coord_note=coord_note,
            business_status=_s(r.get("business_status")),
            source_name=_s(r.get("source_name")),
            source_url=_s(r.get("source_url")),
            verification_status=verification,
            verification_date=_s(r.get("verification_date")),
            remarks=_s(r.get("remarks")),
            tags=tags,
            culture_score=_culture_score(culture, verification),
            authenticity={"已核验": 1.0, "部分核验": 0.8, "待核验": 0.5}.get(verification, 0.5),
            embed_text=embed_text,
        ))
    return stores


def dataset_stats(stores: List[Store]) -> Dict[str, Any]:
    """数据看板所需的统计量。"""
    total = len(stores)
    by_cat: Dict[str, int] = {}
    by_district: Dict[str, int] = {}
    by_verification: Dict[str, int] = {}
    by_spicy: Dict[str, int] = {}
    for s in stores:
        by_cat[s.food_category] = by_cat.get(s.food_category, 0) + 1
        by_district[s.district_county] = by_district.get(s.district_county, 0) + 1
        by_verification[s.verification_status] = by_verification.get(s.verification_status, 0) + 1
        by_spicy[s.spiciness_level] = by_spicy.get(s.spiciness_level, 0) + 1

    with_price = sum(1 for s in stores if s.price is not None)
    with_coord = sum(1 for s in stores if s.lat is not None)
    with_culture = sum(1 for s in stores if s.culture)

    prices = [s.price for s in stores if s.price is not None]
    price_stats = {}
    if prices:
        price_stats = {
            "min": round(min(prices), 1),
            "max": round(max(prices), 1),
            "avg": round(sum(prices) / len(prices), 1),
            "n": len(prices),
        }

    def rate(n):
        return round(n / total * 100, 1) if total else 0.0

    return {
        "total": total,
        "by_category": by_cat,
        "by_district": by_district,
        "by_verification": by_verification,
        "by_spiciness": by_spicy,
        "coverage": {
            "price": {"count": with_price, "rate": rate(with_price)},
            "coord": {"count": with_coord, "rate": rate(with_coord)},
            "culture": {"count": with_culture, "rate": rate(with_culture)},
        },
        "price_stats": price_stats,
        "taste_tags": config.TASTE_TAGS,
        "categories": config.CATEGORIES,
    }
