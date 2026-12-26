"""邵阳美食个性化推荐系统 · 后端包。

模块划分：
- config       全局配置（路径、权重、口味词表）
- data_store   数据加载 / 清洗 / 归一化 / 坐标合并 / 标签抽取
- embedding    向量嵌入（离线 TF-IDF 特征哈希嵌入 + 可选开源 bge 模型）
- recommender  个性化口味匹配打分（可解释）
- culture      美食文化介绍生成 + 游览路线
- hallucination 幻觉风险评估与校验
- evaluation   对照实验（关键词基线 vs 向量推荐）
- llm_client   可选的开源大模型客户端（Ollama / OpenAI 兼容）
- api          路由处理
- server       stdlib HTTP 服务，托管前端
"""

__version__ = "1.0.0"
