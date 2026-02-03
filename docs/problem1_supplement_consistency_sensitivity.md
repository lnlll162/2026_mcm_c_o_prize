# 第一问补充记录：淘汰一致性验证与参数敏感性

本文件用于**集中记录**第一问中“模型结果需要补充的关键定义与可复现设置”，便于写作时直接引用。

## 1. 为什么采用淘汰一致性（Elimination Consistency）而非残差检验

观众投票份额 `p_{i,w}` 为不可观测潜变量，缺乏对应的“真实标签”以构造 `y-\hat y` 残差，因此无法使用标准残差分析。我们改用基于历史淘汰结果的**外部一致性检验**：检查模型识别的“高风险集合”是否能够覆盖真实淘汰者，从而间接验证反推份额 `\hat p_{i,w}` 的合理性。

## 2. `combined score`（综合得分）定义

对每一周 `w` 的存活选手集合 `A_w`，综合得分定义为

`C = α · j + (1 − α) · p`

- `j`：评委/规则相关项（按周归一化；在诊断脚本输出中通常满足 `sum(j)=1`）。
- `p`：模型反推的观众投票份额（按周归一化）。
- `α`：评委权重参数，`α` 越大表示综合得分越偏向评委因素。

代码口径示例：`scripts/alpha_posthoc_eval.py` 中按该公式重算 `C` 后，取 bottom-k 进行一致性评估。

## 3. 一致性指标（用于第一问结果汇报）

设某周真实淘汰集合为 `E_w`，淘汰人数 `N = |E_w|`。

- **Bottom-(N+1) Coverage（主指标）**：将当周按 `C` 从小到大排序，取 bottom-(N+1) 构成风险集；若 `E_w` 全部落入风险集，则该周记为命中。
- **Top-1 Hit（精确度检查）**：`N=1` 时，真实淘汰者是否为 bottom-1。
- **Top-2 Hit（鲁棒性检查）**：`N=1` 时，真实淘汰者是否落在 bottom-2。

说明：在存在节目机制干预（例如 Judges’ Save）时，Top-1 可能下降，但 Bottom-(N+1)/Top-2 仍能反映模型对“危险区”的稳定识别能力。

## 4. 评估时的缺失数据处理（必须说明）

一致性评估时**跳过评委项缺失**的周，以避免用填零扭曲结论。脚本策略：

- 若 `j_is_missing==1`，则跳过该周；
- 或该周 `j` 全为 NaN 时跳过。

参考：`scripts/alpha_posthoc_eval.py` / `scripts/eval_new_rules.py` 内的过滤逻辑。

## 5. `α` 敏感性扫描的可复现设置（图4/图5对应）

敏感性扫描脚本：`scripts/alpha_posthoc_eval.py`。

- **扫描范围**：`α ∈ [0, 1]`
- **步长（默认）**：`alpha_step = 0.05`
- **评估边界**：通过 `k_extra` 控制
  - `k_extra=0`：Strict（Bottom-N）
  - `k_extra=1`：Standard（Bottom-(N+1)）——脚本注释："main paper uses k=1"
  - `k_extra=2`：Lenient（Bottom-(N+2)）

### 重要口径：post-hoc 扫描不重新估计 `p`

该脚本先用一个基础推断配置缓存一次 `p`（本次扫描使用 `base_alpha=0.2`，缓存文件：`runs/p_cache_base_alpha0.20.parquet`），随后仅改变 `α` 重算 `C` 与 bottom-k 排名，从而评估“一致性结论对 α 的敏感性”。

### 重要区分：推断用 `α_infer` vs 评估用 `α_eval`

在本项目中，`α` 同时出现在两个环节，含义不同，写作时需要明确区分：

- **`α_infer`（推断用）**：用于模型求解并推断 `p`（即 `infer_fan_shares_percent` 的 `ModelConfig(alpha=...)`）。例如 `scripts/eval_all_seasons.py`、`scripts/analyze_cases.py` 的命令行参数 `--alpha`。
- **`α_eval`（评估用）**：用于在已得到的 `p`、`j` 上重算 `C = α·j + (1−α)·p` 并排序，从而计算 bottom-(N+k) 一致性。`scripts/alpha_posthoc_eval.py` 属于该类；它会先用 `base_alpha` 推断并缓存一次 `p`，随后扫描 `α_eval`。

### 已生成输出：post-hoc 扫描（`α_eval`）

本次 post-hoc 扫描已生成：

- `outputs/alpha_posthoc_metrics.csv`
- `outputs/best_alpha_posthoc.json`

扫描配置（来自 `best_alpha_posthoc.json`）：

- `alpha_start=0.0, alpha_stop=1.0, alpha_step=0.05`
- `k_extra=1`（Bottom-(N+1)）
- `objective=bottomN_all`
- `base_alpha=0.2`，缓存：`runs/p_cache_base_alpha0.20.parquet`

对应有效周数（来自 `alpha_posthoc_metrics.csv`，已按脚本规则跳过评委项缺失周）：

- ALL：`ALL_weeks = 265`
- S01–27：`S01_27_weeks = 208`
- S28+：`S28_PLUS_weeks = 57`

在上述设置下，post-hoc 扫描得到的最优 **`α_eval`** 为（来自 `best_alpha_posthoc.json`）：

- `best_alpha (α_eval) = 0.0`
- `ALL_bottomN_all = 0.9718137254901962`
- `ALL_bottomN_rate = 0.9859068627450981`
- `S01_27_bottomN_all = 0.9835390946502058`
- `S28_PLUS_bottomN_all = 0.9265873015873015`

### 已生成输出：全季评估（使用 `α_infer` 推断 `p`）

另：`outputs/all_seasons_metrics.csv` 记录了在 `scripts/eval_all_seasons.py` 的设置下（`k_extra=1`），对每季及分段（ALL / S01–27 / S28+）的 Top-1/Top-2 与 Bottom-(N+1) 指标汇总。该文件对应的有效周数同为：ALL=265、S01–27=208、S28+=57；并给出分段 Bottom-(N+1) `bottomN_all` 与 `bottomN_rate` 指标值。写作时若需要报告“主结果指标”，应以该文件（或生成这些图表时对应的主评估输出）为准。

## 6. `λ`/`β` 正则项权重敏感性（3×3 网格）

本节用于说明时间平滑系数 `λ` 与中心化系数 `β` 的参数敏感性。两者在目标函数中以正则项形式出现：

`min J = L_elim + λ R_smooth + β R_center`

其中 `R_smooth` 为相邻周 `p` 的 Huber 平滑惩罚，`R_center` 为 `p` 向当周均匀分布收缩的中心化惩罚（实现见 `src/model.py`）。

### 扫描设置与输出文件

我们使用 `scripts/eval_all_seasons.py` 在固定 `α_infer=0.10, delta=0.05, max_iter=200, k_extra=1` 的条件下，对 `λ`/`β` 做 3×3 网格扫描。本次网格敏感性基于 **Percent rule 推断**（实现为 `infer_fan_shares_percent`），并与主结果采用一致的推断参数口径（`α_infer=0.10, δ=0.05, max_iter=200`）。

- `λ ∈ {0.1, 1.0, 2.0}`
- `β ∈ {0.001, 0.01, 0.05}`

对应输出文件为：

- `outputs/lb_grid_lam0.1_beta0.001.csv`
- `outputs/lb_grid_lam0.1_beta0.01.csv`
- `outputs/lb_grid_lam0.1_beta0.05.csv`
- `outputs/lb_grid_lam1.0_beta0.001.csv`
- `outputs/lb_grid_lam1.0_beta0.01.csv`
- `outputs/lb_grid_lam1.0_beta0.05.csv`
- `outputs/lb_grid_lam2.0_beta0.001.csv`
- `outputs/lb_grid_lam2.0_beta0.01.csv`
- `outputs/lb_grid_lam2.0_beta0.05.csv`

### 结果汇总（读取各文件末尾 ALL/S01–27/S28+ 三行）

下表给出 Bottom-(N+1) 的两项一致性指标（`bottomN_all` / `bottomN_rate`）。三段样本量均为：ALL=265，S01–27=208，S28+=57。

**ALL（全样本）**

| λ \ β | 0.001 | 0.01 | 0.05 |
|---|---:|---:|---:|
| 0.1 | 0.9958 / 0.9979 | 1.0000 / 1.0000 | 1.0000 / 1.0000 |
| 1.0 | 0.9643 / 0.9822 | 0.9767 / 0.9884 | 0.9796 / 0.9898 |
| 2.0 | 0.9483 / 0.9723 | 0.9574 / 0.9787 | 0.9547 / 0.9773 |

**S01–27（Pre-shift）**

| λ \ β | 0.001 | 0.01 | 0.05 |
|---|---:|---:|---:|
| 0.1 | 0.9947 / 0.9974 | 1.0000 / 1.0000 | 1.0000 / 1.0000 |
| 1.0 | 0.9700 / 0.9850 | 0.9794 / 0.9897 | 0.9871 / 0.9936 |
| 2.0 | 0.9560 / 0.9780 | 0.9613 / 0.9806 | 0.9619 / 0.9810 |

**S28+（Post-shift）**

| λ \ β | 0.001 | 0.01 | 0.05 |
|---|---:|---:|---:|
| 0.1 | 1.0000 / 1.0000 | 1.0000 / 1.0000 | 1.0000 / 1.0000 |
| 1.0 | 0.9425 / 0.9712 | 0.9663 / 0.9831 | 0.9504 / 0.9752 |
| 2.0 | 0.9187 / 0.9504 | 0.9425 / 0.9712 | 0.9266 / 0.9633 |

### 简要结论

- 在本次网格范围内，`β` 的影响相对温和；相较之下，`λ` 对指标更敏感：`λ` 增大（平滑更强）时，Bottom-(N+1) 一致性会有所回落。
- 该结果表明：`λ` 控制“跨周平滑约束”强度，过强平滑会压制对淘汰信号的响应；而 `β` 主要起到轻度中心化正则作用，并不改变总体趋势。
- 关于 `λ=0.1` 组合出现满分：当 `λ` 较小时平滑约束更弱，模型更贴近历史淘汰信号；同时本次评估采用 `k_extra=1`（Bottom-(N+1)）对少量非确定性因素留有容忍，因此在部分参数组合上达到 `bottomN_all=1.0` 并不矛盾。

## 7. `α` 稳定平台（stability plateau）表述建议

当 `α` 位于低权重区间（例如图中标注的 `[0, 0.25]`）时，Bottom-(N+1) 覆盖率维持高位且随 `α` 变化很小，形成稳定平台，表明模型结论对 `α` 的选择不敏感；当 `α` 过大时一致性指标出现明显下降，说明过度强调评委因素会破坏对历史淘汰机制的解释能力。

## 7. 案例图引用

单周示例图已生成，可用于展示“按 `C` 排序并构造 bottom-(N+1) 风险集”的判定过程：

- `outputs/case_season_15_week_4.png`

另：根据终端记录（`7.txt`），已批量生成 Season 2 的多个周案例图，便于挑选典型周做展示：

- `outputs/case_season_2_week_1.png`
- `outputs/case_season_2_week_2.png`
- `outputs/case_season_2_week_3.png`
- `outputs/case_season_2_week_4.png`
- `outputs/case_season_2_week_5.png`

此外，根据最新终端记录（`6.txt`），Season 27 也生成了若干周案例图，可用于对“Post-shift”阶段进行对照展示：

- `outputs/case_season_27_week_1.png`
- `outputs/case_season_27_week_4.png`
- `outputs/case_season_27_week_8.png`
- `outputs/case_season_27_week_9.png`
