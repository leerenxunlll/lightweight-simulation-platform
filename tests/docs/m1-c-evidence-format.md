# C 组复测证据格式约定（QA-M1-C-EVIDENCE-001 v1.0）

- **用途**：约定 yan-api（复测执行/运动员）提交给严过关（裁决审计/裁判）的 C 组证据目录结构，
  使 `tests/m1/qa_m1_c_retest.py --audit <证据目录>` 能机器审计、`--rerun` 能独立重跑。
- **依据**：QA-M1-LIB-001 v1.6 C 组；契约 §2c；「验证打到最终载体」（读落盘 JSON/文件，不认 stdout/退出码）。
- **时点**：b5/b2–b7 修复交付后复测即用；本格式不替代判据，只约定「证据放在哪、字段叫什么」。
- **日期**：2026-12-30 · 严过关（测试与交付部）

## 1. 目录结构（一条用例一子目录）

```
<证据目录>/
  C-01/
    manifest.json          # 必备字段见 §2（字段=文件名 或 断言值）
    result_<任意名>.json   # manifest.result_json 指向它；必须含 commit_sha/env/criteria 三字段
    <原始数据文件>.json/.csv  # 轨迹/接触枚举/事件流等，manifest 里按字段名指向
  C-02/ ...
  C-03/ ...
  C-04/ ...
  C-05/ ...
  C-07/ ...
```

- 文件类字段的值必须是**相对该用例子目录**的路径字符串，且文件真实存在（审计会 `os.path.isfile`）。
- 证据目录不存在 → 审计记「待验证（受阻）」；目录存在但缺 manifest → 「不通过（证据不完整，退回补证）」。

## 2. 每条必备字段（审计工具 REQUIRED_EVIDENCE，字段名逐字见下）

| 用例 | manifest 必备字段 | 字段类型/断言 |
|---|---|---|
| C-01（B6） | `result_json`、`cube_distance_or_warning`、`commit_sha` | 文件/文件/sha |
| C-02（B7） | `result_json`、`palm_steady_error_mm`、`load_case_kp300_1200_60g`、`commit_sha` | 文件/数值/工况标签/sha |
| C-03（B7 负向） | `result_json`、`negative_rejected_or_recompiled`、`qfrc_gravcomp_physical_check`、`commit_sha` | 文件/True/True/sha |
| C-04（B8） | `result_json`、`contact_enumeration_file`、`commit_sha` | 文件/文件/sha |
| C-05（B11） | `result_json`、`solver_warning_events_file`、`clean_control_zero_warnings`、`commit_sha` | 文件/文件/数值==0/sha |
| C-07（B11 扩展/API-021a） | `result_json`、`solver_warning_events_file`、`dual_value_fields`、`t3_pass_full_zero_warnings`、`commit_sha` | 文件/文件/非空结构/数值==0/sha |

字段语义与类型（与 `qa_m1_c_retest.py` FIELD_KIND 一致）：
- **file**：相对路径字符串，审计断言文件存在；指向不存在的文件 = FAIL（「manifest 写了≠证据在」）。
- **number**：int/float（拒 bool、拒字符串——「很小」这类文字不算数）。
- **count0**：数值且 ==0（对照组零告警计数，给 1 即不合格）。
- **sha**：7–40 位小写 hex；且必须与 `result_json` 里的 `commit_sha` **互为前缀一致**（占位串如 "deadbeef" 会被一致性核对拒收）。
- **bool_true**：显式 `true`（负向被拒绝/物理量核查通过；须由 result_json 数据支撑，不是嘴上说 true）。
- **struct**：非空 dict/list（C-07 的双值字段：越界物理量实测值 + threshold 阈值，可程序化读取）。
- **tag**（`load_case_kp300_1200_60g`）：非空字符串，须含 `kp` 且含 `60g` 或 `0.06`（例：`kp300-1200 带载60g`）。

## 3. `result_json` 内容级必备三字段

审计会加载 manifest 指向的 result_json 并断言三字段非空：
- `commit_sha`：被测提交 SHA（与 manifest.commit_sha 一致）；
- `env`：环境指纹（os/python/cpu + numpy/mujoco 版本）；
- `criteria`：判据版本（如 `QA-M1-LIB-001 v1.6`）。

## 4. 原始数据文件（file 类字段）范例

- `cube_distance_or_warning`（C-01）：落盘的 cube 终态位置 + 距抓取点距离（或 solver_warning 事件）；**不只写退出码**。
- `contact_enumeration_file`（C-04）：reset("home") 后 `d.contact` 枚举（pair body 名 + dist），断言无 dist<0 的臂↔桌对。
- `solver_warning_events_file`（C-05/C-07）：events 通道导出的告警事件 JSON 数组，每项含 kind 与 payload；
  C-07 的 payload 须含 `threshold`（艾皮安会签承诺），可程序化读取 `measured`+`threshold` 双值。

## 5. 命令

```bash
# 证据审计（严过关侧）：读目录结构 + 字段内容级断言
python tests/m1/qa_m1_c_retest.py --audit <证据目录>

# 抽查独立重跑（严过关侧，至少抽 1 条）：不看 yan-api stdout，自己跑判据断言
python tests/m1/qa_m1_c_retest.py --rerun C-0x
```

## 6. 审计工具自身的校准（测试代码也要被测试）

`tests/m1/qa_m1_c_retest_selftest.py` 9 例（T1 正向全过 / T2 架构师对抗原例文件不存在必 FAIL /
T3 缺三字段必 FAIL / T4 占位 sha 必 FAIL / T5 数值字段给字符串必 FAIL / T8 对照组告警=1 必 FAIL /
T6 空证据目录=不通过 / T6b 目录不存在=待验证 / T7 对抗场景整体≠通过）。改工具必跑该自校准集。
