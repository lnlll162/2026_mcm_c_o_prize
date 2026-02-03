# 实现与复现说明（How）：运行流程与工程约定

本文档说明如何组织代码与产物、如何复现实验与图表（“怎么跑/怎么复现”）。方法论与评估口径见 `docs/methodology.md`。

---

## 1. 目录结构（约定）
- `data/`：原始与预处理数据
  - 原始数据：`data/2026_MCM_Problem_C_Data.csv`（只读）
  - 派生数据：如 `data/derived/alive_sets.parquet`、`data/derived/elims.parquet`
- `src/`：核心代码
  - `src/data.py`：加载 CSV、解析 `results`、恢复 `A_w`/`e(w)`、计算 `j_{i,w}`
  - `src/model.py`：定义并优化 `J = L_elim + λ R_smooth + β R_center`
  - `src/eval.py`：Top-1/Top-2、一致性分段、切换点敏感性、可视化
- `runs/`：耗时实验缓存与日志
  - 结构建议：`runs/<timestamp_or_hash>/{config.json,metrics.json,artifacts/...}`
- `outputs/`：最终图表与汇总表（用于论文）

---

## 2. 环境与依赖（建议）
- Python 3.10+
- 推荐依赖：`pandas`, `numpy`, `scipy`, `matplotlib`, `seaborn`（如需 GPU/自动微分再引入 `torch`）

> 依赖清单与安装命令可在代码骨架落地后再补齐，以避免与队伍环境冲突。

---

## 3. 运行配置与可复现性
每次运行必须记录以下配置，并固定随机性：
- `seed`：随机种子（numpy/torch）
- `alpha`：评委权重（或其候选网格与 CV 选择结果）
- `lambda`：平滑强度
- `beta`：中心化强度
- `delta`：Huber 阈值
- 赛季范围、是否执行 bootstrap/CV 等

建议将其写入：
- `runs/<id>/config.json`
- 同目录保存：`metrics.json`（Top-1/Top-2、CI 宽度等汇总）

---

## 4. 建议的实现顺序（最小可用版本 → 完整复现）
1. **数据预处理**：
   - 解析 `results` 得到淘汰周次
   - 恢复每季每周存活集合 `A_w`
   - 处理 `N/A` 与淘汰后记 0
2. **反推主链路（Percent）**：
   - 计算 `j_{i,w}`
   - 用 softmax 参数化优化 `p_{i,w}`
   - 输出 `p_hat` 与 `C_hat`
3. **评估**：
   - 主指标：Bottom-(N+1)（`N=|E_w|`，兼容多人淘汰周与潜在 Judges' Save 机制）
   - 对照：Strict Bottom-N（k=0）与 Lenient Bottom-(N+2)（k=2）
   - 切换季数敏感性（`S0 ∈ {27,28,29}`）
   - 评委分缺失周（`j` 不可计算）：评估阶段跳过该周
4. **参数选择与稳健性**：
   - `alpha`：对 `alpha` 做敏感性分析/网格搜索；以 Bottom-(N+1) 指标为主
   - `lambda/beta/delta`：敏感性分析
5. **不确定性**：
   - 周级 block bootstrap
6. **产出题目要求**：
   - 规则对比、争议复盘、特征影响、新赛制仿真

---

## 5. 快速调试检查（强烈建议保留）
- `A_w` 规模随周递减是否合理
- 每周 `j_{i,w}` 是否在 `A_w` 上求和为 1
- 每周 `p_{i,w}` 是否满足 simplex 约束
- `p_hat` 时间序列是否出现明显异常尖峰（可与 Huber δ 的敏感性联动）

---

## 6. 常见问题
- **Q：为什么不把 Judges’ Save 当作逐周硬约束？**
  - A：CSV 未提供逐周 Save 标记与 bottom-two 名单，硬编码会不可实现且引入循环论证。
- **Q：为什么评估要用 Top-2？**
  - A：题面描述后期赛季可能存在 bottom-two + 评委二选一，淘汰者可能为倒数第二；Top-2 更兼容该机制。
