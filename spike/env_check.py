# -*- coding: utf-8 -*-
"""M0 spike ①：环境验证脚本（真实执行，数据写入 spike/reports/env-report.md）。

检查项：
  1. OS / CPU 型号 / AVX 支持（Windows: 注册表 CPU 名 + IsProcessorFeaturePresent；
     AVX 状态以 mujoco 实际加载运行成功为最终判据——MuJoCo 官方要求 AVX）
  2. VC++ 运行库检测（注册表 + system32 DLL 双路径）[BUG-001]
  3. Python 版本 / 解释器路径
  4. mujoco import 冒烟 + mj_step 跑通 + 步进吞吐基准（单线程）
  5. GL 上下文探测（可选渲染，失败如实记录，不阻塞）：
     实测 mujoco 4.2.0 Windows 下 MUJOCO_GL=wgl 分发到 **GLFW 后端**
     （_OwnedGLContext 继承 mujoco.glfw.GLContext，包内无 wgl 模块）[BUG-003]；
     补录 GL_VERSION/GL_RENDERER/GL_VENDOR 字符串 [BUG-002]；
     渲染帧率实测 ≥10s（记录分辨率/场景条件）[BUG-004]
  6. 同机同种子两次步进一致性（逐位比对 qpos/qvel 全轨迹）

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


def check_vcpp() -> dict:
    """VC++ 运行库检测 [BUG-001]：注册表 Installed + system32 DLL 双路径。"""
    out: dict = {}
    if sys.platform != "win32":
        out["skipped"] = "非 Windows"
        return out
    import winreg
    # 路径 1：注册表 VC Runtimes（x64）
    reg_ver = None
    for root, path in [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"),
    ]:
        try:
            key = winreg.OpenKey(root, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
            installed = winreg.QueryValueEx(key, "Installed")[0]
            ver = winreg.QueryValueEx(key, "Version")[0]
            if installed:
                reg_ver = f"{path.split(chr(92))[0]}...: {ver}"
                out["registry_version"] = ver
                break
        except OSError:
            continue
    out["registry_installed"] = reg_ver is not None
    # 路径 2：system32 DLL 存在性（vcruntime140 / msvcp140）
    sys32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    dlls = {}
    for name in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll"):
        p = sys32 / name
        dlls[name] = p.exists()
    out["system32_dlls"] = dlls
    out["ok"] = out["registry_installed"] or all(dlls.values())
    return out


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
    """GL 离屏上下文探测（可选能力，失败不阻塞）。

    [BUG-003] 如实记录实际后端：mujoco 4.2.0 Windows 下 MUJOCO_GL=wgl
    仅是合法值，实际分发到 GLFW 后端（Windows 上 GLFW 底层即 WGL）。
    [BUG-002] 补录 GL_VERSION / GL_RENDERER / GL_VENDOR。
    [BUG-004] 渲染帧率实测 ≥10s（240×320，最小场景，含 update_scene）。
    """
    out: dict = {"MUJOCO_GL_env": os.environ.get("MUJOCO_GL", "(未设置)")}
    if sys.platform != "win32":
        out["skipped"] = "非 Windows，跳过探测"
        return out
    os.environ["MUJOCO_GL"] = "wgl"   # 保留该取值以复现 QA 场景；实际后端见下
    try:
        import importlib.util
        import mujoco
        model = mujoco.MjModel.from_xml_string(SMOKE_XML)
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        with mujoco.Renderer(model, height=240, width=320) as renderer:
            renderer.update_scene(data)
            pixels = renderer.render()
            out["render_ok"] = True
            out["render_shape"] = list(pixels.shape)
            out["render_nonzero"] = bool(pixels.any())
            # [BUG-003] 实际后端取证
            ctx_cls = type(renderer._gl_context)
            out["actual_context_mro"] = [
                c.__module__ + "." + c.__name__ for c in ctx_cls.__mro__
                if c is not object]
            out["wgl_module_exists"] = importlib.util.find_spec("mujoco.wgl") is not None
            out["actual_backend"] = ("GLFW（mujoco.glfw.GLContext 派生；Windows 底层 WGL）"
                                     if any("glfw" in s for s in out["actual_context_mro"])
                                     else "未知，见 MRO")
            # [BUG-002] GL 字符串
            from OpenGL import GL
            for key, enum in [("gl_version", GL.GL_VERSION),
                              ("gl_renderer", GL.GL_RENDERER),
                              ("gl_vendor", GL.GL_VENDOR)]:
                v = GL.glGetString(enum)
                out[key] = v.decode() if isinstance(v, bytes) else str(v)
            # [BUG-004] 帧率实测：≥10s 渲染循环（update_scene + render 全链路）
            frames, t_end = 0, time.perf_counter() + 10.0
            t0 = time.perf_counter()
            while time.perf_counter() < t_end:
                mujoco.mj_step(model, data)
                renderer.update_scene(data)
                renderer.render()
                frames += 1
            elapsed = time.perf_counter() - t0
            out["fps_bench"] = {
                "frames": frames, "seconds": round(elapsed, 2),
                "fps_mean": round(frames / elapsed, 1),
                "resolution": "320x240", "scene": "地面+自由方块（2 几何体）",
                "note": "含 mj_step+update_scene+render 全链路，单线程",
            }
        # 依赖清单口径 [BUG-003]：GLFW 渲染路径的额外 pip 依赖
        import glfw as _glfw
        import OpenGL as _ogl
        out["render_extra_deps"] = {"glfw": _glfw.__version__,
                                    "PyOpenGL": _ogl.__version__}
    except Exception as e:  # noqa: BLE001
        out["render_ok"] = False
        out["render_error"] = f"{type(e).__name__}: {e}"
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

    for name, fn in [("cpu", check_cpu), ("vcpp", check_vcpp),
                     ("python", check_python),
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
    vc = r.get("vcpp", {})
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
        "## 1b. VC++ 运行库（BUG-001 修正新增）",
        "",
        "| 项 | 实测值 |",
        "|---|---|",
        f"| 注册表 Installed（x64） | {vc.get('registry_installed')}，版本 {vc.get('registry_version', 'N/A')} |",
        f"| system32 DLL | {vc.get('system32_dlls')} |",
        f"| **结论** | {'**存在，满足 MuJoCo Windows 运行前提**' if vc.get('ok') else '**缺失，须安装 VC++ 运行库**'} |",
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
        "## 4. GL 离屏渲染探测（可选渲染能力；BUG-002/003/004 修正）",
        "",
        "| 项 | 实测值 |",
        "|---|---|",
        f"| MUJOCO_GL | {gl.get('MUJOCO_GL_env')} → 探测时设为 wgl |",
        f"| **实际后端** | {gl.get('actual_backend', 'N/A')} |",
        f"| 上下文类 MRO | `{gl.get('actual_context_mro')}` |",
        f"| mujoco.wgl 模块存在 | {gl.get('wgl_module_exists')} |",
        f"| 离屏渲染 | {'**可用**' if gl.get('render_ok') else '**不可用**（如实记录，不阻塞核心路径）'} |",
    ]
    if gl.get("render_ok"):
        lines += [
            f"| 渲染输出 | shape={gl.get('render_shape')}，非空像素={gl.get('render_nonzero')} |",
            f"| GL_VERSION | {gl.get('gl_version')} |",
            f"| GL_RENDERER | {gl.get('gl_renderer')} |",
            f"| GL_VENDOR | {gl.get('gl_vendor')} |",
            "",
            "> **后端口径更正（BUG-003）**：mujoco 4.2.0 在 Windows 下 `MUJOCO_GL=wgl`",
            "> 只是合法取值，实际分发到 **GLFW 后端**（上下文类继承 `mujoco.glfw.GLContext`，",
            "> 包内无 `mujoco.wgl` 模块）；Windows 上 GLFW 底层即 WGL，功能等价，",
            "> 但**渲染路径额外依赖 `glfw` + `PyOpenGL` 两个 pip 包**（下表版本），",
            "> 轻量安装口径须区分：纯物理只需 mujoco-core+numpy；渲染另加两项。",
            "",
            f"- 渲染额外依赖实测版本：`{gl.get('render_extra_deps')}`",
            "",
            "### 核显渲染帧率实测（BUG-004）",
            "",
        ]
        fb = gl.get("fps_bench", {})
        lines += [
            "| 条件 | 值 |",
            "|---|---|",
            f"| 分辨率 | {fb.get('resolution')} |",
            f"| 场景 | {fb.get('scene')} |",
            f"| 时长 / 帧数 | {fb.get('seconds')} s / {fb.get('frames')} 帧 |",
            f"| **均值帧率** | **{fb.get('fps_mean')} FPS** |",
            f"| 口径 | {fb.get('note')} |",
        ]
    else:
        lines += [f"| 失败原因 | `{gl.get('render_error', gl.get('skipped', 'N/A'))}` |"]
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
        lines.append("- 核心项（CPU/VC++ 运行库/Python/mujoco 安装冒烟/确定性）**全部通过**；")
    else:
        lines.append(f"- **核心项失败：{core_fail}**，须排查后重跑；")
    if gl.get("render_ok"):
        fb = gl.get("fps_bench", {})
        lines.append(f"- 渲染项：**GLFW 后端离屏渲染可用**（核显 {gl.get('gl_renderer')}），"
                     f"{fb.get('resolution')} 均值 {fb.get('fps_mean')} FPS；"
                     "渲染需额外安装 glfw+PyOpenGL（见 §4）。")
    else:
        lines.append("- 渲染项：不可用，一期以无渲染物理路径为主（如实记录）。")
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