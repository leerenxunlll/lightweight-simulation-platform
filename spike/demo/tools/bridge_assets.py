# -*- coding: utf-8 -*-
"""演示侧桥接：给 .simrec 首行 scene 补 assets 表（mesh 名 → GLB url）。

背景（事实，非猜测）：lulusim 当前录制出口的 `scene.assets` 为 []（艾皮安 b10 数据面
未落 assets 出口）。视口要加载 17 个 so101 零件 GLB 才能把机械臂画出来——a4 视口
`_makeGeom('mesh')` 找不到 `assets` 里的 `{name,url}` 时会走 asset_missing 分支跳过该 geom。

**本脚本是演示侧桥接，不是协议口径**；正式数据面由艾皮安 assets 出口承接。
两侧共用的结构（我已发消息与艾皮安对齐）：

    assets: [{
      asset_id: "so101",
      license: "Apache-2.0",
      license_url: "https://github.com/TheRobotStudio/SO-ARM100/blob/main/LICENSE",
      meshes: [{ name, url, triangles }]      # name 必须 == geom.mesh 里的字符串
    }]

url 约定：`glb/<短名>.glb`（短名 = mesh 名最后一段，如 `arm/base_so101_v2` → `base_so101_v2`）。
演示目录不入库 GLB（与 a4 同口径），由 serve.mjs 把 `/glb/*` 映射到
`spike/asset-convert/out_so101/glb/`（可用环境变量 DEMO_GLB_DIR 覆盖）。

运行：
  python tools/bridge_assets.py
  # 可用 --glb-dir 指向其它资产输出目录（如 out_so101_g4）；默认 out_so101
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(DEMO))       # 仓库根（spike/demo → spike → 根）
DEFAULT_GLB_DIR = os.path.join(ROOT, "spike", "asset-convert", "out_so101", "glb")
SIMREC = os.path.join(DEMO, "fixtures", "grasp.simrec")


def build_assets(scene: dict, glb_dir: str) -> tuple[list[dict], list[str]]:
    """从 scene.bodies 的 mesh geom 反推 assets 表；返回 (assets, 缺失清单)。"""
    seen, meshes, missing = set(), [], []
    for b in scene.get("bodies", []):
        for g in b.get("geoms", []):
            if g.get("kind") != "mesh":
                continue
            name = g.get("mesh")
            if not name or name in seen:
                continue
            seen.add(name)
            short = name.split("/")[-1]
            if not os.path.isfile(os.path.join(glb_dir, short + ".glb")):
                missing.append(short)
                continue
            meshes.append({"name": name, "url": f"glb/{short}.glb", "triangles": 0})
    assets = [{
        "asset_id": "so101",
        "license": "Apache-2.0",
        "license_url": "https://github.com/TheRobotStudio/SO-ARM100/blob/main/LICENSE",
        "meshes": meshes,
    }]
    return assets, missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb-dir", default=os.environ.get("DEMO_GLB_DIR", DEFAULT_GLB_DIR))
    ap.add_argument("--simrec", default=SIMREC)
    ap.add_argument("--check-only", action="store_true", help="只报告缺失，不写回文件")
    args = ap.parse_args()

    with open(args.simrec, encoding="utf-8") as f:
        lines = f.read().splitlines()

    scene = json.loads(lines[0])
    assets, missing = build_assets(scene, args.glb_dir)
    n = len(assets[0]["meshes"])
    print(f"glb_dir = {args.glb_dir}")
    print(f"mesh 引用 {n} 个，缺失 {len(missing)} 个" + (f"：{missing}" if missing else ""))
    if missing:
        print("缺失的 GLB 会让对应零件不显示（视口走 asset_missing 分支）——请检查 "
              "spike/asset-convert/out_so101/glb/ 或用 DEMO_GLB_DIR 指定", file=sys.stderr)
        return 1
    if args.check_only:
        return 0

    scene["assets"] = assets
    lines[0] = json.dumps(scene, ensure_ascii=False, separators=(",", ":"))
    with open(args.simrec, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print(f"assets 写入完毕：{n} 个 mesh → {args.simrec}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
