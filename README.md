# 2026 MCM Problem C（DWTS）粉丝投票反推与规则分析

本仓库用于复现 `2026_MCM_Problem_C_Data.csv` 上的完整分析流程：

- 仅基于每周评委打分与淘汰结果，反推出每位选手每周的粉丝投票**份额** `p_{i,w}`（相对支持度）
- 量化不确定性（bootstrap）
- 对比节目两类合并规则（Percent vs Rank）及其偏向性
- 复盘争议案例、做名人特征影响分析（含稳健性处理）
- 设计并仿真更公平/更好看的新赛制

> 重要：真实粉丝投票数未知且多解。本项目输出的是在给定规则与正则化选择下的**稳定代表解**，并提供置信区间刻画不确定性。

---

## 数据
- **原始数据**：`2026_MCM_Problem_C_Data.csv`
- **只读原则**：原始 CSV 仅作为输入，不在原地修改
- **关键字段**：
  - `results`：淘汰周次/冠军等（用于恢复每周存活集合）
  - `weekX_judgeY_score`：每周评委给分（可能有 `N/A`）
  - 静态特征：`celebrity_industry`、`celebrity_age_during_season`、地区等

---

## 方法概览（极简版）
对每个赛季单独建模。

- **评委份额**：将当周评委总分标准化为 `j_{i,w}`
- **粉丝份额**：`p_{i,w}` 为未知、每周在存活集合上满足 simplex 约束（非负且和为 1）
- **合并得分（Percent）**：`C_{i,w}(α)=α j_{i,w}+(1-α)p_{i,w}`
- **主损失**：只使用可观测淘汰者 `e(w)` 的 logistic 排序损失 `L_elim`
- **正则项**：
  - `R_smooth`：Huber 鲁棒时间平滑（允许少数“高光周”跳变）
  - `R_center`：L2 中心化（在多解中选择稳定代表解，不等于否认极端粉丝支持）。当前实现为：每周对 `(p_{i,w}-1/N_w)^2` 求和。

题面提到第 28 季附近可能出现 bottom-two + 评委二选一机制，但数据未提供逐周 Save 标记与 bottom-two 名单，因此我们不在反推损失中硬编码该机制；改用 **Top-2 一致性**与**切换季数敏感性分析**进行兼容评估。

详细解释见：
- `solution_plan.md`
- `docs/data_preprocessing.md`（数据预处理细节，建议论文单独展示）
- `docs/methodology.md`

---

## 输出文件与脚本导读

### 主要脚本与输出对应关系
- **规则对比（单赛季，Percent vs Rank）**：
  ```bash
  python scripts/compare_rules.py --season <SEASON> --out-dir outputs
  ```
  输出：`outputs/rules_comparison_season_<SEASON>.csv`

- **全赛季评估与 7.1 分段报告（S01–27 vs S28+）**：
  ```bash
  python scripts/eval_all_seasons.py --out outputs/all_seasons_metrics.csv
  ```
  输出：`outputs/all_seasons_metrics.csv`（包含每季指标 + 汇总行 `ALL` / `S01_27` / `S28_PLUS`）

- **7.2 切换季数敏感性分析（S0 ∈ {27,28,29}）**：
  ```bash
  python scripts/switchpoint_sensitivity.py --out outputs/switchpoint_sensitivity.csv
  ```
  输出：`outputs/switchpoint_sensitivity.csv`

- **Bootstrap 不确定性（7.3，按赛季）**：
  ```bash
  python scripts/run_bootstrap.py --season <SEASON> --B 50 --max-iter 150
  ```
  输出：`outputs/bootstrap_season_<SEASON>.csv`。当前仓库已生成全赛季 bootstrap 输出（`bootstrap_season_1.csv` 至 `bootstrap_season_34.csv`），可直接用于 7.3 的统计汇总与作图。

### 关键指标口径（写论文时请保持一致）
- **`bottomN_all` / `bottomN_rate`**：支持多淘汰周。每周令 `N=|E_w|`，预测 `Bottom-N`（按合并分从小到大）。
- **`all_seasons_metrics.csv` 的汇总行**：文件末尾包含 `ALL`、`S01_27`、`S28_PLUS` 三行，可直接用于 7.1 分段报告。
- **`switchpoint_sensitivity.csv` 的汇总行**：对每个 `switchpoint`（默认 27/28/29），各自包含 `ALL`、前段（如 `S01_27`）与后段（如 `S28_PLUS`）汇总行，可直接用于 7.2 敏感性分析。
- **`top1` / `top2`**：仅统计单淘汰周；且当周评委分缺失时会被跳过，因此某些赛季可能出现 `weeks_evaluable_topk=0`（此时 `top1/top2` 为 `NaN`）。
- **Rank 规则评估方向**：Rank 的合并名次为 `R`（越大越差）。为统一“分数越小越差”的评估接口，评估时使用等价变换 `C'=-R`。
- **Bootstrap 输出**：`ci_width` 为 95% 置信区间宽度（越小表示越稳定/不确定性越低）。

---

## 7.1/7.2 已生成结果（可直接引用）

### 7.1 分段报告（S01–27 vs S28+）
输出文件：`outputs/all_seasons_metrics.csv`

该文件末尾的汇总行给出分段平均指标：

| segment | top1 | top2 | bottomN_all | bottomN_rate |
|---|---:|---:|---:|---:|
| ALL | 1.0000 | 1.0000 | 0.9767 | 0.9884 |
| S01_27 | 1.0000 | 1.0000 | 0.9794 | 0.9897 |
| S28_PLUS | 1.0000 | 1.0000 | 0.9663 | 0.9831 |

备注：若某赛季 `topk_weeks=0`（例如 season 26），则该赛季无可评估的单淘汰周，`top1/top2` 会为空（`NaN`），属于数据缺失导致的评估样本不足，不是程序错误。

### 7.2 切换季数敏感性分析（S0 ∈ {27,28,29}）
输出文件：`outputs/switchpoint_sensitivity.csv`

对不同切换点 S0，前后段指标如下（来自各 S0 对应的汇总行）：

| switchpoint S0 | pre-segment | pre bottomN_rate | post-segment | post bottomN_rate |
|---:|---|---:|---|---:|
| 27 | S01_26 | 0.9893 | S27_PLUS | 0.9852 |
| 28 | S01_27 | 0.9897 | S28_PLUS | 0.9831 |
| 29 | S01_28 | 0.9901 | S29_PLUS | 0.9803 |

结论：在 S0=27/28/29 的范围内变动时，分段一致性指标仅小幅变化，说明对切换点选择不敏感。

---

## 目录结构（约定）
- `data/`：原始与预处理数据（原始 CSV 只读；派生数据另存）
- `src/`：核心代码
- `outputs/`：最终图表与汇总表
- `runs/`：耗时实验的缓存与日志（bootstrap、CV、敏感性分析），按时间戳或参数哈希分目录
- `docs/`：方法与实现文档

---

## 快速开始
当前仓库先提供方案与协作规范，代码骨架将按上述目录结构补齐。

建议工作顺序：
1. 恢复每季每周存活集合 `A_w` 与淘汰者 `e(w)`（处理 `N/A`、淘汰后记 0、特殊周）
2. 实现 Percent 主规则下的反推（`L_elim + λ R_smooth + β R_center`）
3. （可选扩展）可进一步实现 LOOW-CV 选择 `α`；当前主线使用固定 `--alpha`，并提供 posthoc 的 `α` 扫描结果作为敏感性参考（见 `outputs/alpha_posthoc_metrics*.csv` 与 `outputs/best_alpha_posthoc*.json`）
4. 用 block bootstrap 量化不确定性
5. 输出规则对比、争议复盘、特征影响与新赛制仿真结果

---

## 如何复现主要结果（从原始 CSV 到 outputs）
以下命令在项目根目录运行，默认使用 `2026_MCM_Problem_C_Data.csv`：

1. **7.1 分段报告（全赛季指标 + S01–27 vs S28+）**
   ```bash
   python scripts/eval_all_seasons.py --out outputs/all_seasons_metrics.csv
   ```

2. **7.2 切换点敏感性（S0 ∈ {27,28,29}）**
   ```bash
   python scripts/switchpoint_sensitivity.py --out outputs/switchpoint_sensitivity.csv
   ```

3. **7.3 Bootstrap（不确定性，按赛季）**
   - 单赛季示例：
     ```bash
     python scripts/run_bootstrap.py --season 25 --B 50 --max-iter 150
     ```
   - 当前仓库已生成全赛季 bootstrap 输出（`outputs/bootstrap_season_1.csv` 至 `outputs/bootstrap_season_34.csv`）。

4. **7.4 `α` 敏感性（posthoc 扫描）**
   ```bash
   python scripts/alpha_posthoc_eval.py --out outputs/alpha_posthoc_metrics.csv --best-out outputs/best_alpha_posthoc.json
   python scripts/alpha_posthoc_eval.py --k-extra 0 --out outputs/alpha_posthoc_metrics_k0.csv --best-out outputs/best_alpha_posthoc_k0.json
   python scripts/alpha_posthoc_eval.py --k-extra 2 --out outputs/alpha_posthoc_metrics_k2.csv --best-out outputs/best_alpha_posthoc_k2.json
   ```

5. **8.1 规则偏向性指标（赛季级 + 分段汇总 + Top5）**
   ```bash
   python scripts/rule_bias_metrics.py --out outputs/rule_bias_metrics_by_season.csv
   python scripts/summarize_rule_bias.py --in outputs/rule_bias_metrics_by_season.csv --out-summary outputs/rule_bias_metrics_summary.csv --out-top5 outputs/rule_bias_top5_seasons.csv
   ```

6. **8.2 争议案例统一筛选 + 复盘图**
   ```bash
   python scripts/find_controversial_cases.py --top-k 20 --out outputs/case_candidates.csv
   python scripts/analyze_cases.py --season 30 --week 3 --out-dir outputs
   python scripts/analyze_cases.py --season 21 --week 7 --out-dir outputs
   ```

7. **8.3 特征影响分析 + 显著性检验**
   ```bash
   python scripts/analyze_features.py --bootstrap-dir outputs --out-dir outputs
   ```
   输出包含：
   - `outputs/feature_analysis_age.csv`
   - `outputs/feature_analysis_industry.csv`
   - `outputs/feature_significance_tests.csv`

---

## 复现与规范
- **随机种子**：运行时固定 numpy/torch 等随机种子，并记录到 `runs/<id>/config.json`
- **缓存**：bootstrap、CV 等耗时步骤应缓存，避免重复计算
- **合理性断言**：每周 `p` 必须满足概率约束；存活集合规模应随周合理变化

---

## 文档
- `solution_plan.md`：总体方案（主线）
- `docs/methodology.md`：为什么这么做（方法论与评估口径）
- `docs/implementation.md`：怎么跑（工程实现与复现细节）
- `.cursorrules`：协作规则
