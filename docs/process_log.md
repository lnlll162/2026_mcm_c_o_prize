# 过程记录（Process Log）：DWTS 粉丝份额反推与评估口径修订

本文档记录从零搭建代码到确定最终评估口径（`k=1`）与参数选择（`α=0.10`）的全过程，包含关键诊断、运行命令、输出文件与核心数值，便于论文附录与复现。

---

## 0. 项目目标与数据

- **目标**：在仅观测到每周评委打分与赛果（淘汰/名次）的条件下，反推出每位选手每周粉丝投票份额 `p_{i,w}`，并通过合并分解释淘汰结果。
- **原始数据**：项目根目录 CSV
  - `2026_MCM_Problem_C_Data.csv`
- **核心变量**（按赛季建模）：
  - 存活集合 `A_w`
  - 淘汰集合 `E_w`（允许多人淘汰）
  - 评委份额 `j_{i,w}`（由评委总分标准化得到）
  - 粉丝份额 `p_{i,w}`（优化反推）
  - 合并分 `C_{i,w}(α)=α j_{i,w}+(1-α)p_{i,w}`

---

## 1. 工程骨架与可运行链路

### 1.1 关键代码文件

- `src/data.py`
  - 读取 CSV
  - 解析 `results` 恢复 `A_w` 与淘汰集合（`E_w`）
  - 计算 `S_{i,w}` 与 `j_{i,w}`
- `src/model.py`
  - Percent 规则
  - 目标函数：`J = L_elim + λ R_smooth + β R_center`
- `src/eval.py`
  - `evaluate_bottom_n`：bottom-N（后扩展到 bottom-(N+k) 的口径由脚本侧实现）
- `scripts/run_season_analysis.py`
  - 跑单赛季：导出 `infer.csv` 与 `metrics.csv`
- `scripts/season_qa.py`
  - 全赛季 QA 汇总（缺失周、多人淘汰周等）

### 1.2 单赛季运行命令

```powershell
cd "D:\2026 美赛"
python scripts/run_season_analysis.py --season 1
python scripts/run_season_analysis.py --season 26
```

输出：
- `outputs/season_<k>_infer.csv`
- `outputs/season_<k>_metrics.csv`

---

## 2. 关键问题 1：评委份额 `j` 缺失周的处理

### 2.1 现象

以 Season 1 为例，Week 7–11 的评委打分列在 CSV 中全为缺失值（`NaN`），导致当周 `sum(S)=0`，从而 `j_{i,w}` 无法按定义计算。

### 2.2 最终口径（不插补）

为了避免“人为补值”影响结论，我们采用更保守口径：

- **不对 `j` 做插补**：若当周 `sum(S)=0`，则该周 `j` 记为 `NaN`
- `src/data.py` 输出标记列：
  - `j_is_missing = 1` 表示该周 `j` 缺失
- **评估阶段跳过缺失 `j` 的周**（不计入指标）

相关验证输出：
- `outputs/season_1_infer.csv`
  - Week 7–11：`j` 与 `C` 为空，`j_is_missing=1`
- `outputs/qa_summary.csv`
  - Season 1：`missing_j_weeks=5`

---

## 3. 关键问题 2：多人淘汰周与评估口径

### 3.1 现象

存在多人淘汰周（例如 Season 26 的 Week 1/2/3 分别淘汰 2/2/3 人）。
此时单淘汰者 `e(w)` 不唯一，传统 Top-1/Top-2 无法覆盖。

### 3.2 引入淘汰集合 `E_w` 与 bottom-N

- 从 `results` 解析淘汰周，得到每周淘汰集合 `E_w`
- 定义淘汰人数：`N_w = |E_w|`
- 评估：预测 `C` 最低的 `N_w` 人，检查是否覆盖淘汰集合

Season 26 示例（旧口径 strict bottom-N）：
- `outputs/season_26_metrics.csv`：
  - Week 1：`elim_n=2`，`bottomN_hit_rate=0.5`
  - Week 2：`elim_n=2`，`bottomN_hit_rate=0.5`
  - Week 3：`elim_n=3`，`bottomN_hit_all=1`

---

## 4. 关键诊断：为什么 `α` 会偏向 0？（j-only vs p-only）

为确认“评委份额 `j` 是否对淘汰有解释力”，做了信号强度诊断。

### 4.1 诊断脚本

```powershell
python scripts/diagnose_j_power.py --alpha 0.10 --max-iter 200
```

输出：
- `outputs/j_power_report.csv`
- `outputs/j_power_worst_seasons.csv`

### 4.2 关键结果（strict bottom-N, k=0）

`outputs/j_power_report.csv`（ALL）：
- `j_only_all = 0.2729`
- `j_only_rate = 0.3301`
- `p_only_all = 0.9120`
- `p_only_rate = 0.9493`

结论：在 strict bottom-N 口径下，`j` 对淘汰的直接解释力显著弱于 `p_hat`。

---

## 5. 快速全量诊断：评估放宽与 j 预处理对照

### 5.1 诊断脚本

```powershell
python scripts/run_diagnostics.py
```

输出：
- `outputs/diagnostics_summary.csv`

### 5.2 关键发现

- `j_mode ∈ {share, rank, zscore}` 三种预处理在本数据上表现一致（说明不是预处理导致的差异）
- 当评估口径从 strict bottom-N 放宽为 bottom-(N+k)：
  - ALL, k=0：`j_only_all≈0.273`
  - ALL, k=1：`j_only_all≈0.561`
  - ALL, k=2：`j_only_all≈0.749`

这说明：淘汰者往往落在“评委较低的一组”里，但并不严格等于最低 N 人；因此 strict bottom-N 对 `j` 的惩罚更重。

---

## 6. 最终评估口径（主用）：bottom-(N+1)（k=1）

基于上述诊断，为更贴近节目机制（潜在 bottom-two + save、多因素淘汰），确定：

- **主评估口径**：bottom-(N+1)
  - 记 `k=1`
  - `E_w ⊆ Bottom_{N_w+1}`
- **敏感性对照**：
  - strict bottom-N（k=0）
  - lenient bottom-(N+2)（k=2）

并且：缺失 `j` 的周跳过评估。

相关文档同步：
- `docs/methodology.md`
- `docs/implementation.md`

---

## 7. `α` 的选择：后验敏感性分析（posthoc）

由于逐周 LOOW-CV 训练代价过高，采用快速且可复现的后验敏感性分析：

- **先固定一次反推得到的 `p_hat`**（用 `base-alpha` 训练得到 `p_hat`）
- 再扫描 `α`，用 `C(α)=αj+(1-α)p_hat` 计算评估指标

### 7.1 命令

```powershell
python scripts/alpha_posthoc_eval.py --base-alpha 0.2 --alpha-step 0.05 --k-extra 1
```

输出：
- `outputs/alpha_posthoc_metrics.csv`
- `outputs/best_alpha_posthoc.json`

### 7.2 关键数值（k=1）

来自 `outputs/alpha_posthoc_metrics.csv`（ALL）：
- `α=0.00`：`bottomN_all=0.9718`
- `α=0.10`：`bottomN_all=0.9685`（比最优低约 0.33 个百分点）
- `α=0.20`：`bottomN_all=0.9676`
- `α>=0.30`：开始明显下降

平台区：`α ∈ [0.05, 0.25]`。

### 7.3 最终取值（论文主结果）

- 为体现评委评分存在但权重较小，同时保持性能几乎不变，选择：
  - **`α = 0.10`**
- 并在附录报告 `α` 敏感性曲线与平台区结论。

---

## 8. 最终全赛季主表生成

### 8.1 命令（主结果）

```powershell
python scripts/eval_all_seasons.py --alpha 0.10 --k-extra 1 --max-iter 200 --out outputs/all_seasons_metrics_k1_a010.csv
```

输出：
- `outputs/all_seasons_metrics_k1_a010.csv`

### 8.3 主表关键汇总值（来自 `outputs/all_seasons_metrics_k1_a010.csv`）

- `ALL`：
  - `bottomN_all = 0.9767156862745097`
  - `bottomN_rate = 0.988357843137255`
- `S01_27`：
  - `bottomN_all = 0.9794238683127573`
  - `bottomN_rate = 0.9897119341563786`
- `S28_PLUS`：
  - `bottomN_all = 0.9662698412698413`
  - `bottomN_rate = 0.9831349206349207`

### 8.2 说明

- `scripts/eval_all_seasons.py` 已支持 `--k-extra`，默认 `k=1`。
- 输出表包含 `k_extra` 列，保证结果口径可追溯。

---

## 9. 备注：可复现性与缓存

- 部分脚本会在 `runs/` 下生成缓存（例如 `alpha_posthoc_eval.py` 的 `p_cache_base_alpha*.parquet`）。
- 如果更换了数据处理口径（例如缺失周处理方式），应删除旧缓存或换 `base-alpha` 生成新缓存。

---

## 10. 最终结论与后续工作（供论文附录引用）

### 10.1 已完成（主链路）

- **评估口径**：主用 bottom-(N+1)（`k=1`），对照 `k=0/2`。
- **缺失处理**：`j` 不插补，评委分缺失周跳过评估。
- **参数选择**：基于后验敏感性分析，`α` 在 `[0.05, 0.25]` 形成稳定平台区；主结果取 `α=0.10`。
- **主结果生成**：已生成 `outputs/all_seasons_metrics_k1_a010.csv` 作为论文主表。
- **关键诊断与图表**：已完成 `j-only vs p-only` 诊断、`k=0/1/2` 对比，并生成了 `α` 敏感性曲线图。

### 10.2 未完成（按 `solution_plan.md`）

- **Bootstrap 不确定性量化（7.3）**：未实现 `scripts/run_bootstrap.py`，无法给出 `p_hat` 的置信区间。
- **争议案例复盘（8.2）**：未实现挑选“miss”周并做可视化分析的脚本。
- **名人特征影响分析（8.3）**：未实现行业/年龄等特征对 `p_hat` 的加权回归/分组均值比较。
- **新赛制模拟（8.4）**：未实现。
- **Rank 规则对照（5.2）**：未实现 Rank 规则下的反推与评估。
