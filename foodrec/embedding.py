"""向量嵌入模块。

提供两条接入路径：
1. 默认的离线嵌入 `HashingTfidfEmbedder`：
   中文按「单字 + 二元组」切分，统计 TF-IDF 权重后，用特征哈希（feature hashing）
   映射到固定维度向量并做 L2 归一化。余弦相似度即为口味语义相似度。
   该方案零外部依赖、可完全离线、结果确定，适合作业环境与可复现评估。
2. 可选的开源大模型嵌入 `SentenceTransformerEmbedder`：
   当设置环境变量 FOODREC_EMBED_MODEL_DIR 指向本地开源嵌入模型
   （如 BAAI/bge-small-zh-v1.5）且安装了 sentence-transformers 时启用。

两者对外暴露一致接口：fit(docs) / embed(text) / similarity_many(query_vec, mat)。
"""
from __future__ import annotations

import math
import re
import zlib
from typing import Dict, List, Optional, Sequence

import numpy as np

from . import config

_CJK = re.compile(r"[\u4e00-\u9fff]")
_ASCII = re.compile(r"[a-zA-Z0-9]+")


def tokenize(text: str) -> List[str]:
    """中文单字 + 相邻二元组 + 英文/数字词。去除标点与空白。"""
    text = (text or "").strip()
    if not text:
        return []
    tokens: List[str] = []
    # 连续中文片段 -> 单字 + 二元组
    segments = re.findall(r"[\u4e00-\u9fff]+", text)
    for seg in segments:
        for ch in seg:
            tokens.append(ch)
        for i in range(len(seg) - 1):
            tokens.append(seg[i : i + 2])
    # 英文/数字
    for w in _ASCII.findall(text):
        tokens.append(w.lower())
    return tokens


class HashingTfidfEmbedder:
    """离线 TF-IDF 特征哈希嵌入。"""

    name = "离线TF-IDF特征哈希嵌入（fallback）"

    def __init__(self, dim: int = config.EMBED_DIM):
        self.dim = dim
        self.idf: Dict[str, float] = {}
        self._default_idf = 1.0

    def fit(self, docs: Sequence[str]) -> "HashingTfidfEmbedder":
        n = len(docs)
        df: Dict[str, int] = {}
        for doc in docs:
            for tok in set(tokenize(doc)):
                df[tok] = df.get(tok, 0) + 1
        self.idf = {tok: math.log((n + 1) / (c + 1)) + 1.0 for tok, c in df.items()}
        self._default_idf = math.log(n + 1) + 1.0 if n else 1.0
        return self

    def embed(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dim, dtype=np.float64)
        toks = tokenize(text)
        if not toks:
            return vec
        tf: Dict[str, int] = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        for tok, count in tf.items():
            weight = count * self.idf.get(tok, self._default_idf)
            idx = zlib.crc32(tok.encode("utf-8")) % self.dim
            vec[idx] += weight
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec /= norm
        return vec

    def embed_many(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim))
        return np.vstack([self.embed(t) for t in texts])


class SentenceTransformerEmbedder:
    """可选：本地开源嵌入模型（bge / m3e 等）。"""

    def __init__(self, model_dir: str, dim: int = config.EMBED_DIM):
        from sentence_transformers import SentenceTransformer  # 延迟导入

        self._model = SentenceTransformer(model_dir)
        self.dim = self._model.get_sentence_embedding_dimension()
        self.name = f"开源嵌入模型：{model_dir}"

    def fit(self, docs: Sequence[str]) -> "SentenceTransformerEmbedder":
        return self

    def embed(self, text: str) -> np.ndarray:
        vec = self._model.encode(text or "", normalize_embeddings=True)
        return np.asarray(vec, dtype=np.float64)

    def embed_many(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim))
        return np.asarray(self._model.encode(list(texts), normalize_embeddings=True), dtype=np.float64)


def get_embedder(docs: Optional[Sequence[str]] = None):
    """工厂：优先开源模型，失败则回退离线嵌入。"""
    if config.EMBED_MODEL_DIR:
        try:
            return SentenceTransformerEmbedder(config.EMBED_MODEL_DIR)
        except Exception as exc:  # noqa: BLE001
            print(f"[embedding] 开源嵌入模型加载失败，回退离线嵌入：{exc}")
    emb = HashingTfidfEmbedder(config.EMBED_DIM)
    if docs:
        emb.fit(docs)
    return emb


def similarity_many(query_vec: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """query 与矩阵每一行的余弦相似度（均假设已归一化）。结果裁剪到 [0,1]。"""
    if matrix.size == 0:
        return np.zeros((0,))
    sims = matrix @ query_vec
    return np.clip(sims, 0.0, 1.0)
