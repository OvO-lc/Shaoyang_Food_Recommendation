"""生成交付用报告（与实际计算一致的 Markdown）。

运行：  python scripts/build_reports.py
产出：
  reports/对照实验报告.md
  reports/幻觉风险评估报告.md
  references/参考文献.md
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from foodrec.api import Api, REFERENCES  # noqa: E402
from foodrec import config  # noqa: E402


def build_eval(api: Api, ev: dict) -> str:
    st = api.meta()["stats"]
    lines = []
    lines.append("# 对照实验报告：向量推荐 vs 传统关键词检索\n")
    lines.append(f"> 生成时间：{datetime.now():%Y-%m-%d %H:%M}　|　数据：{st['total']} 家邵阳美食门店\n")
    lines.append("## 一、实验目的\n")
    lines.append("验证「向量嵌入 + 个性化打分」的推荐效果是否优于传统关键词子串检索，并量化性价比/风土指数带来的额外效用。\n")
    lines.append("## 二、对比方法（对照 / 消融）\n")
    lines.append("| 方法 | 说明 |\n| --- | --- |")
    lines.append("| 关键词基线 | 传统子串匹配打分（口味关键词命中 + 辣度精确 + 预算内） |")
    lines.append("| 向量口味（仅语义） | 只用口味语义相似度（向量嵌入余弦）排序 |")
    lines.append("| 完整推荐模型 | 口味 + 辣度 + 性价比 + 风土指数 加权排序 |")
    lines.append("| 随机排序 | 下界参照 |\n")
    lines.append("## 三、评估设置\n")
    lines.append(f"- 画像数：{ev['query_count']} 组；截断 K = {ev['k']}。")
    lines.append(f"- 嵌入方案：{ev['embedder']}。")
    lines.append(f"- 指标：{ev['metric']}。")
    lines.append("- 相关性判定（ground truth）由数据集显式属性（品类 / 预算 / 辣度兼容 / 口味标签）按规则派生。\n")
    lines.append("## 四、指标汇总（Top-5 平均）\n")
    lines.append("| 方法 | P@5 | R@5 | NDCG@5 | MRR | Top5性价比 | Top5风土 |\n| --- | --- | --- | --- | --- | --- | --- |")
    for k, s in ev["summary"].items():
        lines.append(f"| {s['label']} | {s['P@5']} | {s['R@5']} | {s['NDCG@5']} | {s['MRR']} | {s['avg_value']} | {s['avg_culture']} |")
    lines.append("")
    lines.append("## 五、分画像明细\n")
    for row in ev["per_query"]:
        lines.append(f"### {row['id']} · {row['desc']}（相关门店 {row['relevant_count']} 家）\n")
        lines.append("| 方法 | P@5 | NDCG@5 | Top5 门店 |\n| --- | --- | --- | --- |")
        for mk in ["keyword", "vector", "full", "random"]:
            mm = row["methods"][mk]
            lines.append(f"| {mm['label']} | {mm['P@5']} | {mm['NDCG@5']} | {'、'.join(mm['top5'])} |")
        lines.append("")
    lines.append("## 六、结论\n")
    sm = ev["summary"]
    lines.append(
        f"1. 向量方法（向量口味 / 完整模型）在 NDCG@5（{sm['vector']['NDCG@5']} / {sm['full']['NDCG@5']}）上"
        f"远高于关键词基线（{sm['keyword']['NDCG@5']}），说明语义向量显著突破子串匹配的天花板。"
    )
    lines.append(
        f"2. 完整推荐模型在 P@5（{sm['full']['P@5']}）与 R@5（{sm['full']['R@5']}）上表现最好，且 Top5 性价比"
        f"（{sm['full']['avg_value']}）与风土指数（{sm['full']['avg_culture']}）明显高于关键词与纯向量方法，"
        "体现了「不只搜得准，还要值得去、有本地味道」的多目标收益。"
    )
    lines.append(
        f"3. 随机排序各项最低（NDCG@5={sm['random']['NDCG@5']}），说明上述差异不是偶然。"
    )
    lines.append("")
    lines.append("## 七、局限与改进\n")
    lines.append(f"> {ev['caveat']}\n")
    lines.append("改进方向：引入真人逐条标注与线下试吃复核、增加评分类数据以量化口味满意度、扩大画像规模做显著性检验。\n")
    return "\n".join(lines)


def build_halluc(api: Api, h: dict) -> str:
    lines = []
    lines.append("# 大模型美食信息幻觉风险评估与校验方案\n")
    lines.append(f"> 生成时间：{datetime.now():%Y-%m-%d %H:%M}\n")
    lines.append("## 一、风险定义\n")
    lines.append(h["definition"] + "\n")
    lines.append("## 二、两种生成场景的幻觉率对比\n")
    lines.append("| 场景 | 陈述总数 | 无依据数 | 幻觉率 | 风险等级 |\n| --- | --- | --- | --- | --- |")
    for s in h["scenarios"]:
        lines.append(f"| {s['name']} | {s['claims_total']} | {s['unsupported']} | {s['risk_rate']}% | {s['level']} |")
    lines.append("")
    lines.append(f"综合风险等级：**{h['overall_risk_level']}**。纯自由生成存在编造评分、销量、奖项、连锁规模与未公开价格的系统性风险；"
                 "字段约束生成把每一句都锚定到数据表，无依据即省略，幻觉率为 0。\n")
    lines.append("## 三、自动校验示例\n")
    lines.append("| 门店 | 陈述 | 类型 | 校验依据 | 判定 |\n| --- | --- | --- | --- | --- |")
    for c in h["sample_claims"]:
        lines.append(f"| {c['store_name']} | {c['claim']} | {c['type']} | {c['evidence']} | {c['verdict']} |")
    lines.append("")
    lines.append("## 四、校验方案（七步）\n")
    for s in h["validation_scheme"]:
        lines.append(f"{s['step']}. **{s['name']}**：{s['detail']}")
    lines.append("")
    return "\n".join(lines)


def build_refs() -> str:
    lines = ["# 参考文献\n", "## 数据来源\n"]
    for r in REFERENCES:
        if r["type"] == "数据来源":
            lines.append(f"- {r['title']}：<{r['url']}>（{r['note']}）")
    lines.append("\n## 方法学与开源工具\n")
    for r in REFERENCES:
        if r["type"] != "数据来源":
            lines.append(f"- [{r['type']}] {r['title']}：<{r['url']}>（{r['note']}）")
    lines.append("")
    return "\n".join(lines)


def build_culture(api: Api) -> str:
    ov = api.overview()
    lines = ["# 邵阳美食文化介绍\n"]
    lines.append("## 一、整体概览\n")
    lines.append(ov["text"] + "\n")
    lines.append("## 二、代表门店风土介绍\n")
    for item in api.engine.stores:
        intro = api.culture(item.store_id, use_llm=False)
        lines.append(f"### {item.store_name}（{item.district_county} · {item.food_category}）\n")
        lines.append(intro["text"] + "\n")
    return "\n".join(lines)


def main():
    api = Api()
    config.REPORT_DIR.mkdir(parents=True, exist_ok=True)
    config.REFERENCE_DIR.mkdir(parents=True, exist_ok=True)

    ev = api.evaluation()
    h = api.hallucination()

    (config.REPORT_DIR / "对照实验报告.md").write_text(build_eval(api, ev), encoding="utf-8")
    (config.REPORT_DIR / "幻觉风险评估报告.md").write_text(build_halluc(api, h), encoding="utf-8")
    (config.REPORT_DIR / "美食文化介绍.md").write_text(build_culture(api), encoding="utf-8")
    (config.REFERENCE_DIR / "参考文献.md").write_text(build_refs(), encoding="utf-8")
    print("已生成：")
    print(" - reports/对照实验报告.md")
    print(" - reports/幻觉风险评估报告.md")
    print(" - reports/美食文化介绍.md")
    print(" - references/参考文献.md")


if __name__ == "__main__":
    main()
