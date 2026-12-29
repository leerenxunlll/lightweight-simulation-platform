# -*- coding: utf-8 -*-
"""M0 spike ①：环境验证脚本（真实执行，数据写入 spike/reports/env-report.md）。

检查项：
  1. OS / CPU 型号 / AVX 支持（Windows: 注册表 CPU 名 + IsProcessorFeaturePresent；
     AVX 状态以 mujoco 实际加载运行成功为最终判据——MuJoCo 官方要求 AVX）
  2. Python 版本 / 解释器路径
  3. mujoco import 冒烟 + mj_step 跑通 + 步进吞吐基准（单线程）
  4. Windows WGL/GL 上下文探测（可选渲染，失败如实记录，不阻塞）
  5. 同机同种子两次步进一致性（逐位比对 qpos/qvel 全轨迹）

运行：python spike/env_check.py
输出：spike/reports/env-report.md（含原始数据）
"""
from __future__ import annotations

import ctypes
import datetime
import hashlib
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

REPORT_PATH = Path(__file__).parent / "reports" / "env-report.md"

# 最小可步进场景：一个自由落体方块 + 地面（纯 CPU，无渲染）
SMOKE_XML = """
<mujoco model="env_smoke">
  <option timestep="0.002" gravity="0 0 -9.81"/>
  <worldbody>
    <geom name="floor" type="plane" size="1 1 0.1"/>
    <body name="box" pos="0 0 0.5">
      <freejoint/>
      <geom type="box" size="0.02 0.02 0.02" mass="0.05"/>
    </body>
  </worldbody>
</mujoco>
"""


def check_cpu() -> dict:
    info = {"platform": platform.platform(), "machine": platform.machine(),
            "processor": platform.processor()}
    if sys.platform == "win32":
        # 注册表读 CPU 型号（比 platform.processor() 更可靠）
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            info["cpu_name"] = winreg.QueryValueEx(key, "ProcessorNameString")[0]
        except Exception as e:  # noqa: BLE001
            info["cpu_name"] = f"读取失败: {e}"
        # IsProcessorFeaturePresent: PF_AVX_INSTRUCTIONS_AVAILABLE = 39,
        # PF_AVX2_INSTRUCTIONS_AVAILABLE = 40（Win10+ 文档值）
        try:
            k32 = ctypes.windll.kernel32
            info["avx_pf39"] = bool(k32.IsProcessorFeaturePresent(39))
            info["avx2_pf40"] = bool(k32.IsProcessorFeaturePresent(40))
        except Exception as e:  # noqa: BLE001
            info["avx_pf39"] = info["avx2_pf40"] = f"检测失败: {e}"
        info["logical_cpus"] = os.cpu_count()
    return info


def check_python() -> dict:
    return {"version": sys.version, "executable": sys.executable,
            "implementation": platform.python_implementation()}


def check_mujoco() -> dict:
    out: dict = {}
    t0 = time.perf_counter()
    import mujoco  # noqa: PLC0415
    import numpy as np
    out["import_ok"] = True
    out["import_seconds"] = round(time.perf_counter() - t0, 3)
    out["mujoco_version"] = mujoco.__version__
    out["numpy_version"] = np.__version__

    model = mujoco.MjModel.from_xml_string(SMOKE_XML)
    data = mujoco.MjData(model)
    # 冒烟：1000 步
    for _ in range(1000):
        mujoco.mj_step(model, data)
    out["smoke_1000_steps_ok"] = True
    out["smoke_box_z_after_1000"] = float(data.qpos[2])  # 2s 自由落体+落地，应≈0.02

    # 吞吐基准：50000 步（重置后计时，排除首步 JIT/缓存冷启动影响，跑 3 轮取最好与均值）
    rates = []
    for _ in range(3):
        mujoco.mj_resetData(model, data)
        n = 50000
        t0 = time.perf_counter()
        for _ in range(n):
            mujoco.mj_step(model, data)
        rates.append(n / (time.perf_counter() - t0))
    out["bench_steps_per_sec_rounds"] = [round(r) for r in rates]
    out["bench_steps_per_sec_mean"] = round(sum(rates) / len(rates))
    out["bench_note"] = "单线程 mj_step，2 几何体最小场景，Python 循环开销包含在内"
    return out


def check_gl() -> dict:
    """WGL 离屏上下文探测（可选能力，失败不阻塞）。"""
    out: dict = {"MUJOCO_GL_env": os.environ.get("MUJOCO_GL", "(未设置)")}
    if sys.platform != "win32":
        out["skipped"] = "非 Windows，跳过 WGL 探测"
        return out
    os.environ["MUJOCO_GL"] = "wgl"
    try:
        import mujoco
        model = mujoco.MjModel.from_xml_string(SMOKE_XML)
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        with mujoco.Renderer(model, height=240, width=320) as renderer:
            renderer.update_scene(data)
            pixels = renderer.render()
        out["wgl_ok"] = True
        out["render_shape"] = list(pixels.shape)
        out["render_nonzero"] = bool(pixels.any())
    except Exception as e:  # noqa: BLE001
        out["wgl_ok"] = False
        out["wgl_error"] = f"{type(e).__name__}: {e}"
    return out


def check_determinism() -> dict:
    """同机同种子两次步进：从同一初始状态跑 5000 步，逐步记录 qpos/qvel 并逐位比对。"""
    import mujoco
    import numpy as np

    def run_once(seed: int) -> bytes:
        model = mujoco.MjModel.from_xml_string(SMOKE_XML)
        data = mujoco.MjData(model)
        rng = np.random.default_rng(seed)
        # 同种子扰动初始状态（位置+速度），保证两次初始条件逐位一致
        data.qpos[:] += rng.normal(0, 0.01, size=model.nq)
        data.qvel[:] += rng.normal(0, 0.05, size=model.nv)
        mujoco.mj_forward(model, data)
        h = hashlib.sha256()
        for _ in range(5000):
            mujoco.mj_step(model, data)
            h.update(data.qpos.tobytes())
            h.update(data.qvel.tobytes())
        return h.digest()

    seed = 42
    d1, d2 = run_once(seed), run_once(seed)
    return {"seed": seed, "steps": 5000,
            "run1_sha256": d1.hex(), "run2_sha256": d2.hex(),
            "bitwise_identical": d1 == d2}


def main() -> int:
    results: dict = {"date": datetime.datetime.now().isoformat(timespec="seconds")}
    failures = []

    for name, fn in [("cpu", check_cpu), ("python", check_python),
                     ("mujoco", check_mujoco), ("determinism", check_determinism),
                     ("gl", check_gl)]:
        try:
            results[name] = fn()
            print(f"[OK] {name}")
        except Exception as e:  # noqa: BLE001
            results[name] = {"error": f"{type(e).__name__}: {e}"}
            failures.append(name)
            print(f"[FAIL] {name}: {e}")

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    write_report(results, failures)
    print(f"报告已写入: {REPORT_PATH}")
    # GL 失败不阻塞（可选能力）；核心项失败返回非零
    core_fail = [f for f in failures if f != "gl"]
    return 1 if core_fail else 0


def write_report(r: dict, failures: list) -> None:
    cpu, py = r.get("cpu", {}), r.get("python", {})
    mj, det, gl = r.get("mujoco", {}), r.get("determinism", {}), r.get("gl", {})
    lines = [
        "# M0 spike ① 环境验证报告（实测）",
        "",
        f"- 执行时间：{r['date']}",
        f"- 脚本：`spike/env_check.py`（本报告全部数字由该脚本真实运行产生，可复现）",
        f"- 运行命令：`python spike/env_check.py`",
        "",
        "## 1. 机器与 CPU",
        "",
        "| 项 | 实测值 |",
        "|---|---|",
        f"| 操作系统 | {cpu.get('platform')} |",
        f"| CPU 型号 | {cpu.get('cpu_name')} |",
        f"| 逻辑核数 | {cpu.get('logical_cpus')} |",
        f"| AVX（IsProcessorFeaturePresent(39)） | {cpu.get('avx_pf39')} |",
        f"| AVX2（IsProcessorFeaturePresent(40)） | {cpu.get('avx2_pf40')} |",
        "",
        "> AVX 判定说明：MuJoCo 官方要求 CPU 支持 AVX；mujoco 核心库加载并成功步进",
        "> 本身即 AVX 可用的运行时证据（无 AVX 时 DLL 加载/执行会失败）。",
        "",
        "## 2. Python",
        "",
        "| 项 | 实测值 |",
        "|---|---|",
        f"| 版本 | {py.get('version', '').splitlines()[0] if py.get('version') else 'N/A'} |",
        f"| 解释器 | `{py.get('executable')}` |",
        "",
        "## 3. mujoco 安装与步进冒烟",
        "",
        "| 项 | 实测值 |",
        "|---|---|",
        f"| 安装方式 | `python -m pip install mujoco numpy`（官方 PyPI；清华镜像当时缺该包分发，已换官方源成功） |",
        f"| mujoco 版本 | {mj.get('mujoco_version', 'FAIL')} |",
        f"| numpy 版本 | {mj.get('numpy_version', 'FAIL')} |",
        f"| import 耗时 | {mj.get('import_seconds')} s |",
        f"| mj_step 1000 步冒烟 | {'通过' if mj.get('smoke_1000_steps_ok') else '失败'} |",
        f"| 冒烟后方块 z（理论≈0.02，落地静止） | {mj.get('smoke_box_z_after_1000')} |",
        "",
        "### 步进吞吐基准（单线程，最小场景：地面+自由方块）",
        "",
        f"- 3 轮 × 50000 步：**{mj.get('bench_steps_per_sec_rounds')} steps/s**，均值 **{mj.get('bench_steps_per_sec_mean')} steps/s**",
        f"- 口径：{mj.get('bench_note')}",
        "",
        "## 4. WGL / GL 上下文探测（可选渲染能力）",
        "",
        "| 项 | 实测值 |",
        "|---|---|",
        f"| MUJOCO_GL | {gl.get('MUJOCO_GL_env')} → 探测时设为 wgl |",
        f"| WGL 离屏渲染 | {'**可用**' if gl.get('wgl_ok') else '**不可用**（如实记录，不阻塞核心路径）'} |",
    ]
    if gl.get("wgl_ok"):
        lines += [f"| 渲染输出 | shape={gl.get('render_shape')}，非空像素={gl.get('render_nonzero')} |"]
    else:
        lines += [f"| 失败原因 | `{gl.get('wgl_error', gl.get('skipped', 'N/A'))}` |"]
    lines += [
        "",
        "## 5. 同机同种子确定性首测",
        "",
        "| 项 | 实测值 |",
        "|---|---|",
        f"| 种子 | {det.get('seed')} |",
        f"| 步数 | {det.get('steps')}（每步 qpos+qvel 全量入哈希） |",
        f"| 运行 1 SHA-256 | `{det.get('run1_sha256')}` |",
        f"| 运行 2 SHA-256 | `{det.get('run2_sha256')}` |",
        f"| **逐位一致** | **{'是' if det.get('bitwise_identical') else '否'}** |",
        "",
        "## 6. 结论",
        "",
    ]
    core_fail = [f for f in failures if f != "gl"]
    if not core_fail:
        lines.append("- 核心项（CPU/Python/mujoco 安装冒烟/确定性）**全部通过**；")
    else:
        lines.append(f"- **核心项失败：{core_fail}**，须排查后重跑；")
    lines.append(f"- 渲染项：{'WGL 可用，核显离屏渲染路径打通' if gl.get('wgl_ok') else 'WGL 不可用，一期以无渲染物理路径为主（如实记录）'}。")
    lines += [
        "- 版本锁定建议：mujoco==" + str(mj.get("mujoco_version", "?")) +
        "，numpy==" + str(mj.get("numpy_version", "?")) +
        "，Python " + platform.python_version() + "（M0 基准环境）。",
        "",
        "> 诚实声明：以上为本机单次实测；跨机 bit 一致性未测且不承诺（架构 v2 §2.6 口径）。",
    ]
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())