"""个性化口味推荐器。

打分 = 加权求和（0~100）：
    口味语义相似度(taste) + 辣度匹配(spicy) + 性价比(value) + 风土指数(culture)

- 口味相似度：用户偏好文本经向量嵌入后与门店向量做余弦相似度（见 embedding.py）。
- 辣度匹配：基于辣度等级差的规则分。
- 性价比：品类内相对价格分 *（0.5 + 0.5*口味相似度），越便宜越对味分越高；价格缺失则降置信度。
- 风土指数：来自 local_culture_background 的丰富度 + 来源核验可信度，用于"反网红化、保留风土"。

所有分量与权重随结果返回，保证推荐可解释、可复现。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np

from . import config
from .data_store import Store, load_stores, dataset_stats
from .embedding import get_embedder, similarity_many

# 口味余弦相似度增益：原始余弦受长文档稀释，乘系数并截断到 [0,1] 便于展示（单调，不影响排序）
TASTE_GAIN = 2.6


def _weights_for(value_priority: float) -> Dict[str, float]:
    base = dict(config.DEFAULT_WEIGHTS)
    others_sum = base["taste"] + base["spicy"] + base["culture"]
    w_value = min(0.75, base["value"] + max(0.0, min(1.0, value_priority)) * config.VALUE_PRIORITY_BOOST)
    scale = (1.0 - w_value) / others_sum if others_sum else 1.0
    return {
        "taste": base["taste"] * scale,
        "spicy": base["spicy"] * scale,
        "value": w_value,
        "culture": base["culture"] * scale,
    }


def _spicy_match(user_level: str, store: Store) -> (float, str):
    if user_level not in config.SPICY_MAP:
        return 0.6, "口味辣度未指定，辣度按中性计"
    uv = config.SPICY_MAP[user_level]
    if store.spiciness_level in config.SPICY_FLEXIBLE:
        return 0.85, "该店辣度可调整"
    sv = store.spicy_value
    if sv is None:
        return 0.5, "该店辣度信息缺失"
    diff = abs(uv - sv)
    score = 1.0 - diff / 3.0
    if diff == 0:
        note = f"辣度完全匹配（{user_level}）"
    else:
        note = f"辣度接近（你选{user_level}，该店{store.spiciness_level}）"
    return score, note


class RecommenderEngine:
    def __init__(self) -> None:
        self.stores: List[Store] = load_stores()
        self.docs = [s.embed_text for s in self.stores]
        self.embedder = get_embedder(self.docs)
        self.matrix = self.embedder.embed_many(self.docs)
        self.embedder_name = getattr(self.embedder, "name", "向量嵌入")
        # 品类内价格区间，用于性价比归一化
        self._price_range: Dict[str, tuple] = {}
        for cat in config.CATEGORIES:
            prices = [s.price for s in self.stores if s.food_category == cat and s.price is not None]
            if prices:
                self._price_range[cat] = (min(prices), max(prices))
        all_prices = [s.price for s in self.stores if s.price is not None]
        if all_prices:
            self._price_range["__all__"] = (min(all_prices), max(all_prices))

    # ---------- 性价比 ----------
    def _value_score(self, store: Store, taste_sim: float) -> (float, float, bool):
        """返回 (value_score, confidence, price_known)。"""
        if store.price is None:
            # 价格缺失：给中性偏低分，低置信度
            return 0.42, 0.35, False
        rng = self._price_range.get(store.food_category) or self._price_range.get("__all__")
        if not rng or rng[1] <= rng[0]:
            price_score = 0.6
        else:
            lo, hi = rng
            price_score = 1.0 - (store.price - lo) / (hi - lo)
            price_score = max(0.05, min(1.0, price_score))
        # 便宜 + 对味 = 高性价比
        value = price_score * (0.5 + 0.5 * taste_sim)
        return round(max(0.0, min(1.0, value)), 4), 1.0, True

    # ---------- 推荐主函数 ----------
    def recommend(self, prefs: Dict[str, Any]) -> Dict[str, Any]:
        spiciness = (prefs.get("spiciness") or "不限").strip()
        tags = prefs.get("taste_tags") or []
        free_text = (prefs.get("free_text") or "").strip()
        budget = prefs.get("budget")
        categories = prefs.get("categories") or []
        value_priority = float(prefs.get("value_priority", 0.5) or 0.5)
        top_n = int(prefs.get("top_n", 12) or 12)

        budget_val: Optional[float] = None
        if budget not in (None, "", 0, "0"):
            try:
                budget_val = float(budget)
            except (ValueError, TypeError):
                budget_val = None
        budget_val = budget_val if (budget_val and budget_val > 0) else None

        weights = _weights_for(value_priority)

        # 组合查询文本并嵌入
        query_text = "；".join([t for t in [free_text, "、".join(tags), spiciness if spiciness != "不限" else ""] if t])
        qvec = self.embedder.embed(query_text)
        taste_sims = similarity_many(qvec, self.matrix)

        results: List[Dict[str, Any]] = []
        excluded_over_budget = 0
        excluded_category = 0

        for i, store in enumerate(self.stores):
            if categories and store.food_category not in categories:
                excluded_category += 1
                continue
            if budget_val is not None and store.price is not None and store.price > budget_val:
                excluded_over_budget += 1
                continue

            taste_raw = float(taste_sims[i]) if len(taste_sims) else 0.0
            # 余弦值受文档长度稀释，做单调增益以便该维度可比、可解释（不改变排序）
            taste_sim = min(1.0, taste_raw * TASTE_GAIN)
            spicy_score, spicy_note = _spicy_match(spiciness, store)
            value_score, value_conf, price_known = self._value_score(store, taste_sim)
            culture_score = store.culture_score

            final = (
                weights["taste"] * taste_sim
                + weights["spicy"] * spicy_score
                + weights["value"] * value_score
                + weights["culture"] * culture_score
            )
            score = round(final * 100, 1)

            item = store.to_dict()
            item.update({
                "score": score,
                "components": {
                    "taste": round(taste_sim, 4),
                    "taste_raw": round(taste_raw, 4),
                    "spicy": round(spicy_score, 4),
                    "value": round(value_score, 4),
                    "culture": round(culture_score, 4),
                },
                "weights": {k: round(v, 4) for k, v in weights.items()},
                "price_known": price_known,
                "value_confidence": round(value_conf, 2),
                "reasons": self._reasons(store, taste_sim, spicy_note, value_score, price_known, culture_score, tags),
            })
            results.append(item)

        results.sort(key=lambda x: x["score"], reverse=True)
        top = results[:top_n]

        return {
            "prefs": {
                "spiciness": spiciness,
                "taste_tags": tags,
                "free_text": free_text,
                "budget": budget_val,
                "categories": categories,
                "value_priority": value_priority,
            },
            "weights": {k: round(v, 4) for k, v in weights.items()},
            "embedder": self.embedder_name,
            "query_text": query_text,
            "candidates": len(results),
            "excluded_over_budget": excluded_over_budget,
            "excluded_category": excluded_category,
            "results": top,
        }

    # ---------- 可解释理由 ----------
    def _reasons(self, store, taste_sim, spicy_note, value_score, price_known, culture_score, tags) -> List[str]:
        reasons: List[str] = []
        if taste_sim >= 0.5:
            hit = "、".join([t for t in tags if t in store.tags]) or store.food_name or store.food_category
            reasons.append(f"口味高度契合（{hit}），语义相似度 {taste_sim:.2f}")
        elif taste_sim >= 0.25:
            reasons.append(f"口味有一定契合（语义相似度 {taste_sim:.2f}）")
        reasons.append(spicy_note)
        if price_known:
            if value_score >= 0.5:
                reasons.append(f"人均 ¥{store.price:.0f}，同品类中性价比较高")
            else:
                reasons.append(f"人均 ¥{store.price:.0f}，价格偏高")
        else:
            reasons.append("人均价格未公开，性价比待核验")
        if culture_score >= 0.7 and store.culture:
            snippet = store.culture[:28].replace("\n", " ")
            reasons.append(f"风土背景扎实：{snippet}…")
        elif culture_score < 0.4:
            reasons.append("风土背景资料较少，本地文化信息待补充")
        return reasons


# 单例
_ENGINE: Optional[RecommenderEngine] = None


def get_engine() -> RecommenderEngine:
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = RecommenderEngine()
    return _ENGINE
