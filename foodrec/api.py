"""API 路由处理：把各模块能力封装为前端可调用的 JSON。"""
from __future__ import annotations

from typing import Any, Dict, List

from . import config, evaluation, hallucination, llm_client
from .culture import cuisine_overview, generate_intro, plan_route
from .data_store import dataset_stats
from .recommender import get_engine


class Api:
    def __init__(self) -> None:
        self.engine = get_engine()
        self._eval_cache = None
        self._hall_cache = None

    # ---------- 元信息 ----------
    def meta(self) -> Dict[str, Any]:
        stats = dataset_stats(self.engine.stores)
        return {
            "app": "邵阳美食个性化推荐系统",
            "version": "1.0.0",
            "embedder": self.engine.embedder_name,
            "llm_available": llm_client.available(),
            "llm_model": config.LLM_MODEL if llm_client.available() else "未配置（使用字段约束模板生成）",
            "stats": stats,
            "spicy_levels": config.SPICY_LEVELS,
            "taste_tags": config.TASTE_TAGS,
            "categories": config.CATEGORIES,
            "default_weights": config.DEFAULT_WEIGHTS,
        }

    # ---------- 门店全量 ----------
    def stores(self) -> Dict[str, Any]:
        return {"count": len(self.engine.stores), "stores": [s.to_dict() for s in self.engine.stores]}

    # ---------- 推荐 ----------
    def recommend(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        result = self.engine.recommend(payload)
        result["route"] = plan_route(result["results"])
        # 为 Top5 预生成文化介绍
        intros = {}
        for item in result["results"][:5]:
            store = next((s for s in self.engine.stores if s.store_id == item["store_id"]), None)
            if store:
                intros[store.store_id] = generate_intro(store, use_llm=False)["text"]
        result["top_intros"] = intros
        return result

    # ---------- 地图 ----------
    def map_data(self) -> Dict[str, Any]:
        points = []
        for s in self.engine.stores:
            d = s.to_dict()
            points.append({
                "store_id": s.store_id,
                "store_name": s.store_name,
                "food_name": s.food_name,
                "category": s.food_category,
                "district": s.district_county,
                "address": s.detailed_address,
                "price": s.price,
                "spiciness_level": s.spiciness_level,
                "tags": s.tags,
                "lat": s.lat,
                "lon": s.lon,
                "coord_note": s.coord_note,
                "verification_status": s.verification_status,
                "culture_score": s.culture_score,
                "has_coord": s.lat is not None,
                "source_name": s.source_name,
            })
        with_coord = sum(1 for p in points if p["has_coord"])
        return {"points": points, "with_coord": with_coord, "total": len(points)}

    # ---------- 文化介绍 ----------
    def culture(self, store_id: str, use_llm: bool = True) -> Dict[str, Any]:
        store = next((s for s in self.engine.stores if s.store_id == store_id), None)
        if not store:
            return {"error": "门店不存在"}
        intro = generate_intro(store, use_llm=use_llm)
        intro["store"] = store.to_dict()
        return intro

    def overview(self) -> Dict[str, Any]:
        return cuisine_overview(self.engine.stores)

    # ---------- 评估 ----------
    def evaluation(self) -> Dict[str, Any]:
        if self._eval_cache is None:
            self._eval_cache = evaluation.run()
        return self._eval_cache

    # ---------- 幻觉 ----------
    def hallucination(self) -> Dict[str, Any]:
        if self._hall_cache is None:
            self._hall_cache = hallucination.run()
        return self._hall_cache

    # ---------- 参考文献 ----------
    def references(self) -> Dict[str, Any]:
        return {"references": REFERENCES}


# ---------------------------------------------------------------
# 参考文献（数据来源 + 方法学）
# ---------------------------------------------------------------
REFERENCES: List[Dict[str, str]] = [
    {"type": "数据来源", "title": "邵阳市人民政府 · 邵阳美食专题", "url": "https://www.shaoyang.gov.cn/shaoyang/sysms/202605/4450c371d18c4ed7bc531e1ade845caa.shtml", "note": "米粉等地方美食背景"},
    {"type": "数据来源", "title": "武冈市人民政府 · 武冈卤菜（省级非遗）", "url": "https://www.wugang.gov.cn/wugang/wgms/201305/3890d88735454c9882bbc73203d19bb6.shtml", "note": "武冈卤菜风土背景"},
    {"type": "数据来源", "title": "隆回县人民政府《食在隆回》", "url": "https://www.longhui.gov.cn/longhui/szlh/202405/86ba43d3107d40a5b07b3f2151f9edc2.shtml", "note": "隆回腊味/花瑶饮食"},
    {"type": "数据来源", "title": "城步苗族自治县 · 油茶文化条例", "url": "https://www.chengbu.gov.cn/chengbu/tzgg/202506/c6feb168f89d4b5fbd4a773b9c5fe4f9.shtml", "note": "城步苗乡油茶文化"},
    {"type": "数据来源", "title": "新宁县人民政府 · 血酱鸭", "url": "https://xinning.gov.cn/xinning/lyms/202204/ec03caed79cc494cbb56efad06190756.shtml", "note": "新宁血酱鸭"},
    {"type": "数据来源", "title": "邵东市人民政府 · 黄花菜", "url": "http://shaodong.gov.cn/shaodong/xaingczx/202103/58052e85ce6e49bfb11208c2a008cc93.shtml", "note": "邵东黄花菜地理标志"},
    {"type": "数据来源", "title": "邵阳日报《宝庆杂菜万家香》", "url": "https://szb.shaoyangnews.net.cn/szb/syrb/pad/content/202012/27/content_3889.html", "note": "地方饮食文化"},
    {"type": "数据来源", "title": "360地图 POI（门店名称/地址/坐标）", "url": "https://map.360.cn/", "note": "地图 POI 与内嵌坐标(GCJ-02)"},
    {"type": "方法学", "title": "Salton & Buckley. Term-weighting approaches in automatic text retrieval. IPM, 1988.", "url": "https://doi.org/10.1016/0306-4573(88)90021-0", "note": "TF-IDF 词项加权"},
    {"type": "方法学", "title": "Weinberger et al. Feature hashing for large scale multitask learning. ICML, 2009.", "url": "https://arxiv.org/abs/0902.2206", "note": "特征哈希（hashing trick）向量化"},
    {"type": "方法学", "title": "Xiao et al. C-Pack: Packed Resources For General Chinese Embeddings (BAAI bge). 2023.", "url": "https://arxiv.org/abs/2309.07597", "note": "中文开源嵌入模型 bge-small-zh-v1.5（可选接入）"},
    {"type": "方法学", "title": "Järvelin & Kekäläinen. Cumulated gain-based evaluation of IR techniques. TOIS, 2002.", "url": "https://doi.org/10.1145/582415.582418", "note": "NDCG 评测指标"},
    {"type": "方法学", "title": "Ji et al. Survey of Hallucination in Natural Language Generation. ACM CSUR, 2023.", "url": "https://arxiv.org/abs/2202.03629", "note": "大模型幻觉综述与分类"},
    {"type": "开源工具", "title": "Ollama（本地开源大模型运行时，可加载 Qwen2.5 / Llama 等）", "url": "https://ollama.com/", "note": "可选生成后端"},
    {"type": "开源工具", "title": "Leaflet / OpenStreetMap（交互地图）", "url": "https://leafletjs.com/", "note": "前端地图可视化"},
]
