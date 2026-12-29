# M0 Spike：Blockly 嵌入 Demo（积木控制仿真小车）

- 负责人：钱端方（前端）· 任务 #11 · 分支 `dev/qian-duanfang`
- 目的：验证「Blockly 积木 → 生成 Python → 驱动仿真小车」低代码全链路在纯 Windows、无独显环境下可行。

## 运行方式

**方式一（推荐）**：本目录下启动静态服务后浏览器访问 `http://127.0.0.1:8765/`：

```
cd spike/blockly
python -m http.server 8765
```

**方式二**：直接双击 `index.html`（已验证 `file://` 协议下可完整运行，所有资源均为本地相对路径，零外网依赖）。

## Blockly 引入方式（如实记录）

- 版本：**blockly@13.5.1**（npm registry 核实为当前 latest，Apache-2.0 许可）。
- 引入：开发时 unpkg CDN 可达（HTTP 200），但为覆盖竞赛现场无网场景，已将 4 个 UMD 压缩包**下载至 `vendor/` 本地引入**：
  - `blockly_compressed.js`（核心，635KB）
  - `blocks_compressed.js`（标准积木：如果/循环/比较/数字）
  - `python_compressed.js`（Python 代码生成器）
  - `msg/zh-hans.js`（官方简体中文语言包）
- 来源：`https://unpkg.com/blockly@13.5.1/<file>`；版本与许可核实来源：`https://registry.npmjs.org/blockly/latest`。
- v13 API 注意点（实测）：Python 生成器实例挂在 `Blockly.Python`，`Order` 枚举挂在 `window.python.Order`；JSON 批量定义用 `Blockly.common.defineBlocksWithJsonArray`；工作区序列化用 `Blockly.serialization.workspaces`。

## 已实现

1. **4 个自定义积木**（中文标签 + 默认值，块定义即 API 文档）：
   - 设置左轮速度（默认 100 mm/s，范围 ±200）
   - 设置右轮速度（默认 100 mm/s）
   - 读取循迹灰度（返回值积木，0 黑 ~ 255 白，<128 视为黑线）
   - 等待 N 毫秒（默认 500）
   - 另配标准「如果/否则」「重复 N 次」「比较」「数字」积木，可拼出真实循迹逻辑。
2. **积木 ⇄ 代码双轨**：积木任何改动实时生成 Python 展示在右侧代码视图（含 `from lulu_robot import car` 导入声明）；运行时高亮当前执行积木。
3. **2D 小车仿真**：canvas 绘制圆角矩形黑线赛道；差速运动学 `v=(vL+vR)/2, ω=(vR−vL)/轮距`；车头前置 20mm 灰度传感器对赛道离屏画布 3×3 采样；实时显示左右轮速/灰度值/仿真时间/行驶轨迹。
4. **预置示例程序**：重复 60 次「灰度<128 → 双轮 90 直行 100ms；否则 → 左 80 右 20 转弯找线 100ms」，开箱即跑。
5. **交互状态完备**：空闲 / 运行中 / 执行完成 / 已停止 / 执行出错 / 工作区为空 六态徽标；停止按钮可随时中断；复位按钮还原小车；120s 仿真上限防死循环；执行日志逐条滚动。

## 已验证（真实运行结果）

验证环境：Windows + 本机 Edge（playwright-core 1.66.1 无头模式，`--disable-gpu`，即无独显路径），`python -m http.server 8765`。自动化脚本见 `test/verify.js`，截图见 `screenshots/`。

| 检查项 | 结果 |
|---|---|
| 工作区加载预置程序（12 块积木） | PASS |
| 工具箱中文标签 | PASS |
| 生成 Python（含 for/if/全部 4 个 API 调用） | PASS |
| 4 个自定义积木注册 | PASS |
| 灰度采样：线上=17（黑），空白区=255（白） | PASS |
| 点运行后小车真实运动：(120,60) → 3s 后 (268,60) → 6s 完成 (429,32)，轨迹 420 点 | PASS |
| 复位还原起点 | PASS |
| 空工作区提示 | PASS |
| 积木改数值 → 代码视图实时刷新（150 出现在生成代码中） | PASS |
| `file://` 双击直开，零 JS 错误 | PASS |
| 页面 JS 错误 / 控制台报错 | 无 |

生成的 Python 示例（真实输出）：

```python
# 由 Blockly 积木自动生成 —— 噜噜平台机器人 API
from lulu_robot import car

for count in range(60):
  if car.read_gray() < 128:
    car.set_left_speed(90)
    car.set_right_speed(90)
    car.wait_ms(100)
  else:
    car.set_left_speed(80)
    car.set_right_speed(20)
    car.wait_ms(100)
```

## 边界与差异（如实说明）

- **demo 用 JS 执行指令流，不是执行 Python**。`compileOps()` 遍历积木树产出指令序列，与 Python 生成器同源同构（同一份块定义驱动两者），由浏览器内 JS 仿真器解释执行。正式产品按架构 §2.1：生成的 Python 是唯一事实，交平台 Python API 执行；届时删除 JS 解释器即可，Blockly 嵌入与代码生成部分可直接复用。
- 「积木⇄代码」目前为**单向实时**（积木→代码）；代码→积木反向解析（双向互切）不在本 spike 范围，正式产品需另行评估（MakeCode 范式，工作量独立）。
- 循迹示例是开环 bang-bang 演示：能沿直线段行驶并在丢线时转弯找线，但 60 轮后不一定回到起点——本 spike 验证的是**链路通**，不是循迹算法精度。
- 灰度传感器为单点采样（3×3 均值），未模拟真实灰度阵列/噪声；差速模型无打滑/惯性，属 SimpleCore 档 1 口径。
- 未验证项：WebView2 桌面壳内嵌（本 spike 用浏览器等价验证 Web 技术路径）；触屏/高 DPI 适配。

## 目录

```
spike/blockly/
├── index.html          # 单页入口
├── app.js              # 积木定义 + Python 生成器 + 指令编译 + 2D 仿真器 + 执行器
├── vendor/             # Blockly 13.5.1 本地 UMD 包（离线可用）
├── test/verify.js      # playwright-core 自动化验证脚本（8 项检查）
├── screenshots/        # 验证截图（初始 / 运行中 / 完成）
└── README.md
```