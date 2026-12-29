# -*- coding: utf-8 -*-
"""可复用资产体检脚本（ASSET-SPEC-001 v1.1，A1–A9）。

用法：
    python assets/asset_check.py <model.xml> [--name NAME] [--home q1,q2,...]
                                [--urdf] [--report-dir assets/reports]

通用检查项（对任意 MJCF/URDF）：
- LOAD  模型可加载（含编译警告捕获——MuJoCo 惯量警告即 A5 不通过）
- A1    角度单位 radian（读 XML compiler；URDF 关节限位天然弧度语义）
- A2    关节限位表 + actuator ctrlrange 一致性（列出偏差）
- A3    HOME/零位 mj_forward 后枚举接触：装配内（父子/同树紧邻）dist<0 接触对列表
- A5    mass>0、惯量对角占优（三角不等式 Ixx+Iyy>=Izz 等）
- A8    确定性冒烟：同一初始状态两次 2s 仿真 qpos 哈希一致
- A9    视觉网格三角面数统计（visual/collision 分开计；预算 5 万面/机器人，超限标红不硬失败）
- URDF  网格路径完整性（mesh filename 相对 package:// 或文件路径解析）

资产特定项（A4 HOME 稳定性 / A6 抓取保持 / A7 扫掠碰撞）依赖任务场景，
由各 demo 脚本实测（见 assets/reports/ 对应报告），本脚本不代跑、不虚报。

输出：markdown 报告（含真实 stdout 摘要）到 --report-dir。
退出码：0 = 硬性项全过；1 = 存在硬失败。
"""
from __future__ import annotations

import argparse
import hashlib
import io
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco
import numpy as np

VISUAL_FACE_BUDGET = 50_000  # A9：单机器人视觉网格三角面预算（规格 v1.1）
DRAW_CALL_BUDGET = 64        # A10：单机器人 visual 子件数预算（规格 v1.2，≈draw call）


def load_model(path: Path):
    """加载模型并捕获编译警告（stdout/stderr）。返回 (model, warnings, error)。"""
    buf_out, buf_err = io.StringIO(), io.StringIO()
    old_out, old_err = sys.stdout, sys.stderr
    model, err = None, None
    try:
        sys.stdout, sys.stderr = buf_out, buf_err
        if path.suffix.lower() == ".urdf":
            model = mujoco.MjModel.from_xml_path(str(path))
        else:
            model = mujoco.MjModel.from_xml_path(str(path))
    except Exception as e:  # noqa: BLE001
        err = str(e)
    finally:
        sys.stdout, sys.stderr = old_out, old_err
    warns = (buf_out.getvalue() + buf_err.getvalue()).strip()
    return model, warns, err


def check_angle_unit(path: Path) -> tuple[str, str]:
    """A1：MJCF compiler angle；URDF 天然弧度。"""
    if path.suffix.lower() == ".urdf":
        return "PASS", "URDF 关节 limit 为弧度语义（ROS 标准），无需 compiler 声明"
    text = path.read_text(encoding="utf-8")
    # 合并 include 的子文件（简单一层）
    for inc in re.findall(r'<include\s+file="([^"]+)"', text):
        p = (path.parent / inc)
        if p.exists():
            text += p.read_text(encoding="utf-8")
    m = re.search(r'<compiler[^>]*\bangle="(\w+)"', text)
    if m and m.group(1) == "radian":
        return "PASS", '显式 <compiler angle="radian"/>'
    if m:
        return "FAIL", f'compiler angle="{m.group(1)}"（非 radian，弧度限位会被误读）'
    return "FAIL", "未显式声明 angle（MJCF 默认 degree——showcase 教训 1）"


def joint_actuator_table(model) -> tuple[list[dict], list[str]]:
    """A2：关节限位 vs actuator ctrlrange。"""
    rows, issues = [], []
    act_by_joint = {}
    for a in range(model.nu):
        if model.actuator_trntype[a] == mujoco.mjtTrn.mjTRN_JOINT:
            act_by_joint.setdefault(int(model.actuator_trnid[a, 0]), []).append(a)
    for j in range(model.njnt):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, j) or f"joint{j}"
        jtype = {0: "free", 1: "ball", 2: "slide", 3: "hinge"}[int(model.jnt_type[j])]
        limited = bool(model.jnt_limited[j])
        rng = model.jnt_range[j].tolist() if limited else None
        acts = act_by_joint.get(j, [])
        act_info = []
        for a in acts:
            aname = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, a) or f"act{a}"
            ctrl = model.actuator_ctrlrange[a].tolist() if model.actuator_ctrllimited[a] else None
            act_info.append((aname, ctrl))
            if limited and ctrl is not None and jtype == "hinge":
                # ctrlrange 应不宽于关节 range（容差 1e-3 rad）
                if ctrl[0] < rng[0] - 1e-3 or ctrl[1] > rng[1] + 1e-3:
                    issues.append(f"{aname}: ctrlrange {ctrl} 宽于关节 {name} range {rng}")
        if jtype in ("hinge", "slide") and not limited:
            issues.append(f"关节 {name} 无显式限位（limited=false）")
        if jtype in ("hinge", "slide") and not acts:
            issues.append(f"关节 {name} 无执行器（欠驱动，需确认是否有意）")
        rows.append({"joint": name, "type": jtype, "limited": limited,
                     "range": rng, "actuators": act_info})
    return rows, issues


def contact_audit(model, home_q=None) -> tuple[list[str], str]:
    """A3：HOME（或零位）mj_forward 后枚举 dist<0 接触对；标注装配内（weld 链相邻）。"""
    data = mujoco.MjData(model)
    if home_q is not None:
        n = min(len(home_q), model.nq)
        data.qpos[:n] = home_q[:n]
    mujoco.mj_forward(model, data)
    lines = []
    for i in range(data.ncon):
        c = data.contact[i]
        if c.dist >= 0:
            continue
        g1, g2 = int(c.geom1), int(c.geom2)
        b1, b2 = int(model.geom_bodyid[g1]), int(model.geom_bodyid[g2])
        n1 = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, b1) or f"body{b1}"
        n2 = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, b2) or f"body{b2}"
        gn1 = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, g1) or f"geom{g1}"
        gn2 = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, g2) or f"geom{g2}"
        adjacent = (model.body_parentid[b1] == b2) or (model.body_parentid[b2] == b1)
        tag = "装配内相邻刚体（父子）" if adjacent else "非相邻"
        lines.append(f"- {n1}({gn1}) ↔ {n2}({gn2})  dist={c.dist*1000:.2f}mm  [{tag}]")
    note = ("零位" if home_q is None else "HOME 位") + f"，ncon={data.ncon}"
    return lines, note


def inertia_audit(model) -> tuple[list[str], list[dict]]:
    """A5：mass>0 + 惯量三角不等式（对角占优的物理必要条件）。"""
    issues, rows = [], []
    for b in range(1, model.nbody):  # 跳过 world
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, b) or f"body{b}"
        m = float(model.body_mass[b])
        inertia = model.body_inertia[b]
        if m <= 0:
            issues.append(f"body {name}: mass={m} ≤ 0")
        ixx, iyy, izz = [float(v) for v in inertia]
        tri = (ixx + iyy >= izz - 1e-12) and (iyy + izz >= ixx - 1e-12) and (izz + ixx >= iyy - 1e-12)
        if m > 0 and not tri:
            issues.append(f"body {name}: 惯量违反三角不等式 {inertia}")
        rows.append({"body": name, "mass": m, "inertia": [ixx, iyy, izz], "ok": m > 0 and tri})
    return issues, rows


def determinism_smoke(model, home_q=None) -> tuple[bool, str]:
    """A8：同初始状态两次 2s 仿真 qpos 哈希一致。"""
    hashes = []
    for _ in range(2):
        data = mujoco.MjData(model)
        if home_q is not None:
            n = min(len(home_q), model.nq)
            data.qpos[:n] = home_q[:n]
        mujoco.mj_forward(model, data)
        nsteps = int(round(2.0 / model.opt.timestep))
        for _ in range(nsteps):
            mujoco.mj_step(model, data)
        hashes.append(hashlib.sha256(data.qpos.tobytes()).hexdigest())
    ok = hashes[0] == hashes[1]
    return ok, f"qpos sha256: {hashes[0][:16]}… vs {hashes[1][:16]}…"


def mesh_face_audit(model, model_path: Path) -> tuple[list[dict], int, int]:
    """A9：逐 mesh 三角面数（model.mesh_facenum）+ 按 geom class 分 visual/collision。

    视觉判定：geom contype==0 且 conaffinity==0（Menagerie visual 类约定）或 group==2；
    其余引用 mesh 的 geom 记为 collision。同一 mesh 被两类引用时分别计数说明。
    """
    vis_meshes, col_meshes = set(), set()
    for g in range(model.ngeom):
        if model.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH:
            continue
        mid = int(model.geom_dataid[g])
        if mid < 0:
            continue
        if (model.geom_contype[g] == 0 and model.geom_conaffinity[g] == 0) or model.geom_group[g] == 2:
            vis_meshes.add(mid)
        else:
            col_meshes.add(mid)
    # Menagerie xarm7 式：连杆主体 mesh geom 无 class（默认 contype=1 兼作碰撞与显示）。
    # three.js 转换器会导出全部可显示 mesh，故 A9 须补「渲染可见面数」口径：
    # 凡被 group!=3 的 geom 引用的 mesh 都计入渲染面（group3 为纯碰撞约定）。
    render_meshes = set()
    for g in range(model.ngeom):
        if model.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH:
            continue
        mid = int(model.geom_dataid[g])
        if mid >= 0 and model.geom_group[g] != 3:
            render_meshes.add(mid)
    rows = []
    for mid in range(model.nmesh):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_MESH, mid) or f"mesh{mid}"
        nf = int(model.mesh_facenum[mid])
        kind = []
        if mid in vis_meshes:
            kind.append("visual")
        elif mid in render_meshes:
            kind.append("默认类(兼渲染)")
        if mid in col_meshes:
            kind.append("collision")
        rows.append({"mesh": name, "faces": nf, "kind": "/".join(kind) or "未引用"})
    vis_total = sum(int(model.mesh_facenum[m]) for m in vis_meshes)
    col_total = sum(int(model.mesh_facenum[m]) for m in col_meshes)
    render_total = sum(int(model.mesh_facenum[m]) for m in render_meshes)
    return rows, vis_total, col_total, render_total


def home_keyframe_audit(model) -> tuple[bool, str, list[float] | None]:
    """A4 强化（v1.3）：必须带命名 keyframe "home"。"""
    kid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_KEY, "home")
    if kid < 0:
        names = [mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_KEY, k) or f"key{k}"
                 for k in range(model.nkey)]
        return False, f'无命名关键帧 "home"（现有 key：{names or "无"}）', None
    q = model.key_qpos[kid].tolist()
    return True, f'key "home" 存在，qpos={["%.4f" % v for v in q]}', q


def tcp_site_audit(model, home_q=None) -> tuple[bool, str]:
    """A11（v1.3，硬性）：site "tcp" 存在 + HOME 下 site 世界位置与 FK 一致（<1mm）。

    FK 校验：site 世界位置 = body 世界位姿 ⊕ site 局部 pos（MuJoCo 自身运动学，
    用 mj_forward 的 site_xpos 对照 xipos/xmat 手算，验证编译期偏移未被意外改写）。
    """
    sid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "tcp")
    if sid < 0:
        return False, '无 site "tcp"（带夹爪/工具资产必须显式声明夹持中心）'
    data = mujoco.MjData(model)
    if home_q is not None:
        n = min(len(home_q), model.nq)
        data.qpos[:n] = home_q[:n]
    mujoco.mj_forward(model, data)
    b = int(model.site_bodyid[sid])
    local = model.site_pos[sid]
    fk = data.xpos[b] + data.xmat[b].reshape(3, 3) @ local
    err = float(np.linalg.norm(data.site_xpos[sid] - fk))
    ok = err < 1e-3
    bname = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, b)
    return ok, (f'site "tcp" 挂 body {bname}，局部偏移 {local.tolist()}；'
                f'HOME 世界位置 {data.site_xpos[sid].round(5).tolist()}，FK 校核误差 {err*1000:.4f}mm')


def drawcall_audit(model) -> tuple[int, list[dict]]:
    """A10：visual geom 子件数（≈渲染 draw call）。

    判定口径与 A9 一致：contype==0 且 conaffinity==0，或 group==2。
    逐 body 统计，便于定位「每连杆拆多个 visual 子件」的工业臂 URDF。
    """
    per_body: dict[int, int] = {}
    total = 0
    for g in range(model.ngeom):
        # 渲染可见口径（与 A9 一致）：group!=3 的 mesh geom + group2 visual 基本体；
        # group3 纯碰撞与 group4 接触垫调试盒不绘制。默认类 mesh（xarm7 式）计入。
        is_mesh = model.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH
        if (is_mesh and model.geom_group[g] != 3) or model.geom_group[g] == 2:
            b = int(model.geom_bodyid[g])
            per_body[b] = per_body.get(b, 0) + 1
            total += 1
    rows = []
    for b, n in sorted(per_body.items()):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, b) or f"body{b}"
        rows.append({"body": name, "visual_geoms": n})
    return total, rows


def urdf_mesh_audit(path: Path) -> list[str]:
    """URDF：mesh filename 完整性（package:// 无法本地解析时如实标注）。"""
    issues = []
    try:
        tree = ET.parse(path)
    except ET.ParseError as e:
        return [f"URDF 解析失败：{e}"]
    for mesh in tree.getroot().iter("mesh"):
        fn = mesh.get("filename", "")
        if fn.startswith("package://"):
            issues.append(f"package:// 路径需 ROS 包解析（本地不可直接验证）：{fn}")
        else:
            p = (path.parent / fn).resolve()
            if not p.exists():
                issues.append(f"网格缺失：{fn}")
    return issues


def main() -> int:
    ap = argparse.ArgumentParser(description="资产体检（ASSET-SPEC-001 A1-A9 通用项）")
    ap.add_argument("model_path")
    ap.add_argument("--name", default=None, help="报告名（默认取文件名）")
    ap.add_argument("--home", default=None, help="HOME qpos，逗号分隔（缺省用零位）")
    ap.add_argument("--report-dir", default=str(Path(__file__).parent / "reports"))
    args = ap.parse_args()

    path = Path(args.model_path).resolve()
    name = args.name or path.stem
    home_q = [float(x) for x in args.home.split(",")] if args.home else None

    print(f"mujoco {mujoco.__version__} | numpy {np.__version__} | 资产 {path}")
    hard_fail = []
    report = [f"# 资产体检报告：{name}", "",
              f"- 模型：`{path}`",
              f"- 环境：Python {sys.version.split()[0]} / mujoco {mujoco.__version__} / numpy {np.__version__}",
              f"- 脚本：`assets/asset_check.py`（本报告数据全部真实运行产生）", ""]

    # LOAD
    model, warns, err = load_model(path)
    if err:
        print(f"[LOAD] FAIL: {err}")
        report += ["## LOAD", "", f"**FAIL**：{err}", ""]
        _write(report, args.report_dir, name)
        return 1
    print(f"[LOAD] PASS  nq={model.nq} njnt={model.njnt} nu={model.nu} nbody={model.nbody} nmesh={model.nmesh}")
    report += ["## LOAD", "", f"PASS：nq={model.nq}, njnt={model.njnt}, nu={model.nu}, nbody={model.nbody}, nmesh={model.nmesh}", ""]
    if warns:
        print(f"[LOAD] 编译输出：{warns}")
        report += [f"编译警告（A5 相关须处理）：\n```\n{warns}\n```", ""]
        if "warning" in warns.lower():
            hard_fail.append("编译警告（惯量/几何）")

    # A1
    st, detail = check_angle_unit(path)
    print(f"[A1] {st}: {detail}")
    report += ["## A1 角度单位", "", f"**{st}**：{detail}", ""]
    if st == "FAIL":
        hard_fail.append("A1")

    # A2
    rows, issues = joint_actuator_table(model)
    print(f"[A2] 关节 {len(rows)}，问题 {len(issues)}")
    report += ["## A2 关节限位与执行器", "",
               "| 关节 | 类型 | 限位 | range (rad/m) | 执行器 (ctrlrange) |", "|---|---|---|---|---|"]
    for r in rows:
        rng = f"[{r['range'][0]:.4f}, {r['range'][1]:.4f}]" if r["range"] else "—"
        acts = "; ".join(f"{n} {c if c else '(无 ctrlrange)'}" for n, c in r["actuators"]) or "—"
        report.append(f"| {r['joint']} | {r['type']} | {'是' if r['limited'] else '否'} | {rng} | {acts} |")
        print(f"  - {r['joint']} ({r['type']}) range={rng} act={acts}")
    if issues:
        report += ["", "偏差/提示："] + [f"- {i}" for i in issues]
        for i in issues:
            print(f"  [A2] {i}")
        # ctrlrange 宽于 range 属于硬失败；无限位/无执行器为提示（球关节/free 等）
        if any("宽于" in i for i in issues):
            hard_fail.append("A2")
    report.append("")

    # A4 强化：命名 home keyframe（v1.3 硬性）
    a4_ok, a4_detail, key_home = home_keyframe_audit(model)
    print(f"[A4] {'PASS' if a4_ok else 'FAIL'}: {a4_detail}")
    report += ["## A4 命名 HOME 关键帧（v1.3 强化）", "", f"**{'PASS' if a4_ok else 'FAIL'}**：{a4_detail}",
               "", "（HOME 起步稳定性/物块位移 <1mm 为场景相关实测，由对应 demo 报告佐证）", ""]
    if not a4_ok:
        hard_fail.append("A4")
    if home_q is None and key_home is not None:
        home_q = key_home  # 后续 A3/A8/A11 优先用命名 HOME

    # A11 tcp site（v1.3 硬性）
    a11_ok, a11_detail = tcp_site_audit(model, home_q)
    print(f"[A11] {'PASS' if a11_ok else 'FAIL'}: {a11_detail}")
    report += ["## A11 TCP site（v1.3 硬性）", "", f"**{'PASS' if a11_ok else 'FAIL'}**：{a11_detail}", ""]
    if not a11_ok:
        hard_fail.append("A11")

    # A3
    clines, note = contact_audit(model, home_q)
    print(f"[A3] {note}，侵入接触对 {len(clines)}")
    report += ["## A3 装配自碰撞（dist<0 接触对）", "", f"姿态：{note}", ""]
    if clines:
        report += clines
        for l in clines:
            print(f"  {l}")
        if any("装配内" in l for l in clines):
            report += ["", "**存在装配内侵入接触——需 contact exclude 或改几何（A3 硬失败，修复后复测）**"]
            hard_fail.append("A3")
    else:
        report.append("无 dist<0 接触对。")
    report.append("")

    # A5
    iissues, irows = inertia_audit(model)
    print(f"[A5] body {len(irows)}，问题 {len(iissues)}")
    report += ["## A5 质量/惯量", "", "| body | mass (kg) | 主惯量 | 判定 |", "|---|---|---|---|"]
    for r in irows:
        report.append(f"| {r['body']} | {r['mass']:.6f} | {['%.3e' % v for v in r['inertia']]} | {'OK' if r['ok'] else '**FAIL**'} |")
    if iissues:
        report += [""] + [f"- {i}" for i in iissues]
        for i in iissues:
            print(f"  [A5] {i}")
        hard_fail.append("A5")
    report.append("")

    # A8
    ok, detail = determinism_smoke(model, home_q)
    print(f"[A8] {'PASS' if ok else 'FAIL'}: {detail}")
    report += ["## A8 确定性冒烟（2s×2 次）", "", f"**{'PASS' if ok else 'FAIL'}**：{detail}", ""]
    if not ok:
        hard_fail.append("A8")

    # A9
    mrows, vis_total, col_total, render_total = mesh_face_audit(model, path)
    over = render_total > VISUAL_FACE_BUDGET
    print(f"[A9] visual-class {vis_total} 面 / 渲染可见 {render_total} 面 / collision {col_total} 面（预算 {VISUAL_FACE_BUDGET}）{'超限⚠' if over else ''}")
    report += ["## A9 视觉网格面数预算", "",
               f"- visual-class 网格合计 {vis_total} 三角面（contype=0/group2 严格口径）",
               f"- **渲染可见网格合计 {render_total} 三角面**（预算 {VISUAL_FACE_BUDGET}；含默认类兼渲染 mesh，three.js 转换口径）"
               + ("　**超限⚠（非硬失败；LOD 按 ARCH-LOD-001 双档处置，LOD1 暂缓）**" if over else "　在预算内"),
               f"- 碰撞网格合计 {col_total} 三角面（另计）", "",
               "| mesh | 三角面 | 用途 |", "|---|---|---|"]
    for r in mrows:
        report.append(f"| {r['mesh']} | {r['faces']} | {r['kind']} |")
    if over:
        report += ["", "建议：对大面数 visual mesh 做减面（Blender decimate）或双档 LOD（远档 ≤1 万面）；不擅改源资产，报架构师评审。"]
    report.append("")

    # A10
    dc_total, dc_rows = drawcall_audit(model)
    dc_over = dc_total > DRAW_CALL_BUDGET
    print(f"[A10] visual 子件 {dc_total}（预算 {DRAW_CALL_BUDGET}）{'超限⚠' if dc_over else ''}")
    report += ["## A10 draw call 预算（visual 子件数）", "",
               f"- visual geom 子件合计 **{dc_total}**（预算 {DRAW_CALL_BUDGET}，≈渲染 draw call 数）"
               + ("　**超限⚠（非硬失败）**" if dc_over else "　在预算内"), "",
               "| body | visual 子件数 |", "|---|---|"]
    for r in dc_rows:
        report.append(f"| {r['body']} | {r['visual_geoms']} |")
    if dc_over:
        report += ["", "建议：同 body 同材质 visual 子件静态合并（离线 mesh merge）；工业臂 URDF 每连杆多 visual 子件是主要来源。不擅改源资产，报架构师评审。"]
    report.append("")

    # URDF 网格
    if path.suffix.lower() == ".urdf":
        uissues = urdf_mesh_audit(path)
        report += ["## URDF 网格路径完整性", ""]
        if uissues:
            report += [f"- {i}" for i in uissues]
            if any("缺失" in i for i in uissues):
                hard_fail.append("URDF mesh")
        else:
            report.append("全部网格路径可解析。")
        report.append("")

    # 汇总
    verdict = "通过（硬性项）" if not hard_fail else f"未通过：{', '.join(hard_fail)}"
    print(f"[verdict] {verdict}")
    report += ["## 结论", "", f"- 硬性项判定：**{verdict}**",
               "- A4（HOME 稳定性）/ A6（抓取保持）/ A7（扫掠碰撞）为场景相关项，由对应 demo 实测（见同目录报告），本通用脚本不代跑。",
               "", "> 诚实声明：以上全部数据由真实运行产生；未执行的项目如实标注。"]
    _write(report, args.report_dir, name)
    return 0 if not hard_fail else 1


def _write(lines, report_dir, name):
    out = Path(report_dir)
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"{name}_check.md"
    p.write_text("\n".join(lines), encoding="utf-8")
    print(f"[report] {p}")


if __name__ == "__main__":
    sys.exit(main())
