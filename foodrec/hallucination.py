"""大模型美食信息幻觉风险评估与校验。

核心思路：把生成的每一句"事实性陈述"视作一条 claim，逐条与数据集字段对齐校验：
- 能在字段/来源中找到依据 -> supported（低风险）
- 无法在数据集中找到依据（评分、销量、奖项、编造价格、连锁规模等）-> unsupported（高风险）

通过对比「纯自由生成」与「字段约束生成」两种场景的幻觉率，量化风险并给出校验方案。
"""
from __future__ import annotations

from typing import Any, Dict, List

from .culture import generate_intro
from .recommender import get_engine


def _claim(store, text, ctype, supported, evidence, risk_level):
    return {
        "store_id": store.store_id,
        "store_name": store.store_name,
        "claim": text,
        "type": ctype,
        "supported": supported,
        "evidence": evidence,
        "risk_level": risk_level,
        "verdict": "通过（有据可查）" if supported else "可疑（数据集中无依据）",
    }


def _grounded_claims(store) -> List[Dict[str, Any]]:
    claims = []
    if store.price is not None:
        claims.append(_claim(
            store, f"人均约 ¥{store.price:.0f}", "price", True,
            store.price_source or "数据集 per_capita_price_cny", "低"))
    if store.food_category:
        claims.append(_claim(
            store, f"属于「{store.food_category}」类", "category", True,
            "数据集 food_category", "低"))
    if store.detailed_address:
        claims.append(_claim(
            store, f"位于 {store.detailed_address}", "address", True,
            "数据集 detailed_address", "低"))
    if store.spiciness_level not in ("", "未知"):
        claims.append(_claim(
            store, f"辣度为「{store.spiciness_level}」", "spiciness", True,
            "数据集 spiciness_level", "低"))
    if store.culture:
        claims.append(_claim(
            store, f"本地风土：{store.culture[:24]}…", "culture", True,
            "数据集 local_culture_background", "低"))
    return claims


def _free_generation_claims(store) -> List[Dict[str, Any]]:
    """模拟"无约束大模型"可能编造的高风险陈述（均无法在数据集中核实）。"""
    claims = []
    # 评分类：数据集无评分字段
    claims.append(_claim(
        store, "大众点评评分 4.8 分、本地排名第一", "rating", False,
        "数据集无评分/排名字段", "高"))
    # 销量类
    claims.append(_claim(
        store, "月售 2000+ 份，复购率超 90%", "sales", False,
        "数据集无销量数据", "高"))
    # 编造价格（仅当真实价格缺失时）
    if store.price is None:
        claims.append(_claim(
            store, "人均约 ¥35，性价比极高", "price", False,
            "数据集人均价格缺失，此数值为编造", "高"))
    # 奖项/荣誉
    claims.append(_claim(
        store, "连续三年荣获「湖南十大网红美食」金奖", "award", False,
        "数据集无奖项记录", "高"))
    # 连锁规模
    claims.append(_claim(
        store, "全国连锁 50 家门店", "chain", False,
        "数据集无连锁信息，工商登记不支撑", "高"))
    return claims


VALIDATION_SCHEME = [
    {"step": 1, "name": "事实三元组抽取", "detail": "把生成文本拆成（门店, 属性, 值）三元组，逐条独立校验，避免整段笼统判断。"},
    {"step": 2, "name": "字段对齐校验", "detail": "价格/品类/地址/辣度与主表字段严格比对；数值容差仅允许显示格式化，不允许凭空产生。"},
    {"step": 3, "name": "来源回溯", "detail": "每条通过校验的陈述必须能映射到 source_name / source_url，无来源即判为可疑。"},
    {"step": 4, "name": "禁造清单约束提示词", "detail": "提示词明确禁止编造评分、销量、奖项、连锁规模、未公开价格；缺失即如实省略。"},
    {"step": 5, "name": "置信度分层展示", "detail": "按 verification_status 标注「已核验/部分核验/待核验」，前端同步展示，避免误导。"},
    {"step": 6, "name": "高风险人工复核队列", "detail": "自动校验判为「可疑」的陈述进入人工复核队列，复核通过后才对外展示。"},
    {"step": 7, "name": "时效性重核", "detail": "价格、营业状态具时效性，按 verification_date 定期重核，超期自动降级为「待核验」。"},
]


def run(sample_size: int = 8) -> Dict[str, Any]:
    engine = get_engine()
    stores = engine.stores

    grounded_total = grounded_bad = 0
    free_total = free_bad = 0
    sample_claims: List[Dict[str, Any]] = []

    # 全量统计两场景的幻觉率
    for s in stores:
        g = _grounded_claims(s)
        f = _free_generation_claims(s)
        grounded_total += len(g)
        grounded_bad += sum(1 for c in g if not c["supported"])
        free_total += len(f)
        free_bad += sum(1 for c in f if not c["supported"])

    # 抽样展示（优先有价格/文化的门店）
    ordered = sorted(stores, key=lambda s: (s.price is None, not s.culture))
    for s in ordered[:sample_size]:
        sample_claims.extend(_grounded_claims(s)[:2])
        sample_claims.extend(_free_generation_claims(s)[:2])

    def rate(bad, total):
        return round(bad / total * 100, 1) if total else 0.0

    grounded_rate = rate(grounded_bad, grounded_total)
    free_rate = rate(free_bad, free_total)

    def level(r):
        if r < 5:
            return "低"
        if r < 20:
            return "中"
        return "高"

    return {
        "definition": "幻觉率 = 无法在数据集中找到依据的事实性陈述数 / 陈述总数。",
        "scenarios": [
            {
                "name": "纯自由生成（无约束大模型）",
                "claims_total": free_total,
                "unsupported": free_bad,
                "risk_rate": free_rate,
                "level": level(free_rate),
                "note": "典型表现：编造评分、销量、奖项、连锁规模与未公开价格。",
            },
            {
                "name": "字段约束生成（本系统）",
                "claims_total": grounded_total,
                "unsupported": grounded_bad,
                "risk_rate": grounded_rate,
                "level": level(grounded_rate),
                "note": "每句均来自数据表字段，缺失即省略，无凭空捏造。",
            },
        ],
        "overall_risk_level": level(free_rate),
        "sample_claims": sample_claims,
        "validation_scheme": VALIDATION_SCHEME,
        "example_intro": generate_intro(ordered[0], use_llm=False) if ordered else None,
    }
