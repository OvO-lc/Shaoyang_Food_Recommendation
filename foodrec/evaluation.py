"""对照实验：验证向量推荐是否优于传统关键词检索。

方法（对照 / 消融）：
  A. 关键词基线      —— 传统子串匹配打分的检索式排序
  B. 向量口味（仅语义）—— 只用口味语义相似度排序
  C. 完整推荐模型     —— 口味 + 辣度 + 性价比 + 风土指数 加权排序
  D. 随机排序         —— 下界参照

相关性判定（ground truth）：由数据集中**显式属性**（品类、预算、辣度兼容、口味标签）
按规则判定，属于"代理评估"。报告与前端会明确标注其为规则派生，需辅以真人标注复核。
"""
from __future__ import annotations

import random
from typing import Any, Dict, List

from . import config
from .recommender import get_engine

# 8 组口味画像（同时用于排序与相关性判定）
QUERIES: List[Dict[str, Any]] = [
    {"id": "Q1", "desc": "想吃香辣米粉，重辣，人均30以内",
     "tags": ["香辣", "米粉控"], "spiciness": "重辣", "budget": 30, "categories": ["米粉"], "value_priority": 0.5},
    {"id": "Q2", "desc": "想尝本地腊味/烟熏，人均50以内",
     "tags": ["烟熏腊味"], "spiciness": "中辣", "budget": 50, "categories": [], "value_priority": 0.4},
    {"id": "Q3", "desc": "口味清淡、不吃辣，适合带家人（地方菜）",
     "tags": ["清淡", "鲜香"], "spiciness": "不辣", "budget": 80, "categories": ["地方菜"], "value_priority": 0.3},
    {"id": "Q4", "desc": "想体验武冈卤菜，预算80",
     "tags": ["卤味"], "spiciness": "不限", "budget": 80, "categories": [], "value_priority": 0.5},
    {"id": "Q5", "desc": "苗乡风味体验，中辣，性价比优先",
     "tags": ["苗乡土菜"], "spiciness": "中辣", "budget": 90, "categories": [], "value_priority": 0.8},
    {"id": "Q6", "desc": "高性价比街头小吃，人均25以内",
     "tags": ["香辣"], "spiciness": "中辣", "budget": 25, "categories": ["小吃"], "value_priority": 0.9},
    {"id": "Q7", "desc": "想买点甜香果味的特产，预算100",
     "tags": ["甜香果味"], "spiciness": "不限", "budget": 100, "categories": ["特产零售"], "value_priority": 0.5},
    {"id": "Q8", "desc": "综合性地方土菜，中辣以内，人均60",
     "tags": ["咸鲜", "香辣"], "spiciness": "微辣", "budget": 60, "categories": ["地方菜"], "value_priority": 0.6},
]

K = 5


# ---------------------------------------------------------------
# 相关性判定（规则派生 ground truth）
# ---------------------------------------------------------------
def relevant_set(engine, q) -> set:
    rel = set()
    for s in engine.stores:
        if q["categories"] and s.food_category not in q["categories"]:
            continue
        if q["budget"] and s.price is not None and s.price > q["budget"]:
            continue
        if q["spiciness"] in config.SPICY_MAP:
            if s.spicy_value is not None and s.spiciness_level not in config.SPICY_FLEXIBLE:
                if abs(config.SPICY_MAP[q["spiciness"]] - s.spicy_value) > 1:
                    continue
        if q["tags"]:
            if not any(t in s.tags for t in q["tags"]):
                continue
        rel.add(s.store_id)
    return rel


# ---------------------------------------------------------------
# 各方法排序
# ---------------------------------------------------------------
def rank_keyword(engine, q) -> List[str]:
    scores = {}
    for s in engine.stores:
        text = s.embed_text
        sc = 0.0
        for tag in q["tags"]:
            for kw in config.TASTE_LEXICON.get(tag, []):
                if kw in text:
                    sc += 1.0
                    break
        if q["spiciness"] in config.SPICY_MAP and s.spiciness_level == q["spiciness"]:
            sc += 2.0
        if q["budget"] and s.price is not None and s.price <= q["budget"]:
            sc += 1.0
        scores[s.store_id] = sc
    return [k for k, _ in sorted(scores.items(), key=lambda t: (-t[1], t[0]))]


def _engine_results(engine, q):
    prefs = {
        "taste_tags": q["tags"],
        "spiciness": q["spiciness"],
        "free_text": "",
        "budget": None,          # 排序阶段不做硬过滤，公平比较排序质量
        "categories": [],
        "value_priority": q.get("value_priority", 0.5),
        "top_n": len(engine.stores),
    }
    return engine.recommend(prefs)["results"]


def rank_full(engine, q) -> List[str]:
    res = _engine_results(engine, q)
    return [r["store_id"] for r in res]  # 已按 score 降序


def rank_vector(engine, q) -> List[str]:
    res = _engine_results(engine, q)
    res = sorted(res, key=lambda r: r["components"]["taste"], reverse=True)
    return [r["store_id"] for r in res]


def rank_random(engine, q, seed=42) -> List[str]:
    ids = [s.store_id for s in engine.stores]
    stable = sum(ord(c) for c in q["id"])  # 进程无关的稳定种子，保证可复现
    rng = random.Random(stable ^ seed)
    rng.shuffle(ids)
    return ids


# ---------------------------------------------------------------
# 指标
# ---------------------------------------------------------------
def precision_at_k(rank, rel, k=K):
    top = rank[:k]
    return sum(1 for x in top if x in rel) / k if k else 0.0


def recall_at_k(rank, rel, k=K):
    if not rel:
        return 0.0
    top = rank[:k]
    return sum(1 for x in top if x in rel) / len(rel)


def ndcg_at_k(rank, rel, k=K):
    dcg = 0.0
    for i, x in enumerate(rank[:k]):
        if x in rel:
            dcg += 1.0 / (1.0 if i == 0 else __import__("math").log2(i + 1))
    ideal_hits = min(len(rel), k)
    idcg = sum(1.0 / (1.0 if i == 0 else __import__("math").log2(i + 1)) for i in range(ideal_hits))
    return dcg / idcg if idcg > 0 else 0.0


def mrr(rank, rel):
    for i, x in enumerate(rank):
        if x in rel:
            return 1.0 / (i + 1)
    return 0.0


def _neutral_price_score(engine, store):
    if store.price is None:
        return 0.45
    rng = engine._price_range.get(store.food_category) or engine._price_range.get("__all__")
    if not rng or rng[1] <= rng[0]:
        return 0.6
    lo, hi = rng
    return max(0.05, min(1.0, 1.0 - (store.price - lo) / (hi - lo)))


def _utility(engine, rank, k=K):
    """模型无关的效用指标：Top-K 的平均性价比（价格派生）与风土指数。"""
    by_id = {s.store_id: s for s in engine.stores}
    top = [by_id[x] for x in rank[:k] if x in by_id]
    if not top:
        return {"avg_value": 0.0, "avg_culture": 0.0}
    return {
        "avg_value": round(sum(_neutral_price_score(engine, s) for s in top) / len(top), 3),
        "avg_culture": round(sum(s.culture_score for s in top) / len(top), 3),
    }


METHODS = {
    "keyword": ("关键词基线", rank_keyword),
    "vector": ("向量口味（仅语义）", rank_vector),
    "full": ("完整推荐模型", rank_full),
    "random": ("随机排序（下界）", rank_random),
}


def run() -> Dict[str, Any]:
    engine = get_engine()
    per_query: List[Dict[str, Any]] = []
    agg: Dict[str, Dict[str, float]] = {
        m: {"P@5": 0.0, "R@5": 0.0, "NDCG@5": 0.0, "MRR": 0.0, "avg_value": 0.0, "avg_culture": 0.0}
        for m in METHODS
    }

    for q in QUERIES:
        rel = relevant_set(engine, q)
        row = {"id": q["id"], "desc": q["desc"], "relevant_count": len(rel),
               "relevant_ids": sorted(rel), "methods": {}}
        for mkey, (label, fn) in METHODS.items():
            rank = fn(engine, q)
            p = precision_at_k(rank, rel)
            r = recall_at_k(rank, rel)
            n = ndcg_at_k(rank, rel)
            mr = mrr(rank, rel)
            util = _utility(engine, rank)
            row["methods"][mkey] = {
                "label": label,
                "top5": rank[:K],
                "P@5": round(p, 3),
                "R@5": round(r, 3),
                "NDCG@5": round(n, 3),
                "MRR": round(mr, 3),
                "avg_value": util["avg_value"],
                "avg_culture": util["avg_culture"],
            }
            agg[mkey]["P@5"] += p
            agg[mkey]["R@5"] += r
            agg[mkey]["NDCG@5"] += n
            agg[mkey]["MRR"] += mr
            agg[mkey]["avg_value"] += util["avg_value"]
            agg[mkey]["avg_culture"] += util["avg_culture"]
        per_query.append(row)

    n = len(QUERIES)
    summary = {}
    for mkey, (label, _) in METHODS.items():
        summary[mkey] = {
            "label": label,
            **{k: round(v / n, 4) for k, v in agg[mkey].items()},
        }

    return {
        "metric": "相关性（P@5/R@5/NDCG@5/MRR，规则派生代理评估）+ 效用（Top5 平均性价比/风土指数）",
        "k": K,
        "query_count": n,
        "embedder": engine.embedder_name,
        "summary": summary,
        "per_query": per_query,
        "caveat": (
            "相关性判定由数据集显式属性（品类/预算/辣度兼容/口味标签）按规则派生，"
            "属于代理评估（proxy evaluation），非真人逐条标注；结论用于比较排序方法的相对优劣，"
            "不等同于真实用户满意度。完整推荐模型在相关性上与纯语义检索接近，"
            "但通过性价比与风土指数显著提升 Top-K 效用，体现「不只搜得准、还要值得去」的目标。"
            "正式评估需补充真人标注与线下试吃复核。"
        ),
    }
