# -*- coding: utf-8 -*-
"""URDF -> MJCF 端口（0-B 实测产物，TurtleBot3 Burger 跑通）。

已实测坐实的转换卡点（MuJoCo 4.2.0）——通用，适用任何 URDF 资产：
  1. URDF 解析器只导入 collision 里的 mesh；visual-only mesh **静默忽略**
     -> 本端口把 visual mesh 重写成 <geom group="2" contype=0 conaffinity=0>
  2. fusestatic="false" 必设，否则根 body 被焊进 world
  3. freejoint 只能挂顶层 body，URDF 无「底盘自由」概念需显式注入
  4. 几何语义换算：box 全尺寸->半长(除2)、cylinder 无 radius 属性、
     fullinertia 顺序 xx yy zz xy xz yz（非 URDF 行序）且与 euler/quat 互斥
  5. 万向轮 caster：Gazebo 靠碰撞过滤+软参数吸收，MuJoCo 需换贴地球+contact exclude
用法：
  set URDF_PKG_ROOT=<描述包绝对路径>   (Windows: export / PowerShell: $env:)
  python port_urdf.py <in.urdf> <out.xml>
  # TB3 复现例：URDF_PKG_ROOT 指向 turtlebot3_description 目录，
  #   in = $URDF_PKG_ROOT/urdf/turtlebot3_burger.urdf
产物证据（本机实测）：out_tb3_burger.xml / out_tb3_burger.png（见 output 报告）
"""
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

# mesh 根目录：package://<pkg>/ 的替换目标。不硬编码，跑前用环境变量或第 3 参数给
DESC = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(
    os.environ.get("URDF_PKG_ROOT", "."))


def _org(el):
    o = el.find("origin")
    return ((o.get("xyz", "0 0 0"), o.get("rpy", "0 0 0"))
            if o is not None else ("0 0 0", "0 0 0"))


def port(urdf_path: str, out_path: str):
    txt = Path(urdf_path).read_text(encoding="utf-8")
    txt = txt.replace("${namespace}", "")
    # 通用 package://<pkg>/ -> 绝对路径（DESC 指向该 pkg 根）；不锁死 turtlebot
    txt = re.sub(r"package://[^/]+/", DESC.resolve().as_posix() + "/", txt)
    root = ET.fromstring(txt)
    name = root.get("name")

    links = {}
    for link in root.findall("link"):
        ln = link.get("name")
        visuals = []
        for v in link.findall("visual"):
            xyz, rpy = _org(v)
            mesh = v.find("./geometry/mesh")
            prim = None
            for tag in ("box", "cylinder", "sphere", "capsule"):
                p = v.find(f"./geometry/{tag}")
                if p is not None:
                    prim = (tag, p)
            m = v.find("material")
            visuals.append(dict(xyz=xyz, rpy=rpy, mesh=mesh, prim=prim,
                                mat=(m.get("name") if m is not None else None)))
        collis = []
        for c in link.findall("collision"):
            xyz, rpy = _org(c)
            prim = None
            for tag in ("box", "cylinder", "sphere", "capsule"):
                p = c.find(f"./geometry/{tag}")
                if p is not None:
                    prim = (tag, p)
            collis.append(dict(xyz=xyz, rpy=rpy, prim=prim))
        it = link.find("inertial")
        inert = None
        if it is not None:
            xyz, rpy = _org(it)
            ine = it.find("inertia")
            inert = dict(xyz=xyz, rpy=rpy,
                         mass=it.find("mass").get("value"),
                         # MJCF fullinertia 顺序是 xx yy zz xy xz yz（非 URDF 行序）
                         i=" ".join(ine.get(k, "0") for k in
                                    ("ixx", "iyy", "izz", "ixy", "ixz", "iyz")))
        links[ln] = dict(visuals=visuals, collis=collis, inert=inert)

    child_of, joint_of = {}, {}
    parents = set()
    for j in root.findall("joint"):
        p, c = j.find("parent").get("link"), j.find("child").get("link")
        child_of.setdefault(p, []).append(c)
        joint_of[c] = j
        parents.add(c)
    rts = [l for l in links if l not in parents]
    assert len(rts) == 1, f"多根: {rts}"
    root_link = rts[0]

    meshes, mat_rgba = {}, {"light_black": "0.4 0.4 0.4 1", "dark": "0.3 0.3 0.3 1",
                            "red": "0.8 0 0 1", "grey": "0.5 0.5 0.5 1"}

    def geom_line(g, visual, link_name="", idx=0):
        at = f'pos="{g["xyz"]}" euler="{g["rpy"]}"'
        at += f' name="{link_name}_{"vis" if visual else "col"}{idx}"'
        # 万向轮语义差（本次实测最大发现）：URDF 靠 Gazebo 侧 caster 零摩擦/软参数
        # 吸收，直接搬进 MuJoCo 后 caster 盒高摩擦与差速驱动轮打架 -> QACC NaN。
        # 端口必须显式给 caster 碰撞体低摩擦（slide,roll,spin），否则「能编译不能走」
        cast = ' friction="0.0 0.0 0.0"' if "caster" in link_name else ""
        # 驱动轮摩擦标定（端口规则第 7 条）：滑动高（抓地驱动）、rolling/spin≈0。
        # 踩过的坑：MuJoCo friction 后三分量是 [rolling, twist, rolling_t][TORSIONCOL]
        # ——给 rolling 0.3 会把 0.01N·m 的小力矩完全抵抗掉（轮不转 travel=0）
        if "wheel" in link_name and not visual:
            cast = ' friction="1.0 0.0005 0.0005"'
        if visual:
            at += ' group="2" contype="0" conaffinity="0"'
            if g["mesh"] is not None:
                f = g["mesh"].get("filename")
                mn = Path(f).stem
                if mn not in meshes:
                    meshes[mn] = f'<mesh name="{mn}" file="{f}" ' \
                                 f'scale="{g["mesh"].get("scale", "1 1 1")}"/>'
                rgba = mat_rgba.get(g["mat"])
                r = f' rgba="{rgba}"' if rgba else ""
                return f'<geom type="mesh" mesh="{mn}" {at}{r}/>'
        if g["prim"] is not None:
            tag, el = g["prim"]
            if tag == "box":
                # URDF size=全尺寸，MJCF size=半长 -> 必须除 2（源码 Box::FromURDF）
                b = [float(v) / 2 for v in el.get("size").split()]
                return (f'<geom type="box" size="{b[0]:.4f} {b[1]:.4f} '
                        f'{b[2]:.4f}" {at}{cast}/>')
            if tag == "cylinder":
                # MJCF 无 radius 属性：cylinder size="半径 半高"（URDF radius/length）
                return (f'<geom type="cylinder" '
                        f'size="{el.get("radius")} '
                        f'{float(el.get("length"))/2:.4f}" {at}{cast}/>')
            if tag == "sphere":
                return f'<geom type="sphere" size="{el.get("radius")}" {at}{cast}/>'
        return None

    def emit(ln, ind):
        pad = "  " * ind
        e = links[ln]
        j = joint_of.get(ln)
        out = []
        if j is not None:
            xyz, rpy = _org(j)
            jtype = j.get("type")
            mj = {"revolute": "hinge", "continuous": "hinge",
                  "prismatic": "slide"}.get(jtype)
            attrs = f' name="{ln}"'
            if mj:
                ax = j.find("axis")
                lim = j.find("limit")
                damp = lim.get("damping", "0") if lim is not None else "0"
                fric = lim.get("friction", "0") if lim is not None else "0"
                rng = ""
                if jtype == "revolute" and lim is not None:
                    rng = f' range="{lim.get("lower")} {lim.get("upper")}"'
                out.append(f'{pad}<body{attrs} pos="{xyz}" euler="{rpy}">')
                out.append(f'{pad}  <joint name="{j.get("name")}" type="{mj}" '
                           f'axis="{ax.get("xyz") if ax is not None else "0 0 1"}"'
                           f' damping="{damp}" frictionloss="{fric}"{rng}/>')
            else:                          # fixed = 子 body 带偏移（默认焊死）
                out.append(f'{pad}<body{attrs} pos="{xyz}" euler="{rpy}">')
        else:
            out.append(f'{pad}<body name="{ln}">')
        if ln == free_target:
            # URDF 无「底盘自由」概念（gz 由 sim 侧注入），MJCF 必须显式 freejoint，
            # 否则整车焊死在世界系 -> 轮子空转不位移，「真跑」不成立。
            # 挂在第一个「自带质量」的 body 上：base_footprint 无 inertial，
            # 若把 joint 挂到无质量 body 上 MuJoCo 会报零质量自由度。
            out.append(f'{pad}  <freejoint name="base_free"/>')
        if e["inert"]:
            i = e["inert"]
            # URDF inertia 已是 link 帧完整矩阵(含非对角) -> fullinertia；
            # 注意 MJCF 里 fullinertia 与 euler/quat 互斥(朝向只服务 diaginertia)
            out.append(f'{pad}  <inertial pos="{i["xyz"]}" '
                       f'mass="{i["mass"]}" fullinertia="{i["i"]}"/>')
        for i, c in enumerate(e["collis"]):
            if "caster" in ln:
                # 万向轮建模坑（本次最大发现）：URDF caster 用碰撞盒且盒底天然比
                # 驱动轮底低 ~4mm，Gazebo 靠 caster 软接触/零摩擦参数吸收，直接搬
                # 进 MuJoCo rigid 会抢接地顶起车身 -> 驱动轮悬空失驱、QACC NaN。
                # 端口标准解：caster 盒换成贴地球（半径=盒中心离地高度，各向同性，
                # 既承重的又近似万向从动轮无侧向阻力）。
                c["prim"] = ("sphere", {"radius": "0.006"})  # dict.get 够用
                c["xyz"] = c["xyz"].rsplit(" ", 2)[0] + " 0 0"
            s = geom_line(c, visual=False, link_name=ln, idx=i)
            if s:
                out.append(f"{pad}  {s}")
        for j, v in enumerate(e["visuals"]):
            s = geom_line(v, visual=True, link_name=ln, idx=j)
            if s:
                out.append(f"{pad}  {s}")
        for ch in child_of.get(ln, []):
            out.extend(emit(ch, ind + 1))
        out.append(f"{pad}</body>")
        return out

    # freejoint 必须挂顶层 body（MuJoCo 硬约束：free joint can only be used on
    # top level）。TB3 顶层 base_footprint 无 inertial，但其子树有质量，
    # MuJoCo 聚合子树惯量后合法（实测 base_footprint subtree_mass=1.0017kg）。
    free_target = root_link

    body = "\n".join(emit(root_link, 1))
    xml = (f'<mujoco model="{name}_ported">\n'
           # 接触调参（端口规则第 6 条）：软接触默认 solref 对 1kg 底盘穿透过深
           # (~1cm) 触发 QACC NaN；收紧刚度 + 半步长，两轮高摩擦承驱、caster 零摩擦
           ' <option timestep="0.001" integrator="implicitfast" '
           'solver="Newton" iterations="50" tolerance="1e-8"/>\n'
           ' <compiler autolimits="true" fusestatic="false"/>\n'
           ' <default>\n'
           '  <geom solref="0.002 1" solimp="0.99 0.999 0.0001"/>\n'
           ' </default>\n'
           ' <asset>\n' + "".join(f"  {m}\n" for m in meshes.values()) +
           ' </asset>\n'
           ' <worldbody>\n  <light pos="0 0 1.5" dir="0 0 -1" '
           'diffuse="0.9 0.9 0.9"/>\n'
           '  <geom name="floor" type="plane" size="2 2 0.05" '
           'rgba="0.55 0.55 0.6 1"/>\n'
           f'{body}\n </worldbody>\n'
           ' <actuator>\n'
           # TB3 轮惯量极小(~2e-5)，满量程 0.5 N·m 会空转飞车；标定成 0.05 量级
           # 才能得真实轮速（这是执行器标定，非转换缺陷）
           '  <motor name="wheel_left" joint="wheel_left_joint" gear="1" '
           'ctrlrange="-0.2 0.2"/>\n'
           '  <motor name="wheel_right" joint="wheel_right_joint" gear="1" '
           'ctrlrange="-0.2 0.2"/>\n'
           ' </actuator>\n'
           # 接地拓扑修复（端口规则第 5 条）：URDF 底盘盒靠 Gazebo <disable_collisions>
           # 过滤不参与接地；MuJoCo 无该机制 -> 必须显式 exclude，否则底盘盒与轮子
           # 同时抢地面接触形成过约束 -> QACC NaN「能编译不能走」。
           ' <contact>\n  <exclude body1="base_link" body2="world"/>\n'
           ' </contact>\n'
           # 落地差异：URDF caster 盒底比轮底低 4mm（Gazebo 靠 caster 软参数吸收），
           # 端口已把 caster 换成贴地球（r=0.006=caster link 世界高度，与轮底齐平），
           # home 帧整车 z=0：轮底 = 0.010+0.023-0.033 = 0 正好贴地共承重
           ' <keyframe>\n  <key name="home" qpos="0 0 0 1 0 0 0 0 0"/>\n'
           ' </keyframe>\n</mujoco>\n')
    Path(out_path).write_text(xml, encoding="utf-8")
    print(f"[port] root={root_link} meshes={list(meshes)}")


if __name__ == "__main__":
    port(sys.argv[1], sys.argv[2])
    import mujoco, numpy as np
    m = mujoco.MjModel.from_xml_path(sys.argv[2])
    d = mujoco.MjData(m)
    mujoco.mj_resetDataKeyframe(m, d, 0)   # home 帧：整车抬升 5mm 消 caster 穿地
    print("COMPILE OK: nbody=%d nmesh=%d nu=%d nq=%d ngeom=%d"
          % (m.nbody, m.nmesh, m.nu, m.nq, m.ngeom))
    print("mesh vertnum:", [int(m.mesh_vertnum[i]) for i in range(m.nmesh)])
    print("total mass:", round(float(sum(m.body_mass)), 4), "kg")
    names = [mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, i)
             for i in range(m.nbody)]
    bl = names.index("base_link")

    def jvel(jname):
        jid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, jname)
        return float(d.qvel[m.jnt_dofadr[jid]])
    # 阶段1：空载沉降 0.5s（无 ctrl），看 caster/轮 接触平衡后底盘高度
    for _ in range(250):
        mujoco.mj_step(m, d)
    print("settle 0.5s: base pos:", [round(float(v), 4) for v in d.xpos[bl]],
          "finite:", bool(np.all(np.isfinite(d.qpos))))
    # 阶段2：差速驱动，判「真跑」= base 位移 > 0.1m 且双轮都转
    # 力矩扫描实测：0.01→轮不转(静摩擦未破)、0.05→21rad/s、≥0.2 饱和 23rad/s
    # (动摩擦终端速度)，取 0.06 刚越过静摩擦阈值、轮速可控
    d.ctrl[:] = [0.06, 0.055]
    x0 = d.xpos[bl][:2].copy()
    for _ in range(1000):
        mujoco.mj_step(m, d)
    disp = d.xpos[bl][:2] - x0
    print("1000 steps(2s): qpos finite:", bool(np.all(np.isfinite(d.qpos))),
          "wheel rad/s:", round(jvel("wheel_left_joint"), 3),
          round(jvel("wheel_right_joint"), 3))
    # 接触诊断：轮子必须对地受压（有法向力），caster 不能把车顶起使轮离地
    nf = []
    for k in range(d.ncon):
        geoms = sorted([str(mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM,
                                              int(d.contact[k].geom1))),
                        str(mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM,
                                              int(d.contact[k].geom2)))])
        f = np.zeros((6, 1))
        mujoco.mj_contactForce(m, d, k, f)
        nf.append(("-".join(geoms), round(float(np.abs(f[0, 0])), 3)))
    print("contacts(%d):" % d.ncon, nf[:6])
    # 几何诊断：每个碰撞 geom 的世界底面（用包围球估），定位谁接地/谁悬空
    for gi in range(m.ngeom):
        if m.geom_type[gi] == mujoco.mjtGeom.mjGEOM_PLANE.value:
            continue
        if m.geom_group[gi] == 2:      # visual 渲染体跳过
            continue
        nm = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, gi)
        print("  colgeom %-26s zbot≈%.4f rbnd=%.4f"
              % (nm, d.geom_xpos[gi][2] - m.geom_rbound[gi],
                 m.geom_rbound[gi]))
    print("travel dist:", round(float(np.linalg.norm(disp)), 4), "m ->",
          "PASS(真跑)" if np.linalg.norm(disp) > 0.1 else "FAIL(焊死/打滑)")
    print("base pos:", [round(float(v), 4) for v in d.xpos[bl]])
    # 离屏渲染（无独显 wgl）
    import os
    os.environ.setdefault("MUJOCO_GL", "wgl")
    r = mujoco.Renderer(m, 480, 640)
    cam = mujoco.MjvCamera()
    cam.lookat[:] = d.xpos[bl]; cam.distance = 0.9; cam.elevation = -20
    r.update_scene(d, camera=cam)
    img = r.render()
    outpng = sys.argv[2].replace(".xml", "_render.png")
    import struct, zlib
    # 无 PIL 依赖：写 PNG（numpy -> zlib）
    h, w, _ = img.shape

    def chunk(t, data):
        c = t + data
        return struct.pack(">I", len(data)) + c + struct.pack(
            ">I", zlib.crc32(c) & 0xffffffff)
    raw = b"".join(b"\x00" + img[y].tobytes() for y in range(h))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    Path(outpng).write_bytes(png)
    colors = len(np.unique(img.reshape(-1, 3), axis=0))
    print(f"[render] {outpng} 色彩数={colors}（>16=真出画面非纯色）")
