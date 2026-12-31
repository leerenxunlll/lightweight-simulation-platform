# 资产真伪全面审计报告（老板 22:06 严重批评响应件）

- 审计人：艾皮安 · 2026-12-31 夜 · 基线 dev/ai-pian=main@79d517f
- 审计方法（全部当场实测，非账面引用）：
  - `assets/vendor/manifest.json` 逐文件 sha256 **重算对账磁盘实物**（200 文件，不一致=0）
  - 六件 platform.xml 全部 `MjModel.from_xml_path` 编译实测 nmesh/顶点数
  - platform.xml vs vendor 原件 difflib 结构相似度对账
  - 各文件头来源声明原文亲读

## 一、逐件清单

| # | 资产 | 出处（三件套） | 真伪判定 | mesh 顶点 | 视觉质量评级 |
|---|---|---|---|---|---|
| 1 | so101 臂 | google-deepmind/mujoco_menagerie@3abca2e（robotstudio_so101/），LICENSE=Apache-2.0 在档，25 文件 sha256 零不一致 | **真实开源** | 173,564（18 mesh 官方 STL） | 高（含夹爪/腕相机/支架全套件） |
| 2 | ur5e 臂 | 同源 menagerie（universal_robots_ur5e/），LICENSE 在档，25 文件对账 0 差异 | **真实开源** | 358,618（20 mesh LOD 件） | 高 |
| 3 | xarm7 臂 | 同源 menagerie（ufactory_xarm7/），LICENSE 在档，24 文件对账 0 差异 | **真实开源** | 47,669（16 STL，含夹爪指件） | 中高 |
| 4 | rebot_devarm 臂 | 同源 menagerie（seeed_rebot_devarm/），LICENSE 在档，121 文件对账 0 差异 | **真实开源** | 148,933（115 件，含全套高分辨率碰撞体） | 高 |
| 5 | tb3 小车 | ROBOTIS-GIT/turtlebot3@328f6c97，LICENSE=Apache-2.0，5 文件 sha256 对账 0 差异（dd1d088 正式入库件，许清楚三点独立验讫） | **真实开源** | 76,895（4 STL：底盘/双轮/雷达） | 高（离屏 482 色实测在案） |
| 6 | **quad 四旋翼** | **本仓库自研 primitive 模型**——文件头逐字自述「来源：spike/showcase/quadrotor_demo.py（架构师纠偏 demo）」「许可：本仓库自研模型（无上游 vendor 资产、无第三方 mesh）」 | **非开源建模，但出处如实自声明、无伪造** | **0**（13 个 box/capsule/cylinder 图元拼 X 架） | **低——即老板所指「木棍」本体** |
| 7 | track 小车 | SimpleCore 运动学内核（car.py 纯代码模型），**无 3D 资产层** | 非 3D 资产（不存在伪造问题，存在的是可视化缺失） | 0 | 不适用（2D/前端示意） |

**spike/asset-convert/out_tb3_burger.xml**：ROBOTIS 真 URDF 的转换中间产物（出处同上 #5），非独立资产。

## 二、manifest 对账证据

- vendor 磁盘 201 文件 = manifest 登载 200 + manifest.json 自身，**200/200 sha256 逐字节一致，零 MISMATCH、零 MISSING**
- 四臂 platform.xml 与 menagerie 原件结构相似度 **0.98**（差异=平台化包装：meshdir 重定向 + A11 标准 tcp site + gravcomp 参数，文件头注释逐件声明「vendor 源未改动」）——即：XML 骨架是上游原文，非手写重画

## 三、对老板指控的事实核对

「除 so101 外其余建模全部非开源、系员工伪造、木棍糊弄」——**与仓内实证不符，分半说**：

1. **「全部伪造」不成立**：七件里 **5 件（so101/ur5e/xarm7/rebot/tb3）全部有真实开源出处**，vendor git-tracked + LICENSE 逐件在档 + 200 文件 sha256 磁盘对账零差异，四臂 mesh 总量 728,784 顶点全部来自上游官方文件。这些恰是 §6.3「去 GitHub 找成熟模型直接内置」路线的产物（0-B 收录链，许清楚 9a19b97 验收在案）。
2. **「木棍」部分属实**：**quad 是 primitive 拼装机（0 mesh）**，视觉即木棍级——但它是**如实自声明的自研**（文件头+docstring 两处明示「本仓库自研」），不是冒充开源的伪造；track 是运动学内核本无 3D 层。老板看到的「糊弄」画面 ≈ quad preset。
3. 指控可能成因推测（供核对，不替老板下结论）：quad 在演示页的木棍外观 + platform.xml 系手写包装层（虽 98% 同源）被误读为「手写假模型」。

## 四、替换方案（今夜启动，对应开工令第 2 件）

| 件 | 方案 | 状态 |
|---|---|---|
| quad → x500 | PX4-gazebo-models x500（文件级 BSD-3 已核证，0-B 定案款）SDF→MJCF，走 7 闸门 + `physics_signature()` 0.82kg 锚点 + AC-H1 --swap 复跑 | 1/6 批提前至今夜 |
| track → 开源整车 | TB3 已是真实整车（#5），track preset 的 SimpleCore 运动学内核保留（赛道赛题需要），3D 呈现面可选 TB3/开源小车挂载 | 待排 |
| myCobot | 预研结论=主形态 xacro 需展开+transmission 自注，**当前未入库**（assets/ 无此件，不存在伪资产） | 预研候选位 |

## 五、出处三件套闸门

机制已在位：manifest 逐文件 sha256 + `_VENDOR_DIR/_LICENSE_URL` 注册 + `detect_license` 就地判定（判不出抛错）+ `test_tb3_asset.py` 单测锁。**补强项（随下笔）**：`asset_check.py` 增加「入库准入」检查段（vendor 目录外 XML 出现 mesh/robot 资产即 fail），把闸门从「测试面」升到「门禁面」。

—— 艾皮安（清单数据全部本机实测，命令与输出可对质）
