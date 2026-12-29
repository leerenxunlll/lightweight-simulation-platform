# -*- coding: utf-8 -*-
"""QA 独立交叉验证脚本（SPK-ENV 组）——不依赖研发 env_check.py 的任何函数。

覆盖：
  A. VC++ 运行库存在性（SPK-ENV-03：研发脚本缺失项，QA 独立取证）
  B. AVX 交叉验证（SPK-ENV-02：第二条检测路径 + mujoco 运行时证据）
  C. GL 版本/渲染器字符串（SPK-ENV-04：研发报告缺失字段，QA 独立取证）
  D. mujoco 独立冒烟（SPK-ENV-05：QA 自建场景 + 解析解对标自由落体）
  E. 跨进程确定性（SPK-ENV-08：独立进程两次运行轨迹哈希比对）

运行：python tests/spike/env_independent_check.py
输出：stdout JSON + tests/spike/env_run/independent-check.json
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

OUT_PATH = Path(__file__).parent / "env_run" / "independent-check.json"

QA_XML = """
<mujoco model="qa_freefall">
  <option timestep="0.001" gravity="0 0 -9.81"/>
  <worldbody>
    <body name="ball" pos="0 0 1.0">
      <freejoint/>
      <geom type="sphere" size="0.01" mass="0.1" contype="0" conaffinity="0"/>
    </body>
  </worldbody>
</mujoco>
"""


def a_vcpp_runtime() -> dict:
    """VC++ 运行库检测：注册表 Installed 键 + 系统目录 DLL 双路径。"""
    out = {}
    try:
        import winreg
        found = []
        for root, path in [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"),
        ]:
            try:
                key = winreg.OpenKey(root, path)
                installed = winreg.QueryValueEx(key, "Installed")[0]
                version = winreg.QueryValueEx(key, "Version")[0]
                found.append({"path": path, "Installed": int(installed), "Version": version})
            except FileNotFoundError:
                continue
        out["registry"] = found
    except Exception as e:
        out["registry_error"] = str(e)
    sysdir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    out["dlls"] = {name: (sysdir / name).exists()
                   for name in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll")}
    out["conclusion_present"] = bool(out.get("registry")) and all(out["dlls"].values())
    return out


def b_avx_cross() -> dict:
    """AVX 第二条路径：CPU 型号（规格查证由报告人工附）+ PF39/40 + mujoco 运行时证据。"""
    out = {}
    import winreg
    key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                         r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
    out["cpu_name"] = winreg.QueryValueEx(key, "ProcessorNameString")[0]
    k32 = ctypes.windll.kernel32
    out["pf39_avx"] = bool(k32.IsProcessorFeaturePresent(39))
    out["pf40_avx2"] = bool(k32.IsProcessorFeaturePresent(40))
    # 运行时证据：mujoco DLL 加载 + 步进成功（无 AVX 会失败）
    import mujoco
    m = mujoco.MjModel.from_xml_string(QA_XML)
    d = mujoco.MjData(m)
    mujoco.mj_step(m, d)
    out["mujoco_runtime_ok"] = True
    return out


def c_gl_strings() -> dict:
    """当前 GL 上下文取 GL_VERSION / GL_RENDERER / GL_VENDOR（opengl32.glGetString）。

    同时取证实际 GL 后端实现模块（mujoco 4.2.0 Windows 下 MUJOCO_GL=wgl 的
    真实分发行为，见 rendering/classic/gl_context.py 源码）。
    """
    out = {}
    os.environ["MUJOCO_GL"] = "wgl"
    import mujoco
    import mujoco.gl_context as glc
    out["actual_backend_impl"] = glc.GLContext.__module__  # 实测=mujoco.glfw（非独立 wgl 模块）
    out["wgl_module_exists"] = (Path(mujoco.__file__).parent / "wgl").exists()
    m = mujoco.MjModel.from_xml_string(QA_XML)
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    with mujoco.Renderer(m, height=240, width=320) as r:
        r.update_scene(d)
        px = r.render()
        r._gl_context.make_current()  # noqa: SLF001  QA 取证用途，只读
        opengl32 = ctypes.WinDLL("opengl32")
        opengl32.glGetString.restype = ctypes.c_char_p
        opengl32.glGetString.argtypes = [ctypes.c_uint]
        for name, enum in (("vendor", 0x1F00), ("renderer", 0x1F01), ("version", 0x1F02)):
            raw = opengl32.glGetString(enum)
            out[name] = raw.decode() if raw else None
        out["render_shape"] = list(px.shape)
        out["render_nonzero"] = bool(px.any())
    return out


def d_smoke_physics() -> dict:
    """QA 自建无接触自由落体：t=0.3s 对标解析解 z=1-0.5*g*t^2，另跑 1000 步查 NaN。"""
    import mujoco
    import numpy as np
    m = mujoco.MjModel.from_xml_string(QA_XML)
    d = mujoco.MjData(m)
    g, t_target = 9.81, 0.3
    n = round(t_target / m.opt.timestep)
    for _ in range(n):
        mujoco.mj_step(m, d)
    z, vz = float(d.qpos[2]), float(d.qvel[2])
    z_exact, vz_exact = 1.0 - 0.5 * g * t_target**2, -g * t_target
    out = {
        "mujoco_version": mujoco.__version__, "numpy_version": np.__version__,
        "t": d.time, "z": z, "z_analytic": z_exact,
        "z_abs_err": abs(z - z_exact), "vz": vz, "vz_analytic": vz_exact,
        "vz_abs_err": abs(vz - vz_exact),
        # 半隐式欧拉预期偏差量级 O(g*dt*t)≈0.003m；判据：位置误差≤5mm、速度误差≤0.02m/s（可调）
        "z_pass_5mm": abs(z - z_exact) <= 0.005,
        "vz_pass_0.02": abs(vz - vz_exact) <= 0.02,
    }
    for _ in range(1000 - n):
        mujoco.mj_step(m, d)
    out["no_nan_1000"] = bool(np.isfinite(d.qpos).all() and np.isfinite(d.qvel).all())
    return out


def _det_worker(seed: int) -> str:
    """子进程内跑：独立实现（不复用研发代码），5000 步 qpos+qvel 全量哈希。"""
    import mujoco
    import numpy as np
    m = mujoco.MjModel.from_xml_string(QA_XML)
    d = mujoco.MjData(m)
    rng = np.random.default_rng(seed)
    d.qpos[:] += rng.normal(0, 0.01, size=m.nq)
    d.qvel[:] += rng.normal(0, 0.05, size=m.nv)
    mujoco.mj_forward(m, d)
    h = hashlib.sha256()
    for _ in range(5000):
        mujoco.mj_step(m, d)
        h.update(d.qpos.tobytes())
        h.update(d.qvel.tobytes())
    return h.hexdigest()


def e_determinism_cross_process() -> dict:
    hashes = []
    for _ in range(2):
        r = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--det-worker", "42"],
            capture_output=True, text=True, check=True)
        hashes.append(r.stdout.strip())
    return {"seed": 42, "steps": 5000, "proc1_sha256": hashes[0],
            "proc2_sha256": hashes[1], "bitwise_identical": hashes[0] == hashes[1]}


def main() -> int:
    if len(sys.argv) > 2 and sys.argv[1] == "--det-worker":
        print(_det_worker(int(sys.argv[2])))
        return 0
    results = {"platform": platform.platform(), "python": sys.version.split()[0]}
    failed = []
    for name, fn in [("A_vcpp", a_vcpp_runtime), ("B_avx", b_avx_cross),
                     ("C_gl", c_gl_strings), ("D_smoke", d_smoke_physics),
                     ("E_det_crossproc", e_determinism_cross_process)]:
        try:
            results[name] = fn()
            print(f"[OK] {name}")
        except Exception as e:
            results[name] = {"error": f"{type(e).__name__}: {e}"}
            failed.append(name)
            print(f"[FAIL] {name}: {e}")
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"证据已写入: {OUT_PATH}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())