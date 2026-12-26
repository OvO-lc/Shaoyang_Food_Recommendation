<div align="center">

# 🍜 邵阳美食 · 个性化口味推荐与美食文化地图

**基于开源向量嵌入的本地美食推荐系统 —— 口味匹配打分 · 交互美食地图 · 风土文化 · 幻觉校验**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![No Web Framework](https://img.shields.io/badge/backend-stdlib%20HTTP-2ea44f)
![Frontend](https://img.shields.io/badge/frontend-Vanilla%20JS%20%2B%20Leaflet-e0802f)
![Offline Ready](https://img.shields.io/badge/offline-ready-success)
![License](https://img.shields.io/badge/license-MIT-blue)

</div>

---

## 📖 项目简介

本项目在**邵阳本地 44 家特色美食门店数据集**基础上，实现「**开源向量嵌入 + 个性化口味匹配打分**」的完整应用：输入个人口味偏好，自动筛选**高性价比、符合口味**的门店，并配套**交互美食地图、游览路线、美食文化介绍、对照实验与幻觉校验方案**。

> 核心能力**完全可离线运行**：向量嵌入内置离线实现（TF-IDF 特征哈希），大模型为**可选增强**（Ollama / OpenAI 兼容接口）。无需任何 Web 框架，仅依赖 Python 标准库 + `pandas` + `numpy`。

---

## ✨ 功能特性

| 模块 | 说明 |
| --- | --- |
| 🎯 个性化推荐 | 口味语义相似度 + 辣度匹配 + 性价比 + 风土指数加权打分，结果**逐项可解释** |
| 🧭 交互美食地图 | Leaflet 地图、品类着色、推荐高亮、**最近邻游览路线**、门店风土文化弹窗 |
| 📊 数据看板 | 门店总量 / 品类 / 区县 / 核验状态 / 字段覆盖率可视化，支持搜索筛选 |
| 🧪 对照实验 | 关键词基线 vs 纯向量 vs 完整模型 vs 随机，P@5 / R@5 / NDCG@5 / MRR + 效用指标 |
| 🛡️ 幻觉校验 | 逐条 claim 与数据集字段对齐，量化幻觉率，附**七步校验方案** |
| 🔌 可插拔升级 | 一键切换开源 bge 中文嵌入模型；可选接入 Ollama/Qwen 等开源大模型 |

---

## 🚀 快速开始

```bash
# 1) 安装依赖（核心仅需 pandas + numpy）
pip install -r requirements.txt

# 2) 启动 Web 应用（自动打开 http://127.0.0.1:8848/）
python run.py

# 仅启动服务、不自动打开浏览器
python run.py --no-browser
```

### 可选：接入开源模型

| 环境变量 | 作用 | 默认 |
| --- | --- | --- |
| `FOODREC_HOST` / `FOODREC_PORT` | 服务地址与端口 | `127.0.0.1` / `8848` |
| `FOODREC_EMBED_MODEL_DIR` | 本地开源嵌入模型目录（如 `BAAI/bge-small-zh-v1.5`），配置即替换离线嵌入 | 空（离线嵌入） |
| `FOODREC_LLM_BASE_URL` | 开源大模型 OpenAI 兼容地址（如 `http://127.0.0.1:11434/v1`） | 空（字段约束模板） |
| `FOODREC_LLM_MODEL` | 模型名（如 `qwen2.5:7b`） | `qwen2.5:7b` |

---

## 🗂️ 目录结构

```
Shaoyang_Food_Recommendation/
├─ run.py                      # 启动入口
├─ requirements.txt
├─ data/                       # 数据集（主表 / 核验表 / 坐标复核 / 汇总 xlsx）
│  ├─ raw_food_data.csv        #   44 家门店 × 22 字段主表
│  ├─ manual_verification.csv  #   逐店核验记录
│  ├─ processed/coordinate_review.csv  # WGS-84 坐标复核
│  └─ 采集说明.md / 字段说明.txt
├─ foodrec/                    # 后端（纯标准库 HTTP，无 Web 框架依赖）
│  ├─ config.py                #   全局配置（路径 / 权重 / 口味词表）
│  ├─ data_store.py            #   加载 / 清洗 / 归一化 / 坐标合并 / 标签抽取
│  ├─ embedding.py             #   向量嵌入（离线 TF-IDF 哈希 + 可选 bge）
│  ├─ recommender.py           #   个性化口味匹配打分（可解释）
│  ├─ culture.py               #   美食文化介绍 + 游览路线（最近邻）
│  ├─ hallucination.py         #   幻觉风险评估与校验
│  ├─ evaluation.py            #   对照实验（关键词 vs 向量 vs 完整模型）
│  ├─ llm_client.py            #   可选开源大模型客户端
│  ├─ api.py                   #   API 路由
│  └─ server.py                #   stdlib HTTP 服务
├─ web/                        # 交互式前端（原生 JS + Leaflet）
│  ├─ index.html
│  ├─ css/style.css
│  └─ js/app.js
├─ scripts/build_reports.py    # 生成对照实验报告 / 幻觉报告 / 文化介绍 / 参考文献
├─ outputs/                    # 地图可视化结果（folium 静态图 + 交互应用）
├─ reports/                    # 对照实验报告、幻觉风险评估报告、美食文化介绍
└─ references/参考文献.md
```

---

## 🧠 推荐算法

综合得分（0–100）：

```
Score = w1·口味语义相似度 + w2·辣度匹配 + w3·性价比 + w4·风土指数
```

- **口味语义相似度**：用户偏好文本向量化后与门店向量求余弦（离线 TF-IDF 特征哈希，可换 bge 模型）。
- **辣度匹配**：辣度等级差规则分。
- **性价比**：品类内相对价格分 ×（0.5 + 0.5·口味相似度）；价格缺失降置信度并提示「待核验」。
- **风土指数**：文化背景丰富度 × 来源核验可信度 —— 用于**保留风土人情、抑制网红化流水推荐**。
- 「性价比优先」滑块动态调整 `w3` 与其余权重占比。所有分量与权重随结果返回，前端逐项展示。

---

## 🧪 对照实验结果（节选）

来自 8 组口味画像、K=5 的代理评估（详见 [`reports/对照实验报告.md`](reports/对照实验报告.md)）：

| 方法 | P@5 | R@5 | NDCG@5 | MRR | Top5性价比 | Top5风土 |
| --- | --- | --- | --- | --- | --- | --- |
| 关键词基线 | 0.400 | 0.430 | 0.518 | 0.542 | 0.495 | 0.757 |
| 向量口味（仅语义） | 0.500 | 0.713 | 0.872 | 0.854 | 0.483 | 0.723 |
| **完整推荐模型** | **0.525** | **0.738** | 0.825 | 0.844 | **0.544** | **0.736** |
| 随机排序（下界） | 0.125 | 0.095 | 0.170 | 0.337 | 0.482 | 0.628 |

> 结论：向量方法在 NDCG 上大幅超越关键词基线（0.82–0.87 vs 0.52）；完整模型 P@5/R@5 最佳，且 Top5 性价比与风土指数最高，体现「不只搜得准，还要值得去、有本地味道」的多目标收益。

---

## 🛡️ 幻觉风险评估

对照 [`reports/幻觉风险评估报告.md`](reports/幻觉风险评估报告.md)：

- **纯自由生成**：编造评分、销量、奖项、连锁规模、未公开价格 → 幻觉率 **100%**，风险等级 **高**。
- **字段约束生成（本系统）**：每句锚定数据表字段，缺失即省略 → 幻觉率 **0%**，风险等级 **低**。
- 附**七步校验方案**：事实三元组抽取 → 字段对齐 → 来源回溯 → 禁造清单 → 置信分层 → 人工复核 → 时效重核。

---

## 📦 主要交付物

| 交付物 | 位置 |
| --- | --- |
| 美食数据集 | [`data/`](data/) |
| 推荐匹配代码 | [`foodrec/recommender.py`](foodrec/recommender.py) · [`foodrec/embedding.py`](foodrec/embedding.py) |
| 地图可视化结果 | 交互应用（`web/`）+ [`outputs/shaoyang_food_map.html`](outputs/shaoyang_food_map.html) |
| 对照实验报告 | [`reports/对照实验报告.md`](reports/对照实验报告.md) |
| 幻觉风险评估报告 | [`reports/幻觉风险评估报告.md`](reports/幻觉风险评估报告.md) |
| 美食文化介绍 | [`reports/美食文化介绍.md`](reports/美食文化介绍.md) |
| 参考文献 | [`references/参考文献.md`](references/参考文献.md) |

---

## 🔐 数据与合规

- 仅采集**商户公开信息**，未采集任何顾客个人信息（已脱敏，`privacy_notes` 逐行声明）。
- 缺失数据（价格 / 坐标）一律留空、不猜测；坐标为 WGS-84 展示（GCJ-02 近似反算，坐标系不明者已标注）。
- 相关性评估为**规则派生代理评估**，正式上线需补充真人标注与线下复核。

---

## 📚 参考

详见 [`references/参考文献.md`](references/参考文献.md)（含政府/媒体数据来源、TF-IDF、特征哈希、BAAI-bge、NDCG、大模型幻觉综述等方法学文献）。

---

<div align="center">

**Made with ❤️ for 邵阳家乡味道 · 保留风土，拒绝网红流水推荐**

</div>
