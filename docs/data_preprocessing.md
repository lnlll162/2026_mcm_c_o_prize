# 数据预处理说明（Data Preprocessing）

本文档用于在论文中单独展示本项目的数据预处理流程，确保“从原始 CSV 到可建模数据”的每一步可复现、可解释。

对应代码实现主要位于：`src/data.py`。

---

## 1. 输入数据与核心字段

- **原始数据文件**：`2026_MCM_Problem_C_Data.csv`（只读）
- **关键字段（由代码自动推断列名）**：
  - `season`：赛季编号
  - `celebrity` / `celebrity_name` / `name`：选手姓名
  - `results` / `placement`：赛季结果字段（用于恢复淘汰周次）
- **评委分数列**：形如 `weekX_judgeY_score` 或包含 week/wk/w + score/judge/points 等关键词的列

---

## 2. 列名推断与标准化

对应函数：`infer_key_columns(df)`

- 对原始列名先做统一清洗：去除首尾空格。
- 通过候选列表自动推断：
  - `season_col`：`season/season_number/seasonnum`
  - `name_col`：`celebrity/celebrity_name/name/contestant/star`
  - `results_col`：`results/result/outcome/placement/rank`

若关键列无法推断，代码会直接报错终止，避免“悄悄用错列”。

---

## 3. 周次分数列识别（Week Score Columns）

对应函数：`find_week_score_columns(df)`

目标：识别每一周的评委评分列集合，构造 `week -> [score_cols...]`。

### 3.1 识别规则
- 列名必须包含周次信息（优先匹配 `week/wk/w` + 数字）。
- 列名必须像“评分列”：包含 `score/points/judge/judges/total` 等关键词。
- 排除明显非评分列：例如包含 `rank/result/elim/place/vote/percent/share` 等关键词。

### 3.2 输出
得到 `week_score_cols: Dict[int, List[str]]`，并以周次排序。

---

## 4. 解析 `results` 字段：淘汰周次

对应函数：`parse_results_to_elim_week(results_value)`

目标：从 `results` 字段中解析“淘汰发生在第几周”。

### 4.1 解析策略
- 支持常见格式：
  - `Eliminated Week 3`
  - `Week 3` / `W3`
  - 纯数字
- 若是冠军/亚军/最终名次等信息（通常为小数字 1–4），**不视为淘汰周次**，返回 `None`。

> 注：由于不同数据源可能在 `results` 中混入“名次”与“淘汰周次”，本规则用于最大限度避免误读。

---

## 5. 恢复每周存活集合 `A_w` 与淘汰者

### 5.1 单淘汰口径：`A_w` 与 `e(w)`
对应函数：`build_alive_sets_and_elims(df_season)`

- 先确定该季最大周数 `W = max(week_score_cols.keys())`。
- 对每个周次 `w=1..W`：
  - `A_w`：若选手淘汰周次 `elim_week` 为 `None`（未淘汰）或 `elim_week >= w`，则该周存活。
  - `e(w)`：若恰好只有 1 人 `elim_week == w`，则视为该周淘汰者；若多人淘汰则 `e(w)=None`（由模型与评估阶段兼容处理）。

### 5.2 多淘汰口径：`A_w` 与 `E_w`
对应函数：`build_alive_sets_and_elim_sets(df_season)`

- 与上类似，但对每周输出被淘汰集合 `E_w`（允许多人）。

---

## 6. 评委总分计算 `S_{i,w}`

对应函数：`compute_judge_totals(df_season, week_score_cols)`

- 将周评分列转为数值：`pd.to_numeric(errors="coerce")`，使 `N/A` 变为 `NaN`。
- 每位选手当周总分：
  - `S_{i,w} = sum(scores, skipna=True)`
- 若整周缺失导致 `S` 为 `NaN`，后续会按 0 处理。

---

## 7. 构造评委份额 `j_{i,w}`（标准化）与缺失标记

对应函数：`build_season_frame(df, season)`

对每个周次 `w`：
- 在该周存活集合 `A_w` 上取 `S_alive`。
- 分母：`denom = sum_{k in A_w} S_{k,w}`。
- 若 `denom <= 0`（该周评委分不可用）：
  - 令 `j_{i,w} = NaN`
  - 设置 `j_is_missing = 1`
- 否则：
  - `j_{i,w} = S_{i,w} / denom`
  - 设置 `j_is_missing = 0`

输出 `season_frame` 的核心列：
- `season, week, name, S, j, j_is_missing`

> 说明：本项目**不在预处理阶段对 `j` 做插补**；缺失周在评估阶段会被跳过，以避免引入不可验证假设。

---

## 8. 特殊周与缺失处理原则汇总

- **评委缺勤/列缺失（N/A）**：在 `S_{i,w}` 汇总时忽略（`skipna=True`）。
- **淘汰后分数为 0**：通过 `A_w` 过滤，淘汰后不再进入存活集合。
- **多人淘汰周**：
  - `build_alive_sets_and_elims` 中 `e(w)=None`
  - 评估使用 `E_w`（多淘汰集合）进行 Bottom-N 类指标
- **无淘汰周**：`E_w` 为空，评估时跳过。

---

## 9. 预处理产物与下游接口

- 下游建模函数（主线）：
  - `infer_fan_shares_percent(season_frame, A, e, cfg)`
- 下游评估函数：
  - `evaluate_topk(infer_df, e, skip_missing_j=True)`（单淘汰周）
  - `evaluate_bottom_n(infer_df, E, skip_missing_j=True)`（多淘汰周）

---

## 10. 可复现性说明（最小复现）

只要拥有原始 CSV，即可通过脚本生成所有下游结果（详见 `README.md` 的“如何复现主要结果”一节）。
