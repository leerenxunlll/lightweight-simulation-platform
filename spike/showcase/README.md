# showcase：三类机器人 3D 可视化仿真 demo（M0 纠偏）

> 背景：李老板纠偏——产品主体是**专业轻量化仿真平台**（代码 API + 3D 可视化 +
> 机械臂/小车/无人机 + 车臂组合），不是儿童低代码平台。本目录用三个可运行
> demo 直观呈现平台核心能力。

## 目录

| demo | 脚本 | 演示内容 | 视频 |
|---|---|---|---|
| ① 机械臂 | `arm_demo.py` | 4 关节臂关节空间运动→抓取桌面物块→搬运放置 | `out/arm_demo.mp4` |
| ② 车臂组合 | `mobile_arm_demo.py` | 差速小车+甲板机械臂**同一 MJCF 单一物理世界**：行驶→驻车→抓取→装车→运输→卸货 | `out/mobile_arm_demo.mp4` |
| ③ 四旋翼 | `quadrotor_demo.py` | 起飞→悬停 5s→矩形航点（绕中央障碍柱）→降落 | `out/quadrotor_demo.mp4` |

> **PRD AC-C6「纯 API 建场景+放机器人」活证据**：三个 demo 的场景
> （场地/机器人/物块/障碍）全部由代码 API（内联 MJCF + `ctrl`）构建驱动，
> 无任何 GUI 参与——这正是 FR-23 场景搭建 API 契约要保障的等价能力。

## 运行

```bash
# 依赖（spike① 锁定组合之外新增视频依赖）
python -m pip install imageio imageio-ffmpeg pillow

# 默认：离屏渲染输出 MP4 到 out/（含阶段字幕，30fps）
python spike/showcase/arm_demo.py
python spike/showcase/mobile_arm_demo.py
python spike/showcase/quadrotor_demo.py

# 交互窗口模式（老板可拖动视角；glfw+PyOpenGL 已装，核显可跑）
python spike/showcase/arm_demo.py --viewer

# 慢动作（仿真时长×2）
python spike/showcase/arm_demo.py --seconds 2
```

## 公共框架 `common.py`

- `PhaseRunner`：阶段脚本推进（`add_lazy` 惰性回调，防脚本构建期状态提前捕获）；
- `OffscreenRecorder`：`mujoco.Renderer` 离屏渲染 + imageio-ffmpeg 写 H.264 MP4，
  编码器不可用时自动降级 GIF（如实打印警告）；帧上叠加仿真时间与阶段名；
- `ViewerSync`：`mujoco.viewer.launch_passive` 实时同步（墙钟节流）。

## 模型边界（诚实声明）

- 三个 demo 的 MJCF 均为**自建简化模型**（内联于脚本），未使用 Menagerie
  厂商资产（UR5e/xArm7/Crazyflie 等），避免网络下载依赖；几何/惯量为演示
  量级，非厂商标定参数。Menagerie 资产收录属 M1 资产库任务。
- 夹爪复用 spike③ 已验证结构（对称 slide + equality 镜像 +
  `noslip_iterations=20` 抗蠕滑），指尖宽度收窄适配 40mm 物块。
- 抓取位姿用解析逆解（平面 2R），非通用 IK；无人机推力为线性简化模型
  （详见各脚本 docstring）。
- 视频为离屏渲染真实物理仿真结果，非动画摆拍；判定数据由运行输出。

## 真实调参记录（工程经验，M1 需固化）

1. **MJCF 默认角度单位是「度」**：不写 `<compiler angle="radian">` 时，
   弧度数值限位（如 `range="-1.6 2.2"`）被解释为 ±1.6°~2.2°，关节直接
   锁死。首版机械臂因此完全不动。
2. **初始姿态必须与首个控制目标一致**：qpos 零位直冲伸展目标会产生暂态
   过冲，实测 t≈0.14s 指尖击飞物块。解法：初始 qpos 置为收拢 HOME 姿态。
3. **阶段回调必须惰性创建**：脚本构建期提前创建全部插值回调会捕获同一
   起点，执行时目标跳变引发甩击（`PhaseRunner.add_lazy` 由此而来）。
4. **装配紧邻刚体需 contact exclude**（fore↔夹爪、base↔turret），
   否则持续自碰撞约束锁死关节。
5. **高基座+高桌布局**避免大臂/肘扫掠与桌沿碰撞（低肩位方案实测卡死）。
6. **车臂：四点支撑超静定**——万向球与轮同高时球承担 ~87% 车重、轮法向力
   仅 ~5N，驱动永远打滑（实测车速 0.02m/s）；万向球缩短 5mm 让轮承重后
   车速 0.33m/s。
7. **车臂：固定时长行驶开环不可靠**（实测差 0.2m 不到位）→ 收敛式
   turn_until/drive_until（到容差自动驻车），速度随航向误差 cos²(err)
   平滑衰减防 0/1 切换振荡。
8. **车臂：甲板臂必须高立柱基座**——低肩位(0.14)下探甲板时肘→腕连线
   几何上必穿甲板盒；抬肩到 0.30 后全路径 FK 扫掠 0 侵入。且高立柱与
   大臂根部恒重叠，必须 `contact exclude arm_base↔upper`，否则 ~40kN
   接触法向力摩擦锁死 yaw 轴（实测 efc force≈42000，臂完全不动）。
9. **车臂：IK 需限位感知肘分支选择**——近距离高目标（甲板货位）elbow-up
   分支肩角 ≈-2.09 超限位 -1.6，clamp 后姿态崩坏夹空；双分支计算+限位
   校验+wrist ±2π 归一化后全部关键目标 FK 误差 0.0mm。肘限位 ±2.6 对
   x=0.13 货位无解，放宽到 ±2.75（同步 actuator ctrlrange）。
10. **车臂：运输蠕滑需货位挡沿**——加减速蠕滑实测把物块推出甲板 6cm
    掉落；货位加三面挡沿（前方+左右，高 15mm，后方开口供夹爪进出）后
    运输全程货物稳定。注意行驶限速调低（0.65→0.35m/s）会使阶段时长
    上限不够、驻车不到位——收敛控制的阶段上限必须与限速匹配。
11. **四旋翼：混控/姿态符号约定必须数值实证**——用 `qfrc_actuator`
    逐电机单位激励实测混控矩阵（tau_x=+Σy·F, tau_y=-Σx·F）；姿态映射
    roll_d=-ay·m/T、pitch_d=+ax·m/T（yaw 系小角度）。符号错一处即翻机
    （实测偏航 40m+/s 发散或原地翻转），修正后悬停偏差 2.5cm。

## 实测记录（真实运行数据）

| demo | 判定 | 数据 | 视频 |
|---|---|---|---|
| ① 机械臂 | 通过 | 放置误差 **9.5mm**（目标 0.45,-0.20），落台通过；仿真 19.4s | 960×544 H.264，570 帧 |
| ② 车臂组合 | 通过 | 卸货误差 **2.0mm**（目标 2.6,-0.5），落地通过；仿真 81.6s，连续两次运行结果一致 | 960×544 H.264，2400 帧 |
| ③ 四旋翼 | 通过 | 悬停 5s 最大高度偏差 **2.50cm**（AC-H1 建议 ±5cm）；4 航点到点误差 ~1cm；落坪通过；仿真 41.6s | 960×544 H.264，1223 帧 |

测试环境：Windows / Python 3.13 / MuJoCo 4.2.0 / numpy 2.6.0（spike① 锁定
组合），核显离屏渲染。视频内容经帧间差统计验证为真实连续运动（非静帧）。
运行命令与完整 stdout 见各脚本；判定逻辑内置于脚本（未通过时退出码 1）。
