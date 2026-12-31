# QA48 身份核查：-y0.05 残留对的 geom32 到底是哪个 geom 编号/属主
import sys, os, mujoco
sys.path.insert(0, os.environ["LULUSIM_ROOT"])
import numpy as np
import lulusim
from lulusim.core.types import Scene

sc = Scene(); sc.add_ground(); sc.add_table(top_height=0.4)
sc.place_robot("so101", "arm", pose=(0.0, 0.0, 0.4))
sim0 = lulusim.Sim(sc)
tcp = np.asarray(sim0.robot("arm").get_tcp(), dtype=float)
sc.add_object("cube", shape="box", size=(0.02,) * 3,
              pos=(round(float(tcp[0]), 4), round(float(tcp[1] - 0.05), 4), 0.42),
              mass=0.05)
sim = lulusim.Sim(sc)
arm = sim.robot("arm")
m, d = arm._view._m, arm._view._d
print("ngeom =", m.ngeom)
cg = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "cube_geom")
print("cube_geom id =", cg)
for i in (30, 31, 32, 33):
    nm = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, i)
    body = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, int(m.geom_bodyid[i]))
    print(f"geom#{i} name={nm} body={body} "
          f"type={mujoco.mjtGeom(int(m.geom_type[i])).name} "
          f"size={[round(float(x), 4) for x in m.geom_size[i]]}")
# 库报的 geom32 若按 id 索引，上面直接可见；再看残留对的实际 dist
rep = arm.penetration_report(include_scene=False)
for p in rep["pairs"]:
    if p["penetration"] and "cube" in p["g1"] + p["g2"]:
        print("PAIR", p["g1"], p["g2"], "dist_m=", round(p["dist_m"], 5),
              "scope=", p["scope"])
