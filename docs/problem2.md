# 第二题：还需要补充什么（仅列缺口，均有现有支撑）

本文件只列出：为了把“第二题”写成论文中更完整、且严格对应题面第二题要求的表述，**仍需要补充/修改**的内容。以下每一点都能用仓库现有文件核对，不需要新增实验。

题面第二题（截图）核心要求：
- 用你在第一题得到的粉丝投票估计，与其余数据结合，**比较两种合并规则**（按排名 `Combined by Rank` vs 按百分比 `Combined by Percent`）在各季的结果。
- 若结果存在差异，回答是否存在一种方法**更偏向粉丝投票**。
- 检查题面点名的“争议名人”例子，并讨论加入“评委从倒数两对中选择淘汰”的额外规则如何影响结果。

---

## 需要补充/修改的内容清单

1. **把两种合并规则写成“可执行定义”（必须贴题面附录示例）**
   - 建议写法要点：
     - `Combined by Rank`：评委排名与粉丝排名求和，合并排名最差者淘汰（并说明 1 为最好）。
     - `Combined by Percent`：评委百分比与粉丝百分比（可含权重 `α`）合并，合并得分最低者淘汰。
   - 支撑证据：`docs/methodology.md` 第 3 节与第 10.2 节（Rank/Percent 口径回顾与公式）。

2. **“各季对比结果”需要在正文明确引用你们的对比输出（避免只写结论）**
   - 建议写法要点：
     - 说明你们对每个赛季分别在 `rank` 与 `percent` 两种规则下计算一致性指标（例如 `top1/top2/bottomN_all/bottomN_rate`），并进行汇总对比。
   - 支撑证据：
     - `outputs/rules_comparison_season_25.csv`
     - `outputs/rules_comparison_season_26.csv`
     - （以及可扩展到其他赛季的同类对比输出，如已生成）

3. **“是否更偏向粉丝投票”必须给出题面导向的量化判据，并指向现有指标**
   - 建议写法要点：
     - 用“评委 vs 粉丝偏好分歧”指标来量化偏向性（而不是只做主观描述），并说明这些指标如何体现“更偏向粉丝”。
   - 支撑证据（现成的偏向性输出）：
     - `outputs/rule_bias_metrics_by_season.csv`
     - `outputs/rule_bias_metrics_summary.csv`（按赛段汇总）
     - `outputs/rule_bias_top5_seasons.csv`（高争议赛季 Top5）
   - 备注：这些指标在 `docs/methodology.md` 第 8.1 节已给出严格定义（`mean_abs_rank_gap`、`worst_mismatch_rate`、`judge_preferred_elim_rate`）。

4. **题面指定的“争议名人”案例需要补齐（当前案例输出不完全对齐题面）**
   - 题面点名例子包括（截图）：
     - Season 2：Jerry Rice
     - Season 4：Billy Ray Cyrus
     - Season 11：Bristol Palin
     - Season 27：Bobby Bones
   - 建议写法要点：
     - 在正文必须至少对这四个例子分别给出：在 `rank` 与 `percent` 规则下的反事实排名/淘汰差异（以及是否解释“争议”）。
   - 现有可用支撑：
     - `outputs/case_candidates.csv`（争议周候选清单）
   - 当前缺口（需要补写/补做）：
     - 现有可视化案例文件为 `outputs/case_season_21_week_7.png`、`outputs/case_season_26_week_2.png`、`outputs/case_season_30_week_3.png`，并非题面点名四例，因此论文第二题需要补齐对题面四例的输出引用。

5. **加入“评委从倒数两对中选择淘汰”（Judges’ Save）影响：需要在第二题中明确引用敏感性输出与关键指标**
   - 建议写法要点：
     - 说明你们将 `S0 ∈ {27,28,29}` 作为 judges’ save 可能起始季的敏感性设置，并报告 save 触发次数、改判率、争议周比例变化等。
   - 支撑证据：
     - `outputs/rule_comparison_s0_27.csv`
     - `outputs/rule_comparison_s0_28.csv`
     - `outputs/rule_comparison_s0_29.csv`
     - `outputs/switchpoint_sensitivity.csv`

---

## 可直接引用的关键输出字段（避免论文措辞与结果脱节）

- 规则对比（示例文件：`outputs/rules_comparison_season_25.csv`）
  - `bottomN_all`, `bottomN_rate`, `top1`, `top2`
  - `weeks_evaluable_bottomN`, `weeks_evaluable_topk`

- 偏向性（示例文件：`outputs/rule_bias_metrics_summary.csv`）
  - `mean_abs_rank_gap`, `worst_mismatch_rate`, `judge_preferred_elim_rate`

- Judges’ Save 对比（示例文件：`outputs/rule_comparison_s0_28.csv`）
  - `elim_changed_rate`, `save_triggered_count`, `save_effective_rate`
  - `controversy_rate_old`, `controversy_rate_new`, `controversy_reduced_rate`
