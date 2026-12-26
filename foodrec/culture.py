"""美食文化介绍生成 + 游览路线规划。

文化介绍默认由「数据集字段 + 模板」拼接而成（严格 grounded，见幻觉评估），
若配置了开源大模型则在其基础上润色（同样只给数据集事实，禁止编造）。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List

from . import llm_client
from .data_store import Store

# 邵阳各地代表性风物关键词（仅用于概览段落措辞，均来自数据集已有表述）
_DISTRICT_FLAVOR = {
    "武冈市": "武冈卤菜为省级非物质文化遗产，卤香醇厚、回味悠长",
    "隆回县": "隆回腊味与花瑶民俗饮食相映成趣，腊香浓郁",
    "城步苗族自治县": "城步油茶与苗家土菜体现苗乡山地饮食传统",
    "新宁县": "新宁血酱鸭是崀山一带的招牌乡土菜",
    "邵东市": "邵东黄花菜是国家地理标志产品",
    "洞口县": "洞口雪峰蜜桔皮薄汁多、甜味突出",
    "大祥区": "邵阳米粉是本地早餐与夜宵的灵魂",
    "双清区": "城区粉面与农家菜并存，烟火气十足",
}


def generate_intro(store: Store, use_llm: bool = True) -> Dict[str, Any]:
    """生成单店美食文化介绍。返回 {text, source}。"""
    grounded_parts: List[str] = []
    # 1) 主打与口味
    if store.food_name:
        grounded_parts.append(f"主打「{store.food_name}」")
    if store.signature_dishes:
        grounded_parts.append(f"代表菜品有{store.signature_dishes}")
    if store.taste_features:
        grounded_parts.append(f"口味特点为{store.taste_features}")
    if store.spiciness_level and store.spiciness_level not in ("未知",):
        grounded_parts.append(f"辣度属{store.spiciness_level}")
    head = "，".join(grounded_parts[:4])

    district = store.district_county or ""
    flavor = _DISTRICT_FLAVOR.get(district, "")

    body = (store.culture or "").strip()
    text_parts: List[str] = []
    if store.store_name:
        text_parts.append(f"【{store.store_name}】")
    if head:
        text_parts.append(f"{head}。")
    if body:
        text_parts.append(body)
    elif flavor:
        text_parts.append(f"{district}一带的饮食特色：{flavor}。")
    if store.detailed_address:
        text_parts.append(f"门店位于{store.detailed_address}。")
    text = "".join(text_parts).strip()
    source = "template(grounded)"

    if use_llm and llm_client.available() and text:
        prompt = (
            "你是邵阳本地美食文化编辑。请仅依据给定事实，把这些信息整理成一段"
            "120字以内、有温度但不夸张的本地美食介绍，禁止编造评分、销量、奖项、价格或地址。\n"
            f"事实：{text}"
        )
        polished = llm_client.chat(
            "只使用用户提供的事实，不添加任何未经证实的信息；若事实不足则如实省略。",
            prompt,
        )
        if polished:
            text = polished
            source = "llm(grounded)"

    return {"store_id": store.store_id, "text": text, "source": source}


def cuisine_overview(stores: List[Store]) -> Dict[str, Any]:
    """邵阳美食整体概览（基于数据集聚类 + 各地风物）。"""
    from collections import Counter

    cat = Counter(s.food_category for s in stores)
    dist = Counter(s.district_county for s in stores)
    top_districts = [d for d, _ in dist.most_common(4)]
    flavor_lines = [f"{d}：{_DISTRICT_FLAVOR[d]}" for d in top_districts if d in _DISTRICT_FLAVOR]

    text = (
        "邵阳地处湘中偏西南，饮食以湘菜为底，讲究香辣、咸鲜与烟熏腊味的融合。"
        f"本数据集覆盖 {len(stores)} 家门店，其中米粉 {cat.get('米粉', 0)} 家、"
        f"地方菜 {cat.get('地方菜', 0)} 家、小吃 {cat.get('小吃', 0)} 家、"
        f"特产零售 {cat.get('特产零售', 0)} 家。"
        "米粉、血酱鸭、武冈卤菜、腊味与苗乡油茶、邵东黄花菜、洞口蜜桔等，"
        "共同构成邵阳「一县一品」的乡土风味版图。"
    )
    if flavor_lines:
        text += "代表区县风味——" + "；".join(flavor_lines) + "。"

    return {
        "text": text,
        "categories": dict(cat),
        "districts": dict(dist),
    }


# ---------------------------------------------------------------
# 游览路线：对带坐标的门店做最近邻排序
# ---------------------------------------------------------------
def _haversine(a, b):
    lat1, lon1 = a
    lat2, lon2 = b
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def plan_route(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """输入推荐结果（含 lat/lon），返回按最近邻串起来的路线。"""
    points = [it for it in items if it.get("lat") is not None and it.get("lon") is not None]
    if len(points) <= 1:
        return {
            "ordered": points,
            "total_km": 0.0,
            "segments": [],
            "note": "带坐标的门店不足两家，无法串联路线。",
        }

    # 起点：纬度最小（最南）者，便于自南向北游览
    points_sorted = sorted(points, key=lambda x: x["lat"])
    remaining = points_sorted[:]
    ordered = [remaining.pop(0)]
    while remaining:
        last = ordered[-1]
        nxt = min(remaining, key=lambda x: _haversine((last["lat"], last["lon"]), (x["lat"], x["lon"])))
        remaining.remove(nxt)
        ordered.append(nxt)

    segments = []
    total = 0.0
    for i in range(len(ordered) - 1):
        a, b = ordered[i], ordered[i + 1]
        d = _haversine((a["lat"], a["lon"]), (b["lat"], b["lon"]))
        total += d
        segments.append({
            "from": a["store_id"], "to": b["store_id"], "km": round(d, 2),
        })

    return {
        "ordered": [
            {"store_id": o["store_id"], "store_name": o.get("store_name"), "lat": o["lat"], "lon": o["lon"]}
            for o in ordered
        ],
        "total_km": round(total, 2),
        "segments": segments,
        "note": f"已按最近邻串联 {len(ordered)} 家带坐标门店，直线总里程约 {total:.1f} 公里（仅供游览参考，实际驾车/步行请以导航为准）。",
    }
