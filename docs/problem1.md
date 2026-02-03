# 第一题：还需要补充什么（仅列缺口，均有现有支撑）

本文件只列出：为了把“第一题”写成论文中更完整、且与截图里 Task 1（Given/Objective/Challenge）一致的表述，**仍需要补充**的内容。以下每一点都能用仓库现有文件核对，不需要新增实验。

---

## 需要补充的内容清单

1. **Given（输入）写得更具体**：明确按赛季使用哪些观测量作为输入，并写清楚异常周如何处理。
   - 建议写法要点：
     - 输入包括：每周评委分（聚合得到当周评委总分/份额）与每周淘汰者/淘汰集合。
     - 对评委分缺失周、当周评委分和为 0 的周：不纳入一致性评估，或按规则跳过。
   - 支撑证据：`outputs/qa_summary.csv`

2. **Objective（目标）补一句“可检验”的落地描述**：说明我们最终用哪些一致性指标来判定是否与淘汰结果一致（并指向具体输出列名）。
   - 建议写法要点：
     - Top-1 / Top-2 一致性（逐周 `top1_correct` / `top2_correct`）
     - 多人淘汰周的稳健口径 `bottomN_hit_all` / `bottomN_hit_rate`
   - 支撑证据：
     - `outputs/season_1_metrics.csv`
     - `outputs/all_seasons_metrics.csv`

3. **Challenge（欠定与多解）补一句解释 + 代表解选择**：解释为什么仅凭淘汰结果会欠定，以及我们用什么正则/先验从多解中选稳定代表解。
   - 建议写法要点：
     - 仅观测淘汰结果提供的是弱排序约束，因此存在多组 \(p\) 同时可行。
     - 通过 `L_elim + R_smooth + R_center` 选择稳定、可复现的 \(\hat p\)。
   - 支撑证据：`docs/methodology.md`（含 `L_elim`、`R_smooth`、`R_center` 定义）

4. **Uncertainty（不确定性）补一句“怎么报告随人/随周变化”**：写明不确定性度量的字段，以及如何在正文中汇总展示。
   - 建议写法要点：
     - 使用 95% CI，指标为 `ci_width`。
     - 在正文按“选手维度/周次维度/早中后期”对 `ci_width` 做汇总统计（均值/分位数）。
   - 支撑证据：`outputs/bootstrap_season_1.csv` … `outputs/bootstrap_season_34.csv`

---

## 可直接引用的输出字段（避免论文措辞与结果脱节）

- 一致性：`top1_correct`, `top2_correct`, `bottomN_hit_all`, `bottomN_hit_rate`
- 不确定性：`p_lower_95ci`, `p_upper_95ci`, `ci_width`
