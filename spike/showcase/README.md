# showcase：三类机器人 3D 可视化仿真 demo（M0 纠偏）

> 背景：李老板纠偏——产品主体是**专业轻量化仿真平台**（代码 API + 3D 可视化 +
> 机械臂/小车/无人机 + 车臂组合），不是儿童低代码平台。本目录用三个可运行
> demo 直观呈现平台核心能力。

## 目录

| demo | 脚本 | 演示内容 | 视频 |
|---|---|---|---|
| ① 机械臂 | `arm_demo.py` | 4 关节臂关节空间运动→抓取桌面物块→搬运放置 | `out/arm_demo.mp4` |
| ② 车臂组合 | `mobile_arm_demo.py` | 差速小车+甲板机械臂**同一 MJCF 单一物理世界**：行驶→驻车→抓取→装车→运输→卸货 | `out/mobile_arm_demo.mp4` |
| ③ 四旋翼 | `quadrotor_demo.py` | 起飞→悬停 5s→矩形航点→绕障→降落 | `out/quadrotor_demo.mp4` |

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

## 实测记录

见各 demo 运行 stdout 与 `out/` 视频；提交信息含判定数据。
