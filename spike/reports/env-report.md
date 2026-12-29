# M0 spike ① 环境验证报告（实测）

- 执行时间：2026-12-29T20:56:26
- 脚本：`spike/env_check.py`（本报告全部数字由该脚本真实运行产生，可复现）
- 运行命令：`python spike/env_check.py`

## 1. 机器与 CPU

| 项 | 实测值 |
|---|---|
| 操作系统 | Windows-11-10.0.26300-SP0 |
| CPU 型号 | AMD Ryzen 7 8745HS w/ Radeon 780M Graphics      |
| 逻辑核数 | 16 |
| AVX（IsProcessorFeaturePresent(39)） | True |
| AVX2（IsProcessorFeaturePresent(40)） | True |

> AVX 判定说明：MuJoCo 官方要求 CPU 支持 AVX；mujoco 核心库加载并成功步进
> 本身即 AVX 可用的运行时证据（无 AVX 时 DLL 加载/执行会失败）。

## 2. Python

| 项 | 实测值 |
|---|---|
| 版本 | 3.13.14 (main, Jun 11 2026, 04:04:46) [MSC v.1944 64 bit (AMD64)] |
| 解释器 | `C:\Users\XUN\.workbuddy\binaries\python\versions\3.13.12\python.exe` |

## 3. mujoco 安装与步进冒烟

| 项 | 实测值 |
|---|---|
| 安装方式 | `python -m pip install mujoco numpy`（官方 PyPI；清华镜像当时缺该包分发，已换官方源成功） |
| mujoco 版本 | 4.2.0 |
| numpy 版本 | 2.6.0 |
| import 耗时 | 0.869 s |
| mj_step 1000 步冒烟 | 通过 |
| 冒烟后方块 z（理论≈0.02，落地静止） | 0.019892244579785032 |

### 步进吞吐基准（单线程，最小场景：地面+自由方块）

- 3 轮 × 50000 步：**[165607, 165228, 170393] steps/s**，均值 **167076 steps/s**
- 口径：单线程 mj_step，2 几何体最小场景，Python 循环开销包含在内

## 4. WGL / GL 上下文探测（可选渲染能力）

| 项 | 实测值 |
|---|---|
| MUJOCO_GL | (未设置) → 探测时设为 wgl |
| WGL 离屏渲染 | **可用** |
| 渲染输出 | shape=[240, 320, 3]，非空像素=True |

## 5. 同机同种子确定性首测

| 项 | 实测值 |
|---|---|
| 种子 | 42 |
| 步数 | 5000（每步 qpos+qvel 全量入哈希） |
| 运行 1 SHA-256 | `a7c15190d953bf4437a91c3e36b0a64bd72810a83e630c4a29bf318c5991a7a6` |
| 运行 2 SHA-256 | `a7c15190d953bf4437a91c3e36b0a64bd72810a83e630c4a29bf318c5991a7a6` |
| **逐位一致** | **是** |

## 6. 结论

- 核心项（CPU/Python/mujoco 安装冒烟/确定性）**全部通过**；
- 渲染项：WGL 可用，核显离屏渲染路径打通。
- 版本锁定建议：mujoco==4.2.0，numpy==2.6.0，Python 3.13.14（M0 基准环境）。

> 诚实声明：以上为本机单次实测；跨机 bit 一致性未测且不承诺（架构 v2 §2.6 口径）。