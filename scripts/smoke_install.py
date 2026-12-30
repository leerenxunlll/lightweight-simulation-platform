# -*- coding: utf-8 -*-
"""a1/B1 干净环境安装冒烟（CI 同款）：全新 venv → pip install → import → hello world。

流程：
  1. python scripts/build_wheel.py 构建 wheel（assets 从仓库根拷入包内）；
  2. 全新 venv（--clear，无 site-packages 继承）；
  3. venv 内 pip install <wheel>（拉取 mujoco==4.2.0 + numpy 依赖）；
  4. venv 内跑 hello world：SimpleCore 循迹场景 + MuJoCo 双臂场景各步进，
     断言 import 零 sys.path hack、四步工作流可走、.simrec 可产出。
退出码 0=PASS；全程真实输出落 stdout（凭证，不入库机器产物）。

用法：python scripts/smoke_install.py [--venv .venv_smoke] [--keep]
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

HELLO = r'''
import sys
import lulusim
# 零 sys.path hack 判据：包从 venv site-packages 加载（而非仓库源码路径）
assert "site-packages" in lulusim.__file__, "包未从 site-packages 加载: " + lulusim.__file__
print("[hello] lulusim", lulusim.__version__, "from", lulusim.__file__)

# --- SimpleCore：循迹 hello ---
s = lulusim.Scene()
s.add_track(); s.add_car("c")
s.mount_sensor("gray", "g", owner="c", n=5)
sim = lulusim.Sim(s)
assert sim.engine_name == "simplecore"
sim.command("c", "wheels", wl=10, wr=10)
sim.step(200)
print("[hello] simplecore t=%.3f gray=%s" % (sim.time, sim.read_sensor("g")))

# --- MuJoCo：四步工作流 hello（建场景→放机器人→读传感器→发控制）---
s2 = lulusim.Scene(options=lulusim.SolverOptions(timestep=0.005))
s2.add_ground(); s2.add_table("desk", top_height=0.2)
s2.place_robot("so101", "arm", pose=(-0.15, 0.15, 0.2))
s2.mount_sensor("framepos", "tcp", owner="arm", site="tcp")
sim2 = lulusim.Sim(s2)
assert sim2.engine_name == "mujoco"
sim2.command("arm", "ctrl", shoulder_pan=0.3)
sim2.step(400)
tcp = sim2.read_sensor("tcp")
print("[hello] mujoco tcp=", [round(v, 4) for v in tcp])
import tempfile, os
out = os.path.join(tempfile.mkdtemp(), "hello.simrec")
p = sim2.run(0.2, record=out)
n = sum(1 for _ in lulusim.parse_simrec(p))
print("[hello] simrec lines:", n)
assert n > 2
print("[hello] PASS")
'''


def run(cmd, **kw) -> subprocess.CompletedProcess:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    r = subprocess.run([str(c) for c in cmd], **kw)
    if r.returncode != 0:
        raise SystemExit(f"命令失败 exit={r.returncode}: {cmd}")
    return r


def main() -> int:
    ap = argparse.ArgumentParser()
    # venv 放仓库外（临时目录）：避免 venv 自身路径含仓库名造成判据误判
    ap.add_argument("--venv", default=str(Path(tempfile.gettempdir()) / "lulusim_smoke_venv"))
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()

    # 1. wheel
    run([sys.executable, ROOT / "scripts" / "build_wheel.py"])
    wheels = sorted((ROOT / "dist").glob("lulusim-*.whl"))
    if not wheels:
        raise SystemExit("wheel 未产出")
    wheel = wheels[-1]
    print(f"[smoke] wheel: {wheel} ({wheel.stat().st_size/1e6:.1f} MB)")

    # 2. 全新 venv
    venv = Path(args.venv)
    run([sys.executable, "-m", "venv", "--clear", venv])
    py = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")

    # 3. 安装（含依赖解析）
    run([py, "-m", "pip", "install", "--quiet", wheel])

    # 4. hello world（cwd 切到临时目录，证明不依赖仓库路径）
    with tempfile.TemporaryDirectory() as td:
        hello = Path(td) / "hello.py"
        hello.write_text(HELLO, encoding="utf-8", newline="\n")
        run([py, hello], cwd=td)

    if not args.keep:
        shutil.rmtree(venv, ignore_errors=True)
        # 构建产物清理（单一真源纪律：仓库不留 vendor 副本；保留 __init__.py）
        # best-effort：个别环境安全删除策略可能拦个别文件，清理失败不影响判据
        pkg_assets = ROOT / "lulusim" / "assets"
        for child in pkg_assets.iterdir():
            if child.name == "__init__.py":
                continue
            try:
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink()
            except OSError as e:
                print(f"[smoke] 提示：清理 {child.name} 失败（不影响判定）: {e}")
    print("[smoke] PASS：干净 venv 一条命令安装 + 双引擎 hello world + .simrec")
    return 0


if __name__ == "__main__":
    sys.exit(main())