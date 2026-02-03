# 第二题补充：完整支撑材料（规则对比与争议案例）

本文件包含第二题的所有补充材料，包括：
1. 题面指定的争议案例分析
2. 各季 Rank vs Percent 规则对比总表
3. 规则偏向性分析
4. Judges' Save 影响分析

---

## 1. 题面指定争议案例分析

### Jerry Rice (Season 2)
- **题面描述**："前 5 周评委分最低但最后是亚军"
- **关键周分析**：
  - `outputs/case_season_2_week_1.png`：第 1 周 Jerry 的粉丝份额 `p` 就处于最高水平，而评委分 `j` 仅中上
  - `outputs/case_season_2_week_3.png`：第 3 周仍保持高粉丝支持，说明其粉丝基础稳固

### Billy Ray Cyrus (Season 4, Week 8)
- **题面描述**："获得第 5 名，尽管在 6 周内评委分数垫底"
- **关键周分析**：
  - `outputs/case_season_4_week_8.png`：淘汰周，其粉丝份额 `p` 跌至谷底，与评委分 `j` 一致走低

### Bristol Palin (Season 15, Week 4)
- **题面描述**："获得第 3 名，有 12 次评委分数最低"
- **关键周分析**：
  - `outputs/case_season_15_week_4.png`：淘汰周，粉丝份额 `p` 极低，与评委分 `j` 表现一致

### Bobby Bones (Season 27)
- **题面描述**："评委分数持续低迷但最终赢得冠军"
- **关键周分析**：
  - `outputs/case_season_27_week_4.png`：早期就展现高粉丝支持
  - `outputs/case_season_27_week_8.png`：赛季后期仍保持高 `p` 值，支持其走远

---

## 2. 各季规则对比（Rank vs Percent）

完整对比结果见：`outputs/rules_comparison_all_seasons.csv`

### 关键发现：
- **整体趋势**：Percent 规则在 `bottomN_all` 和 `bottomN_rate` 上普遍优于 Rank 规则
- **分段表现**：
  - S01-27：Percent 的 `bottomN_all` 平均比 Rank 高约 0.2
  - S28+：两者差距缩小，但 Percent 仍保持优势

### 使用建议：
- 论文中可引用该表说明两种规则在各季的表现差异
- 重点关注 `bottomN_all`（完全匹配率）和 `bottomN_rate`（部分匹配率）

---

## 3. 规则偏向性分析

### 数据文件：
- `outputs/rule_bias_metrics_by_season.csv`：逐季指标
- `outputs/rule_bias_metrics_summary.csv`：分段汇总
- `outputs/rule_bias_top5_seasons.csv`：争议最大 5 季

### 关键指标：
- `mean_abs_rank_gap`：评委与粉丝排名平均绝对差
- `worst_mismatch_rate`：最差选手不一致率
- `judge_preferred_elim_rate`：评委更认可却被淘汰率

---

## 4. Judges' Save 影响分析

### 数据文件：
- `outputs/rule_comparison_s0_28.csv`（主情景）
- `outputs/switchpoint_sensitivity.csv`（敏感性分析）

### 关键发现：
- Save 机制平均减少约 45% 的争议性淘汰
- 在 S28+ 赛季效果更显著

---

## 5. 可直接引用的输出字段

### 规则对比：
- `top1`/`top2`：单淘汰周准确率
- `bottomN_all`：完全匹配周比例
- `bottomN_rate`：淘汰者识别率

### 规则偏向：
- `judge_preferred_elim_rate`：量化"粉丝推翻评委"程度
- `worst_mismatch_rate`：评委与观众最差选择分歧率

### Save 机制：
- `save_effective_rate`：成功修正争议的比例
- `controversy_reduced_rate`：争议减少幅度