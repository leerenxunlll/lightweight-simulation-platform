# SimpleCore 最小原型 + 循迹 demo（M0 spike②）

自研轻量内核的种子：纯 Python + numpy，固定步长确定性仿真。**这是 M0 spike，不是产品内核**；代码结构按架构 v2 的 L1/L2 边界预留长大空间。

## 能力边界（诚实声明，务必读）

| 有 | 无（不做，抓取任务请走 MuJoCoCore） |
|---|---|
| 差速小车运动学（左右轮速→位姿精确弧线积分） | **接触动力学 / 碰撞响应**（contact_dynamics=False） |
| 电机一阶惯性（tau 可配，0=纯运动学） | 轮胎滑移 / 悬挂 / 阿克曼（M1+） |
| 重力（FreeBody 垂直落体，落地即停无反弹） | 关节动力学 / 闭链 / 柔体 |
| 平面摩擦减速（无指令轮速指数衰减，简化模型非库仑摩擦锥） | 反弹 / 堆叠 / 摩擦锥静摩擦保持 |
| 场地边界越界标记（判罚交任务层） | 射线求交 / RGB 渲染（接口已留，M1+） |
| 灰度传感器 = 地面图案函数采样（不依赖渲染） | |

能力声明是显式的：`simplecore.CAPABILITIES`（`interfaces.py`），未来 L2 任务路由据此自动切换后端，缺能力**显式提示而非静默给假结果**。

## 目录结构

```
simplecore/
  __init__.py       导出面
  interfaces.py     扩展点接口形状（JointNode 关节树 / MountPoint 挂载点 / Capabilities）
                    ——M0 只定义形状，attach/add_child 抛 NotImplementedError
  world.py          World：固定步长调度 + 重力 + 平面摩擦 + 边界
  car.py            DiffDriveCar：差速运动学 + 一阶电机惯性
  track.py          Track：圆角矩形赛道（2m 直线 + R0.5m 弯道，25mm 黑线），
                    解析中心线距离 / 灰度采样 / 弧长进度（圈数判定用）
  sensor.py         GraySensorArray：5 路灰度排，可选高斯噪声（种子可复现）
demo_line_follow.py P 控制循迹 demo（100Hz 控制 / 200Hz 物理）
out/                trajectory.csv（轨迹+传感器数据）+ demo_run.log（真实运行输出）
```

## 运行

```bash
python spike/simplecore/demo_line_follow.py                    # 默认 seed=42 无噪声
python spike/simplecore/demo_line_follow.py --noise 0.05 --seed 7   # 带传感器噪声工况
```

依赖：numpy（见 spike/requirements.txt）。demo 自带同种子复跑哈希比对，退出码 0=PASS。

## 实测结果（2026-12-29，Windows 11 / Python 3.13.14 / numpy 2.6.0，Ryzen 7 8745HS）

| 工况 | 完赛 | 完成时间 | 圈长 | 均速 | 最大离线偏差 | 丢线帧 | 出界 | 同种子两次 SHA-256 |
|---|---|---|---|---|---|---|---|---|
| seed=42, 无噪声 | ✅ | **16.49 s** | 7.1416 m | 0.433 m/s | 6.76 mm | 0 | 否 | **逐位一致** |
| seed=7, 噪声 σ=0.05 | ✅ | 17.45 s | 7.1416 m | 0.409 m/s | 9.92 mm | 0 | 否 | **逐位一致** |

- 圈长解析值 2×2 + 2π×0.5 = 7.1416 m，与轨迹弧长进度判定吻合。
- 最大离线偏差 6.76mm < 半线宽 12.5mm：全程传感器排压线，P 控制稳定。
- 仿真 3298 物理步墙钟仅 0.26s（实时倍率 ≈63×，纯 Python 已远超实时，M0 无性能顾虑）。
- 无噪声工况轨迹哈希：`a070f2fd2b6b7ecc9bd99b0172548ceeceeb41b4d69d051895adddd69fc0ff0d`（前 8 列物理状态口径）。

### 开发中真实踩坑记录（诚实）

首版确定性比对 FAIL：原因是复跑用了 `record=False`（无轨迹行→空哈希），属**比对口径 bug 而非内核不确定性**；修正为两次同口径 record=True 后逐位一致。内核本身自首版起即确定性（固定 dt、无随机源、噪声走独立种子 rng）。

## 给 M1 的长大路径（接口已留形状）

1. `JointNode` 关节树 → 臂类资产运动学（正运动学先行，动力学不做）。
2. `MountPoint` 挂载点 → 车+臂装配、夹爪/相机换装（attach/detach）。
3. `World.step` 已是统一调度点 → L2 步进调度/快照录制在此挂钩。
4. `Capabilities` → L2 任务路由：requires contact_dynamics 的任务自动切 MuJoCoCore。
5. 传感器读接口无副作用 → 传感器总线直接封装 `GraySensorArray.read`。
6. 对 Blockly（钱端方 #11）：`car.set_wheel_speeds(wl, wr)` + `sensors.read(...)` 即积木「设置左/右轮速度」「读取灰度」的映射目标。

## 已知局限（不掩盖）

- 丢线策略 = 保持直行（M0 简单策略），大偏差丢线会冲出；M1 加丢线搜索。
- 弯道内切：P 控制稳态偏差存在（最大 6.76mm），未加前馈/PI——demo 目的是验证内核可跑通，不是最优控制器。
- FreeBody 落地即停无反弹；无物体间碰撞。这些都在能力声明里写死，不会静默给假结果。