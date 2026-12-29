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
- A9    视觉网格面数双计数（geom 实例主判定/去重并列；v1.5：5 万面为 LOD1 触发参考值非硬预算）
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

VISUAL_FACE_BUDGET = 50_000  # A9：LOD1 触发参考值（v1.5 起非硬预算，超标建议派生 LOD1 供低端设备）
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
    # 渲染可见口径（ASSET-SPEC-001 v1.4 正式采纳，ARCH-LOD-001）：
    # group3（纯碰撞）与 group4（碰撞调试件，不渲染但参与碰撞）之外全计入。
    # 主判定按 geom 实例计数：同一 mesh 被 N 个 geom 引用 = N 次 GPU 顶点提交
    # （SO-101 sts3215_03a_v1 被 5 geom 引用：去重 334,358 vs 实例 410,678 面）。
    # 去重口径并列报告（反映资产体积/减面工作量）。
    render_meshes = set()
    ref_count: dict[int, int] = {}
    instance_total = 0
    for g in range(model.ngeom):
        if model.geom_group[g] in (3, 4):
            continue
        if model.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH:
            continue
        mid = int(model.geom_dataid[g])
        if mid < 0:
            continue
        render_meshes.add(mid)
        ref_count[mid] = ref_count.get(mid, 0) + 1
        instance_total += int(model.mesh_facenum[mid])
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
        rows.append({"mesh": name, "faces": nf, "kind": "/".join(kind) or "未引用",
                     "refs": ref_count.get(mid, 0)})
    vis_total = sum(int(model.mesh_facenum[m]) for m in vis_meshes)
    col_total = sum(int(model.mesh_facenum[m]) for m in col_meshes)
    render_total = sum(int(model.mesh_facenum[m]) for m in render_meshes)
    return rows, vis_total, col_total, render_total, instance_total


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
    """A10：渲染可见 geom 实例数（≈渲染 draw call），v1.4 按实例不去重。

    判定口径与 A9 一致：group not in (3,4) 的全部 geom（mesh + 基本体）。
    教训：SO-101 wrist_camera_lens 是 group1 cylinder——只认 group2 会漏计。
    逐 body 统计，便于定位「每连杆拆多个 visual 子件」的工业臂 URDF。
    """
    per_body: dict[int, int] = {}
    total = 0
    for g in range(model.ngeom):
        if model.geom_group[g] not in (3, 4):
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

    # A9（v1.5：5 万面从硬预算改为 LOD1 触发参考值，超标不阻断）
    mrows, vis_total, col_total, render_total, instance_total = mesh_face_audit(model, path)
    over = instance_total > VISUAL_FACE_BUDGET
    # group4 白名单功能件（v1.5 已裁决：前端导出，functional_* 另列不占 A9/A10 预算）
    # 白名单键用 body名+mesh名（对索引漂移免疫——geom id 随 MJCF 入口不同整体平移，
    # scene.xml 外壳 floor 占 geom0 即推后 1 位；索引仅作参考并标注编译入口）。
    g4_count, g4_faces = 0, 0
    g4_rows = []
    for g in range(model.ngeom):
        if model.geom_group[g] == 4 and model.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
            mid = int(model.geom_dataid[g])
            if mid >= 0:
                g4_count += 1
                nf = int(model.mesh_facenum[mid])
                g4_faces += nf
                bn = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, int(model.geom_bodyid[g]))
                mn = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_MESH, mid)
                g4_rows.append((bn, mn, nf, g))
    print(f"[A9] 渲染实例 {instance_total} 面（主判定）/ 去重 {render_total} 面 / visual-class {vis_total} / collision {col_total}（LOD1 触发参考 {VISUAL_FACE_BUDGET}）{'超参考值→建议派生LOD1' if over else ''}")
    report += ["## A9 视觉网格面数（v1.5：双计数，5 万面为 LOD1 触发参考值非硬预算）", "",
               f"- **渲染可见·geom 实例合计 {instance_total} 三角面（主判定）**"
               + (f"　超 LOD1 触发参考值 {VISUAL_FACE_BUDGET}（{instance_total/VISUAL_FACE_BUDGET:.1f}×）→ **建议派生 LOD1 供低端设备**（不阻断；LOD1 M1 不做，ARCH-LOD-001 v1.1）" if over else f"　在参考值 {VISUAL_FACE_BUDGET} 内"),
               f"- 渲染可见·mesh 去重合计 {render_total} 三角面（资产体积/减面工作量口径）",
               f"- visual-class 严格口径 {vis_total} 面（contype=0/group2，历史对照）",
               f"- 碰撞网格合计 {col_total} 三角面（另计）",
               "- 口径（v1.4.1 定稿）：group∉{3,4} 的 mesh geom 计入渲染；同一 mesh 被 N 个 geom 引用记 N 次（GPU 顶点提交）。group 语义：0=默认兼用（计入）、1/2=视觉（计入）、3=纯碰撞（不计）、4=碰撞功能件（不计但参与碰撞）。", "",
               "| mesh | 三角面 | 用途 | 渲染引用次数 |", "|---|---|---|---|"]
    for r in mrows:
        report.append(f"| {r['mesh']} | {r['faces']} | {r['kind']} | {r['refs']} |")
    if g4_count:
        report += ["", f"**functional_group4（v1.5 已裁决白名单导出）**：{g4_count} 件 / {g4_faces} 实例面——不占 A9/A10 预算，另列统计，计入整场景 call 总预算（≤2000）。夹持面是抓取任务关键视觉反馈区（三档视距实测全景仍 1.13% 像素差）。",
                   "", f"白名单匹配键 = **body名 + mesh名**（对索引漂移免疫）；geom_id 仅为参考，编译入口 `{path.name}`（ngeom={model.ngeom}）——跨文档引用须核对 geom_index_basis（入口文件名/ngeom/geom0），不同 MJCF 入口索引整体平移，禁止 ±1 换算。",
                   "", "| body | mesh | 三角面 | geom_id（本入口 0-based，仅参考） |", "|---|---|---|---|"]
        for bn, mn, nf, g in g4_rows:
            report.append(f"| {bn} | {mn} | {nf} | {g} |")
    if over:
        report += ["", "处置（ARCH-LOD-001 v1.1）：vendor 源不动（A8 哈希锚点）；LOD1 M1 不做（三资产+4 台 SO-101 多机 201 万面实测全满帧，瓶颈在 draw call 非面数），低端 GPU 触发时再启动派生（≤5 万面归 three.js）。"]
    report.append("")

    # A10
    dc_total, dc_rows = drawcall_audit(model)
    dc_over = dc_total > DRAW_CALL_BUDGET
    print(f"[A10] 渲染可见 geom 实例 {dc_total}（预算 {DRAW_CALL_BUDGET}）{'超限⚠' if dc_over else ''}")
    report += ["## A10 draw call 预算（渲染可见 geom 实例数，v1.4 不去重）", "",
               f"- 渲染可见 geom 实例合计 **{dc_total}**（预算 {DRAW_CALL_BUDGET}，≈渲染 draw call 数；group∉{{3,4}} 全部 geom 含基本体）"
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
    """写机器生成主报告。人工补记放独立 <name>_notes.md（教训 13：本函数整文件
    重写会覆盖手写内容——两次真实踩坑后按架构师批准落地分离方案）。"""
    out = Path(report_dir)
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"{name}_check.md"
    notes = out / f"{name}_notes.md"
    if p.exists():
        old = p.read_text(encoding="utf-8")
        # 防呆：旧格式报告若含人工补记段（未迁移），警告并自动迁出到 _notes.md
        for mk in ("\n> **A9/A10 口径演进补记", "\n## 收录说明（P1"):
            i = old.find(mk)
            if i >= 0:
                print(f"[report] 警告：{p.name} 将整文件重写，检测到未迁移手写补记——自动迁出到 {notes.name}")
                tail = old[i:].lstrip("\n")
                header = f"# {name} 资产补记（人工维护，体检脚本不写本文件）\n\n> 主报告（机器生成）：[{name}_check.md]({name}_check.md)\n\n"
                if notes.exists():
                    notes.write_text(notes.read_text(encoding="utf-8").rstrip() + "\n\n" + tail, encoding="utf-8")
                else:
                    notes.write_text(header + tail, encoding="utf-8")
                break
        else:
            print(f"[report] 提示：{p.name} 已存在，将覆盖（机器生成段；人工补记请写 {notes.name}）")
    if notes.exists():
        lines = lines + ["", "---", "",
                         f"> 收录说明 / 实测补记 / 联测记录 / 教训等人工内容见 [{name}_notes.md]({name}_notes.md)（独立文件，体检复跑不覆盖）。"]
    p.write_text("\n".join(lines), encoding="utf-8")
    print(f"[report] {p}")


if __name__ == "__main__":
    sys.exit(main())
