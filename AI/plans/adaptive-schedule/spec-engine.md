# 算法规格：记忆层与执行层

本文件是 `AI/plans/adaptive-schedule/exec-2026-11-30.md` 的附录，规定公式、参数、字段语义和模拟验收工具。公式和默认值是契约，执行者不改；内部变量名、函数拆分和性能优化可以自定。规划阶段的参考模拟脚本不进仓库，本文件已写全实现所需的信息。

## 1. 记忆层

### 1.1 遗忘曲线

```
DECAY  = -0.5
FACTOR = 19/81                         # 使 R(S, S) = 0.9
R(t, S) = (1 + FACTOR · t / S) ^ DECAY   # t：距上次练习的业务日天数（≥0），S：稳定度（天）
interval(S, r) = S / FACTOR · (r^(1/DECAY) − 1)   # 回忆概率降到 r 所需天数
```

- 业务日按 `common.business_today()` 和反馈的 `review_date`（Asia/Shanghai）计算，与现有规则一致。
- S 夹在 [0.1, 36500]，D 夹在 [1, 10]。日期计算沿用现有日期上限夹紧（`9999-12-31`）。

### 1.2 评分映射

| 条件 | 等级 g | 名称 |
|---|---|---|
| 答错 | 1 | 忘了 |
| 答对且 `sub_score < high_score_threshold`（默认 7） | 2 | 吃力 |
| 答对且 `high_score_threshold ≤ sub_score < easy_score_threshold`（默认 10） | 3 | 正常 |
| 答对且 `sub_score ≥ easy_score_threshold` | 4 | 很熟 |

答错但分数高（原「粗心/陷阱」）按 g=1 处理；展示标签仍按 1.7 节给出。

### 1.3 首次练习

```
S0 = w[g−1]
D0(g) = clamp(w4 − e^(w5·(g−1)) + 1, 1, 10)
```

### 1.4 后续练习

记上次练习后经过 t 天，练前回忆概率 r = R(t, S)：

```
若 t = 0（同一业务日再次练习）:
    S' = S · e^(w17 · (g − 3 + w18))
否则若 g = 1:
    S' = min(S, w11 · D^(−w12) · ((S + 1)^w13 − 1) · e^(w14 · (1 − r)))
否则:
    hard = w15 if g = 2 else 1
    easy = w16 if g = 4 else 1
    S' = S · (1 + e^w8 · (11 − D) · S^(−w9) · (e^(w10 · (1 − r)) − 1) · hard · easy)
D' = D + (−w6 · (g − 3)) · (10 − D) / 9
D'' = clamp(w7 · D0(4) + (1 − w7) · D', 1, 10)
```

同批同题按提交顺序逐条转换，与现有 `transition_review()` 的顺序语义一致。

### 1.5 默认参数 `memory_weights`

19 个数。前 4 个、w8、w11、w14 用用户 688 条历史拟合，其余取 FSRS-5 公开默认值；w3 的拟合值 847 因样本不足封顶为 60。

```
[1.0347, 4.2619, 20.5610, 60.0, 7.1949, 0.5345, 1.4604, 0.0046, 2.2259, 0.1192,
 1.0193, 5.0272, 0.11, 0.2961, 1.1122, 0.2315, 2.9898, 0.5166, 0.6621]
```

拟合方式（供后续校准脚本复现）：
- 按题目重放历史，以「下一次是否答对」为标签、`R(t, S)` 为预测，对上述 7 个参数做乘法坐标搜索，候选倍数 {0.5, 0.7, 0.85, 1.2, 1.5, 2, 3, 5, 8}，迭代 4 轮。
- 目标是 logloss：默认参数 0.654，拟合后 0.575。

### 1.6 每题状态与每条反馈

每题（投影）新增：
- `stability`（S）
- `difficulty`（D）
- `lapses`（累计答错）
- `wrong_streak`（末尾连错，替代现从历史现算的值，语义不变）
- `last_wrong_at`（最近一次答错的业务日）

已有字段 `attempts`、`last_review_at`、`kill_count`、`revive_stage`、`revive_anchor_at` 继续写入；含义见 1.7–1.9 节。

每条反馈（历史投影）新增 `pre_recall`：按 κ=1 计算的练前回忆概率，新题首练为空。它用于自校准和诊断，不参与展示排序。

不再计算：`ef`、`repetition`、SM-2 `interval_days`、熟练度衰减。兼容列保留在表里时写确定值，规则如下：
- `ef` 写 2.5；
- `repetition` 写末尾连续答对次数；
- `interval_days` 写 `round(interval(S, 0.9))`；
- `mastery` 写本条反馈的 `pre_recall`，新题首练写 0。

任何对外接口和页面不得把这几列当作排序或展示依据。

### 1.7 状态标签与击杀

| 本次反馈 | 原状态 | 新标签 | 展示标签 |
|---|---|---|---|
| 高分答对（g=3 或 4） | 任意 | `#状态/已击杀` | 已击杀 |
| 低分答对 | 已击杀 | `#状态/待攻克` | 磨合中 |
| 低分答对 | 非击杀 | 不变 | 磨合中 |
| 高分答错 | 任意 | 已击杀改为 `#状态/待攻克`，否则不变 | 粗心/陷阱 |
| 低分答错 | 任意 | 已击杀改为 `#状态/待攻克`，否则不变 | 真不会 |

- 击杀判定只看标签，不再看 `mastery ≥ 1`。`is_killed_state()` 及所有调用方要改为只读标签，或改为读新的布尔字段。
- 退出击杀时，档位和 `revive_anchor_at` 清零；`kill_count` 保留。

### 1.8 档位（只显示）

对已击杀题，取 `S·κ`，档位阈值 `kill_stage_thresholds_days` 默认 [14, 45, 90, 150]：

| 稳定度 | 档位 |
|---|---|
| 不足 14 天 | 第 1 档 |
| 14–45 天 | 第 2 档 |
| 45–90 天 | 第 3 档 |
| 90–150 天 | 第 4 档 |
| 150 天及以上 | 第 5 档 |

- 投影的 `revive_stage` 存按 κ=1 计算的档位，供 SQL 直接读取的地方使用。
- 读接口返回的档位按当前 κ 计算。
- 非击杀题档位为 0。

### 1.9 累计击杀次数

`kill_count` 在两种情况下加 1：
- 原状态非击杀、本次高分答对；
- 原状态已击杀、本次高分答对，并且练前回忆概率 `pre_recall < 0.9`（属于「到期复核通过」）。

提前练习（`pre_recall ≥ 0.9`）不加。`revive_anchor_at` 记最近一次加 1 的业务日。

### 1.10 自校准系数 κ（读取时计算，不落库）

1. 取最近 `calibration_window`（默认 150）条带 `pre_recall` 的有效反馈，撤销的不算。
2. 每条换算 `x = pre_recall^(−2) − 1`；对候选 κ，有 `R_κ = (1 + x/κ)^(−0.5)`。
3. 在 [κ_min, κ_max]（默认 [0.4, 2.5]）上按 0.05 步长，取使 `|mean(R_κ) − 答对率|` 最小的 κ；并列时取最接近 1 的。
4. 样本不足 30 条时，κ = 1。

之后所有读取时的回忆概率都用 `R(t, S·κ)`。

### 1.11 读取时派生字段

| 字段 | 定义 |
|---|---|
| `recall` | `R(today − last_review_at, S·κ)`；新题为 null |
| `due_date` | 旧题为 `last_review_at + ceil(interval(S·κ, R*))`，R* 见 2.3 节；新题为空 |
| `mastery` / `decayed_mastery` | 兼容别名，都等于 `recall`，新题为 0；阶段 4 后前端不再读 |
| `is_revived` | 已击杀且 `recall < R*` |
| `next_revive_date` | 已击杀题的 `due_date` |
| `dormant_days` | 已击杀题的 `ceil(interval(S·κ, R*))` |
| `revive_stage` | 按 1.8 节、使用当前 κ |
| `ef` | 从对外字段删除；阶段 2 先保留值 2.5，阶段 4 清理调用方后删除 |

### 1.12 旧数据

- 只有旧导入快照、没有反馈事件的题，按以下规则建立状态：
  - S 取 `clamp(旧 interval_days, 1, 365)`，无法解析时取 1；D 取 5；`last_review_at` 沿用旧快照。
  - 旧快照没有可靠日期时，视为 `recall = 0`，理由为 `review`。
  - 状态标签沿用旧快照。
- 生产快照的旧导入行数为 0（实测），但这条代码路径必须有测试。

### 1.13 标准答案（单元测试用，按 1.5 节参数，保留 4 位小数）

| 序列（天, 分, 对错） | 每步结果（pre_recall, S, D） |
|---|---|
| A：(0, 8, 对) → (26, 9, 对) | 首练 S=20.5610, D=5.2824；第 26 天 pre=0.8782, S=120.9347, D=5.2730 |
| B：(0, 2, 错) → (3, 5, 对) → (13, 8, 对) | S=1.0347, D=7.1949；pre=0.7715, S=3.2398, D=7.6297；pre=0.7616, S=27.4201, D=7.6095 |
| C：(0, 10, 对) → (40, 3, 错) → (43, 7, 对) | S=60.0, D=3.2245；pre=0.9299, S=11.3611, D=5.4133；pre=0.9704, S=24.8400, D=5.4032 |
| D：(0, 2, 错) → (0, 8, 对)，同一业务日 | S=1.0347, D=7.1949；pre=1.0, S=1.4567（短期公式）, D=7.1766 |

- `D0(g)`：g=1..4 依次为 7.1949、6.4883、5.2824、3.2245。
- `interval(S, r)`：
  - S=20.561 时，r=0.75／0.80／0.85／0.90／0.92 依次为 68.18／49.31／33.67／20.56／15.91 天；
  - S=1.0347 时依次为 3.43／2.48／1.69／1.03／0.80 天。
- κ 换算：pre_recall 为 0.9、0.6、0.3 时，κ=0.5 得 0.8250、0.4685、0.2171；κ=2 得 0.9461、0.7276、0.4064。

## 2. 执行层（`omrs/planner.py`，纯函数）

### 2.1 输入

- **题目快照：**未停用、未归档的题目投影（含 1.6 节字段）、`entry_date`／`created_at`、科目、分类、知识点和标记。
- **反馈记录：**最近 28 天每业务日的有效反馈条数（含即时练习），以及 1.10 节的 κ 样本。
- **其它：**活动 Session 中尚未反馈的题目集合、今天的业务日、调参。
- **筛选：**沿用现有筛选（科目、分类、知识点、标记任一／全部、录入日期）。控制器（2.3 节）始终用全量题目计算，选题（2.5 节）只在筛选结果内进行。

### 2.2 练习量估计

- `cap(d)`：工作日 = `weekday_capacity`（默认 10）；周末 = `weekend_est`。
- `weekend_est`：最近 `capacity_window_days`（默认 28）天内全部周末日实际题数的均值，没练的日子算 0，结果夹在 [0, 60]。窗口内的周末日少于 2 天时，取 `weekend_capacity_default`（默认 25）。
- `pending`：活动 Session（状态 active）中尚未反馈的题数；暂停的计划不计入。
- `suggested_count = max(0, cap(today) − pending)`。

### 2.3 平衡控制器（视野 H = 14 天，无状态）

```
C   = Σ_{k=0}^{13} cap(today + k)
λ   = 近 28 天新录入题数 / 28（不含已停用、已归档）
B_new = 从未练过的候选题数
new_need = H·λ + B_new · H / new_backlog_clear_days      # 默认 28
old_need(r) = #{旧题 | R(t+H, S·κ) < r}
s(r) = 0                                          若 B_new = 0 且 λ = 0
     = clamp(new_need / (new_need + old_need(r)), new_share_min, new_share_max)   否则
R* = 从 target_recall_max 到 target_recall_min、步长 0.01，第一个满足 old_need(r) ≤ C·(1 − s(r)) 的 r；
     都不满足时取 target_recall_min
s  = s(R*)
```

默认 `target_recall_min/max = 0.75/0.92`，`new_share_min/max = 0.25/0.60`。

### 2.4 价值评分

- **旧题**（`recall < R*`）：`v = (R* − recall) / R*`。
  - 顽固题（`wrong_streak ≥ leech_fail_threshold`，默认 3）：`v ×= leech_value_factor`（默认 0.5）。
  - 再加标记加成：沿用现有 `label_priority_map` 与 `label_bonus_cap`，默认全为 0。
- **新题：**不与旧题比较分数，由名额保证（2.5 节）。组内顺序为：标记加成降序，然后按日期（新错题最新优先、积压新题最早优先），最后按 `question_id` 排序。
- **科目递减：**每选中一题，该科目后续候选的有效价值乘以 `subject_decay`（默认 0.85），只作用于旧题的贪心选择。
- 所有排序最终都用 `question_id` 打破平局，保证结果确定。

### 2.5 约束选题 `plan_batch(n)`

1. `k_new = min(B_new_filtered, round(n·s))`；若有新题且 n ≥ 3，则 `k_new = max(1, k_new)`。
2. **旧题：**贪心选择 `v · subject_decay^(该科已选数)` 最大者，直到选满 `n − k_new` 或没有候选。重练题（`last_wrong_at` 在 7 天内）累计超过 `round(n · relearn_cap)`（默认 0.3）时跳过，并记入「被跳过的重练题」。
3. **新题：**
   - 剩余名额记为 `slots`。新错题为录入不超过 `fresh_days`（默认 7）天的题，最新的排前；积压新题为其余新题，最早的排前。
   - `f = min(新错题数, max(ceil(slots/2), slots − 积压新题数))`。
   - 先取前 f 道新错题，再用积压新题补满，仍不足时用剩余新错题补。
4. **仍不足 n 时：**先用未到期旧题补，按 `recall` 升序（理由为「提前巩固」）；再用被跳过的重练题补。
5. n = 0 时返回空批次，但控制器状态照常返回。

### 2.6 执行编排

- 批次按科目分组，组的先后按该科目第一道入选题的入选顺序。
- 组内顺序：重练、复习（含击杀复核）、新错题、积压新题、提前巩固。
- 每组给出预计用时，沿用前端 `estimateMinutes` 的规则：每题 `max(3, round(难度 × 1.5))` 分钟。

### 2.7 推荐理由

每道题返回 `reason: {code, text, flags[]}`；文案由后端生成，前端只做展示：

| code | 文案 |
|---|---|
| `new_fresh` | 「新错题 · 今天录入」或「新错题 · {d} 天前录入」 |
| `new_backlog` | 「积压新题 · 已等 {d} 天」 |
| `relearn` | 「{d} 天前答错 · 回忆约 {p}%」 |
| `review` | 「回忆约 {p}% · 低于目标 {t}%」 |
| `killed_review` | 「已击杀第 {k} 档 · 回忆约 {p}%」 |
| `early` | 「提前巩固 · 回忆约 {p}%」 |

`flags` 可包含两种：
- `leech`：附文案「连错 {n} 次 · 建议整理」；
- `label`：附文案「标记加成」。

百分比四舍五入为整数。

### 2.8 状态对象 `plan`

```
{
  "date": "YYYY-MM-DD", "is_weekend": bool,
  "suggested_count": int, "pending_in_plans": int,
  "capacity": {"weekday": int, "weekend": float, "weekend_source": "history|default",
               "recent": [{"date": "YYYY-MM-DD", "done": int}] × 14,      # 节奏条，倒序到今天
               "next": [{"date": "YYYY-MM-DD", "cap": float}] × 7},
  "target_recall": float, "target_range": [min, max], "new_share": float,
  "kappa": float, "kappa_samples": int,
  "backlog": {"old": int, "new": int, "old_days": float, "new_days": float|null, "leech": int},
  "intake_per_day": float,
  "composition": {"new_fresh": int, "new_backlog": int, "relearn": int, "review": int, "early": int},
  "warnings": [{"code": str, "level": "info|warn", "text": str}]
}
```

- `old_days = backlog.old / max(0.1, C/H · (1 − s))`。
- `new_days = backlog.new / (C/H · s − λ)`；分母 ≤ 0 时为 null，页面显示「按当前录入速度无法消化」。
- `composition` 描述本次返回的批次。

### 2.9 提示

| code | 条件 | 级别 | 文案要点 |
|---|---|---|---|
| `capacity_short` | `R* = target_recall_min` 且 `old_need(R*) > 1.2 · C·(1 − s)` | warn | 练习量跟不上，积压会上升；给出两条可做的事（调高周末题量、整理或停用不需要的题） |
| `intake_high` | `λ > C/H · s` | warn | 近 28 天日均录入 {λ} 道，而每天只能消化约 {C/H·s} 道新题 |
| `welcome_back` | 距最近一次有反馈的业务日 ≥ 2 天 | info | 欢迎回来；积压 X 道，今天 N 题能消化约多少；不用「逾期」「落后」等字眼 |
| `leech_pending` | 未停用的顽固题 > 0 | info | 有 N 道题反复答错，建议整理 |
| `plans_pending` | `pending > 0` | info | 已有计划还剩 N 题，今天建议再加 `suggested_count` 题 |

## 3. 调参键

| 键 | 默认 | 范围／校验 | 改后是否重放 |
|---|---|---|---|
| `memory_weights` | 见 1.5 节 | 19 个有限正数；w7 在 [0, 1]；拒绝布尔 | 是 |
| `high_score_threshold` | 7 | 1–10 整数，且小于 `easy_score_threshold` | 是 |
| `easy_score_threshold` | 10 | 2–11 整数；11 表示不使用「很熟」档 | 是 |
| `weekday_capacity` | 10 | 0–100 整数 | 否 |
| `weekend_capacity_default` | 25 | 0–100 整数 | 否 |
| `capacity_window_days` | 28 | 14–84 整数 | 否 |
| `target_recall_min` / `target_recall_max` | 0.75 / 0.92 | 0.5 ≤ min < max ≤ 0.97 | 否 |
| `new_share_min` / `new_share_max` | 0.25 / 0.60 | 0 ≤ min ≤ max ≤ 1 | 否 |
| `new_backlog_clear_days` | 28 | 7–180 整数 | 否 |
| `fresh_days` | 7 | 1–30 整数 | 否 |
| `relearn_cap` | 0.3 | 0–1 | 否 |
| `subject_decay` | 0.85 | (0, 1] | 否 |
| `leech_fail_threshold` | 3 | 沿用现有校验 | 否 |
| `leech_value_factor` | 0.5 | [0, 1] | 否 |
| `label_bonus_cap` | 1.0 | 沿用现有校验 | 否 |
| `calibration_window` | 150 | 30–1000 整数 | 否 |
| `kappa_min` / `kappa_max` | 0.4 / 2.5 | 0.1 ≤ min < 1 < max ≤ 5 | 否 |
| `kill_stage_thresholds_days` | [14, 45, 90, 150] | 4 个严格递增的正整数 | 否 |

- **废弃键**兼容读取但不生效，保存时清理：`decay_mastery_factor`、`decay_base`、`revive_intervals_days`、`ef_cold_attempts`、`ef_up`、`ef_down`、`priority_days_divisor`、`priority_days_weight`、`attack_bonus`、`attack_mastery_threshold`、`proficiency_factor`、`revive_priority_bonus`、`kill_demote_factor`、`leech_priority_bonus`，以及已兼容的 `kill_streak`、`revive_decay_threshold`、`revive_tier_multiplier`。
- 「否」的键改后立即生效，不必重放。沿用同一发布路径也可以，但保存后的读接口必须立刻反映新值。

## 4. 模拟验收工具 `tools/schedule_sim/`

### 4.1 组成

| 文件 | 职责 |
|---|---|
| `tools/schedule_sim/simulate.py` | 命令行入口 |
| `tools/schedule_sim/synthetic.py` | 合成快照生成器 |
| `tools/schedule_sim/student.py` | 扮演学生的「真实记忆」模型 |
| `tools/schedule_sim/legacy_policy.py` | 冻结的 v2.16.0 基线 |
| `tools/schedule_sim/README.md` | 用法、指标定义、阈值 |

- **新算法**必须直接 import `omrs.memory_model` 与 `omrs.planner`，不得复制一份。
- **基线**从 v2.16.0 的 `omrs/scheduling.py::transition_review`、`omrs/common.py::calc_sm2_interval` 及到期列表排序（逾期优先 → EF 升序 → 科目轮选 → 取前 N）原样复制，注明来源提交。

### 4.2 合成快照（固定种子，默认 7）

| 项目 | 分布（来自 2026-11-30 实测） |
|---|---|
| 在用题 | 390 道，科目：数学 180、物理 100、化学 57、生物 23、政治 20、历史 5、道法 3、地理 2 |
| 未练新题 | 155 道：数学 71、物理 60、化学 22、生物 2；录入天数 P10/P50/P90 = 5/43/86 |
| 已练题 | 235 道，共约 690 条历史，跨约 95 天；每题由「学生」模型从首练开始模拟 |
| 历史间隔 | 答错后中位 10 天，高分答对后中位 26 天 |
| 首练结果 | 答错 47%（其中 89% 低分）、低分答对 15%、高分答对 38%（其中 6% 为 10 分） |
| 后续结果 | 按学生模型的回忆概率决定对错；答对时 80% 为高分（其中 6% 为 10 分），答错时 89% 为低分 |

### 4.3 场景、学生与指标

- **场景：**每天新录入 3 道（科目按在用题比例），模拟 56 天，从周一开始。
  - `weekend_random`：工作日 10；周末每天 70% 概率练 20–30 题（均匀分布），30% 概率不练。
  - `weekend_busy`：工作日 10，周末 0。
  - `weekend_full`：工作日 10，周末 30。
- **学生模型：**
  - `fit`：参数同 1.5 节；
  - `faster`：稳定度乘以 0.6；
  - `default`：FSRS-5 公开默认参数。
- **每个组合跑 8 个种子，取平均**。指标：
  - `new_share`：每批新题占比；
  - `backlog_left`：初始 155 道 8 周后仍未练；
  - `inflow_unseen`：8 周新录入仍未练；
  - `fresh_wait_p90`：新录入题首练等待天数的 P90；
  - `retained`：模拟结束时全题库学生回忆概率 ≥ 0.7 的题数，未练算不记得；
  - `early_ratio`：练习时学生回忆概率 > 0.95 的比例；
  - `kappa_end`：结束时的 κ；
  - `first_warning_day`：首次出现 `capacity_short` 或 `intake_high` 的日子。

### 4.4 验收阈值

| 组合 | 必须满足 |
|---|---|
| `fit × weekend_random` | `new_share ≥ 0.35`；`backlog_left ≤ 15`；`inflow_unseen ≤ 17`；`fresh_wait_p90 ≤ 3`；`retained ≥ 1.5 ×` 基线；`early_ratio ≤ 0.05` |
| `fit × weekend_busy` | `first_warning_day ≤ 21`；`retained ≥ 1.3 ×` 基线 |
| `fit × weekend_full` | `backlog_left = 0`；`inflow_unseen ≤ 5` |
| `faster × weekend_random` | `0.5 ≤ kappa_end ≤ 0.7`；`retained ≥ 1.3 ×` 基线 |
| `default × weekend_random` | `retained ≥ 1.1 ×` 基线 |

`python3 tools/schedule_sim/simulate.py --check` 逐项输出实际值和是否通过；全部通过时退出码为 0。

### 4.5 真实快照模式（只读，可选）

`--snapshot DIR` 读取 `stats.json` 与 `commits.json`，两者分别是 `/api/stats` 和全量分页 `/api/history?limit=500` 的响应。

- 快照只能来自离线副本上起的隔离实例，见执行说明阶段 5。
- 不得提交入库，用完即删。

## 5. 规划阶段模拟结果（参考，不作验收）

真实数据、工作日 10、周末随机、8 种子：

| 指标 | 现行 | 本方案 |
|---|---|---|
| 每批新题占比 | 7% | 43% |
| 155 道未练题剩余 | 117 | 6.5 |
| 168 道新录入未练 | 148 | 14 |
| 新错题首练等待 P90 | 11 天（仅少数练到） | 约 1–3 天 |
| 全题库记得的题（共 558） | 292 | 534 |
| 过早复习 | 49% | 0% |

- 周末全忙时记得的题为 233 对 382。
- 「忘得更快 40%」学生下为 281 对 447，κ 估得 0.57。
- FSRS 默认参数学生下为 260 对 320。
- 无状态控制器（14 天视野）与逐日平滑相当：目标回忆率日均变化 0.4 个百分点，8 周内最多 2 天的单日变化超过 3 个百分点。
