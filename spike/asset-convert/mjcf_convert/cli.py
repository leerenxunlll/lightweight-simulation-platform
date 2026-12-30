# -*- coding: utf-8 -*-
"""mjcf_convert CLI（a5 工程化入口，与库入口 convert() 同一实现）。

用法（与预验证原型 convert_mjcf.py 参数兼容）：
    python -m mjcf_convert <model_dir> <out_dir> [--asset-id X] [--license Y]
        [--include-group4] [--keyframe 0] [--no-render] [--cache-file cache.json]

--cache-file：内容寻址缓存清单。键未变则跳过转换（exit 0 打印 SKIP），
供资产管线（艾皮安 a3/b7）批量入库时避免重复转换。
"""
import argparse
import json
import os
import sys

from .converter import convert, ConvertError, find_scene_xml, compute_cache_key


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mjcf_convert", description="MJCF → three.js 渲染资产出口（A13 编译帧红线）")
    ap.add_argument("model_dir")
    ap.add_argument("out_dir")
    ap.add_argument("--keyframe", type=int, default=0)
    ap.add_argument("--include-group4", action="store_true",
                    help="白名单导出 group4 碰撞功能件，另列 functional_* 统计不占 A9/A10")
    ap.add_argument("--asset-id", default=None)
    ap.add_argument("--license", default="BSD-3-Clause")
    ap.add_argument("--license-url", default="")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--cache-file", default=None,
                    help="缓存清单 JSON 路径；键未变跳过转换（内容寻址，依赖文件 sha256）")
    args = ap.parse_args(argv)

    try:
        if args.cache_file:
            model_dir = os.path.abspath(args.model_dir)
            src = find_scene_xml(model_dir)
            key = compute_cache_key(model_dir, src, include_group4=args.include_group4,
                                    keyframe=args.keyframe)
            cache = {}
            if os.path.isfile(args.cache_file):
                cache = json.load(open(args.cache_file, encoding="utf-8"))
            entry = cache.get(os.path.abspath(args.out_dir))
            if (entry and entry.get("cache_key") == key
                    and os.path.isfile(os.path.join(args.out_dir, "stats.json"))):
                print(f"SKIP（缓存命中 cache_key={key[:16]}…）{args.out_dir}")
                return 0
        result = convert(args.model_dir, args.out_dir,
                         asset_id=args.asset_id, license_id=args.license,
                         license_url=args.license_url, include_group4=args.include_group4,
                         keyframe=args.keyframe, render=not args.no_render)
        if args.cache_file:
            cache = {}
            if os.path.isfile(args.cache_file):
                cache = json.load(open(args.cache_file, encoding="utf-8"))
            cache[os.path.abspath(args.out_dir)] = {
                "cache_key": result.cache_key,
                "asset": result.stats["asset"],
                "A9_triangles_instanced": result.stats["A9_triangles_instanced"],
                "A10_render_geoms_total": result.stats["A10_render_geoms_total"],
            }
            json.dump(cache, open(args.cache_file, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        return 0
    except ConvertError as e:
        print(f"CONVERT FAIL: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())