Memorandum for DWTS Producers

To: Producers, Dancing With the Stars (DWTS)
From: [Your Team Name], Voting-System Analysis Group
Subject: Combining judges’ scores with fan votes—impact and recommendations
Date: [Insert Date]

DWTS must balance two objectives that can conflict week-to-week: rewarding dance quality (judges’ scores) and preserving audience agency (fan votes). Our analysis indicates that the choice of combination method (percent vs rank) and any additional “save” mechanism can materially change eliminations—especially when popularity diverges from judges’ evaluation.

Why this matters operationally: aggregation rules affect not only “who wins,” but also perceived legitimacy. When the mechanism is unclear, viewers may attribute outcomes to production bias; when the mechanism is overly rigid, early-week voting noise can remove high-quality performers before audiences have enough information to vote responsibly.

We recommend the following actions:
Percent-based aggregation: Percent-based combination preserves outcome information much better than rank-based conversion.
  From `outputs/rules_comparison_all_seasons.csv` (34 seasons):
    Percent method: `top1 = 1.0`, `bottomN_rate ≈ 0.98836`
    Rank method: `top1 ≈ 0.77014`, `bottomN_rate ≈ 0.73601`
  Producer takeaway: Avoid rank conversion unless you intentionally want to compress differences and increase volatility.

Dynamic judges weight `α(w)`: Pre-announce a week-by-week schedule to reduce early-week vote noise while retaining fan agency.
  Use the linear schedule implemented in `scripts/compare_new_vs_old_rules.py::alpha_schedule`:
    `α(w) = α_start + (α_end - α_start) * (w-1)/(W-1)`
    Default parameters: `α_start = 0.40`, `α_end = 0.10`
  On-air messaging suggestion: “Judges have a slightly larger share early to stabilize outcomes; fan voting remains decisive throughout.”

Bottom-two Judges’ Save (optional): Fans determine the bottom two by combined score; judges break the tie within the bottom two.
  Rule implemented in `scripts/compare_new_vs_old_rules.py::get_elim_new_rule`.
  From `outputs/rule_comparison_s0_29.csv` (230 weeks):
    `controversy_rate_old = 0.6522`, `controversy_rate_new = 0.6304`
    `save_triggered_count = 39` (~17% of weeks; roughly one save-trigger week every ~6 weeks)
    `save_effective_rate = 0.1795` (~18% of triggered weeks; i.e., it changes the elimination about 1 out of 5 times it triggers)
  Producer interpretation: this is a *light-touch* intervention—frequent enough to address extreme mismatches, but rare enough to preserve fan ownership of outcomes.
  Guardrails (recommended): pre-declare eligibility (e.g., only after Week 2), avoid use in finals, and consider a seasonal cap.

Key definitions (for transparency):
`j`: normalized judges-score share within a week (in `[0,1]`, summing to 1 across couples that week; ensure it matches the normalization definition in your main report).
`p`: normalized fan-vote share estimate within a week (in `[0,1]`, summing to 1 across couples that week).
`top1`: champion consistency rate under the rule.
`bottomN_rate`: week-by-week elimination consistency rate.
`controversy_rate_*`: share of weeks where the eliminated couple had a higher judges’ score than at least one surviving couple.
`save_triggered_count`: number of weeks the save rule would trigger.
`save_effective_rate`: among triggered weeks, fraction where the save changes who is eliminated.

Worked example (one week):
Step 1 — Choose `α(w)`: Suppose it is Week `w` of `W` weeks and the published schedule gives `α(w) = 0.30`.
Step 2 — Normalize inputs: Let each couple have a normalized judges share `j` and estimated fan-vote share `p` (both in `[0,1]`, summing to 1 across couples that week; ensure this normalization matches the definition used in your main report).
Step 3 — Compute combined score: For each couple, compute `C_new = α(w)·j + (1-α(w))·p`.
  Example with two couples:
    Couple A: `j=0.12`, `p=0.08` → `C_new = 0.30·0.12 + 0.70·0.08 = 0.092`
    Couple B: `j=0.08`, `p=0.12` → `C_new = 0.30·0.08 + 0.70·0.12 = 0.108`
Step 4 — Determine bottom two: Rank couples by `C_new`; the lowest two are the bottom two.
Step 5 — Apply save (if enabled): If using bottom-two Judges’ Save, judges eliminate the lower-judged couple among the bottom two.

Implementation checklist:
Publish pre-season: Announce the aggregation method, `α_start/α_end`, and the save rule (if used) with one worked example.
Viewer-facing transparency: Provide a one-page FAQ with the formula and weekly displayed `α(w)`.
Pilot and cap if needed: If intervention frequency exceeds a target, apply a pre-declared cap.
Offseason audit: Re-run `scripts/compare_new_vs_old_rules.py` and track `controversy_rate_*` and save frequency.


备忘录（中文）

收件人：DWTS（《与星共舞》）节目制作方
发件人：[你们队名] 投票机制分析小组
主题：评委分与观众票合并方式的影响与建议
日期：[填写日期]

DWTS 需要在两类目标之间取得平衡：用评委分体现舞蹈质量（技术性），同时保留观众投票体现观众主权（人气与参与感）。我们的分析表明：合并方式（百分比 vs 名次）以及是否加入“评委救人”会显著影响淘汰结果，尤其在人气与技术评价强烈背离时。

从制作执行角度，这一点非常关键：合并规则不仅影响“谁能走到最后”，也影响观众对结果的接受度与节目公信力。规则不透明时，观众容易把结果归因于“制作干预”；规则过于刚性时，前期投票噪声可能让高质量选手在观众充分了解之前就被淘汰。

建议制作方采取以下行动：
坚持百分比合并：百分比法比名次法更能保留信息，减少“排名压缩”带来的失真。
  来自 `outputs/rules_comparison_all_seasons.csv`（34 季汇总）：
    百分比法：`top1 = 1.0`，`bottomN_rate ≈ 0.98836`
    名次法：`top1 ≈ 0.77014`，`bottomN_rate ≈ 0.73601`
  制作方要点：除非你明确希望“压缩差距、增加波动性”，否则不建议把分数/票数先转成名次再合并。

采用动态评委权重 `α(w)`：提前公布随周次变化的权重，降低前期投票噪声，同时保留观众决定权。
  采用你们代码中已实现的线性权重（`scripts/compare_new_vs_old_rules.py::alpha_schedule`）：
    `α(w) = α_start + (α_end - α_start) * (w-1)/(W-1)`
    默认参数：`α_start = 0.40`，`α_end = 0.10`
  对外口径建议：“前期评委占比略高以稳定比赛；观众投票在全程保持关键作用。”

可选：bottom-two 评委救人：观众先决定 bottom 2，再由评委在 bottom 2 内做最终取舍。
  规则实现见 `scripts/compare_new_vs_old_rules.py::get_elim_new_rule`。
  来自 `outputs/rule_comparison_s0_29.csv`（230 个有效周）：
    `controversy_rate_old = 0.6522`，`controversy_rate_new = 0.6304`
    `save_triggered_count = 39`（约 17% 的周次触发；大致相当于每 6 周左右会出现 1 次“触发救人规则”的周次）
    `save_effective_rate = 0.1795`（触发周内约 18% 会真正改变淘汰，即大约每触发 5 次能改变 1 次）
  制作方解读：属于“轻干预”机制——足够覆盖极端背离案例，但频率不至于削弱观众主权。
  风控条款（建议）：提前声明适用范围（例如第 2 周后才可用）、决赛不启用，并考虑设置“每季上限”。

关键指标口径（便于透明解释）：
`j`：当周评委分的归一化占比（取值 `[0,1]`，当周所有选手求和为 1；请确保与正文中的归一化口径一致）。
`p`：当周观众票占比（估计值，取值 `[0,1]`，当周所有选手求和为 1）。
`top1`：冠军一致率。
`bottomN_rate`：逐周淘汰一致率。
`controversy_rate_*`：“争议淘汰”发生比例（被淘汰者评委分高于至少一名幸存者）。
`save_triggered_count`：救人规则触发的周数。
`save_effective_rate`：在触发周中，救人实际改变淘汰结果的比例。

算例（单周演示）：
第 1 步——确定 `α(w)`：假设本周是第 `w` 周（共 `W` 周），按赛季前公布的权重表得到 `α(w)=0.30`。
第 2 步——归一化输入：对本周所有选手计算归一化后的评委占比 `j` 与观众票占比（估计值）`p`（均在 `[0,1]`，且当周所有选手求和为 1）。
第 3 步——计算合成得分：对每一对选手计算 `C_new = α(w)·j + (1-α(w))·p`。
  两对选手示例：
    A：`j=0.12`，`p=0.08` → `C_new = 0.30·0.12 + 0.70·0.08 = 0.092`
    B：`j=0.08`，`p=0.12` → `C_new = 0.30·0.08 + 0.70·0.12 = 0.108`
第 4 步——确定 bottom 2：按 `C_new` 从低到高排序，最低的两对为 bottom 2。
第 5 步——如启用救人则执行：若启用 bottom-two 评委救人，则在 bottom 2 内淘汰评委分更低者。

执行清单：
赛季前公示：公开合并方式、`α_start/α_end`、公式与（如启用）救人规则，并给出 1 个算例。
面向观众的透明化：提供 1 页 FAQ（公式+示例），并在每周结果页/官网展示当周 `α(w)`。
试点并设置上限（如需要）：若干预频率超过预期，采用“提前声明”的每季上限/阶段性关闭。
赛季后审计：复跑 `scripts/compare_new_vs_old_rules.py`，跟踪 `controversy_rate_*` 与救人频率，评估稳定性与观众接受度。