# -*- coding: utf-8 -*-
"""B 组骨架：四步工作流纯 API（M1L-B-01~06，QA-M1-LIB-001 v1.5）。

注：下方 sys.path.insert(HERE) 是**测试工程内部**引用公共骨架模块，
不违反 M1L-A-02——A-02 的断言对象是「pip 交付物与官方示例零内部路径」，
测试脚本自身不在该断言范围内（架构师终审确认，2026-12-30）。

用法：python tests/m1/qa_m1_b_workflow.py [--case B-01]
契约冻结前运行 → 全部如实输出「待验证」（探测不到 L5 契约面）。
冻结后：按唯一签名替换 probe_semantic 为直接 import 调用，补齐 AAA 断言体。

各用例断言体设计（骨架内以 TODO(冻结) 标注，方法学已定）：
  B-01 建场地：add_ground/table/track 纯 API（AST 断言脚本零 XML 字符串）→
       save→load→步进 N 步 vs 不间断 N 步状态哈希一致（D-02 阶段二联动）。
  B-02 放机器人：place_robot 小车+真实臂同世界；编译前后 opt.noslip_iterations/
       impratio/cone 逐字段比对（G1 静默丢参数抽查）；命名空间无歧义断言。
  B-03 传感器读真值：灰度读数 vs 几何解析距离交叉核对 ≥200 帧 0 不一致
       （复用 M0 qa_trk_verify 的 lag=1 口径与解析距离函数）；touch vs m*g；
       相机 PNG 唯一色数 >【建议 100，可调】。
  B-04 端到端：T1 自建赛道完赛（横向偏差≤半线宽，lap API 判定）+
       T2 抓放落点 ≤15mm 零掉落（复用 yan-api user-tests 任务定义，改走平台 API）。
  B-05 sim.run(record=) 产物含确定性清单字段（引擎/种子/版本/参数）；回放哈希一致。
  B-06 同一脚本双引擎跑：接口零改动；SimpleCore 接触任务显式禁用/警告断言
       （捕获声明的异常或警告事件；静默假结果=FAIL）。
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from qa_m1_common import ResultLog, require  # noqa: E402

OUT = os.path.join(HERE, "m1_run")

CASE_DEPS = {
    "B-01": ("package", "build_ground", "build_table", "build_track", "save_load"),
    "B-02": ("package", "place_robot"),
    "B-03": ("package", "mount_sensor", "sensor_read"),
    "B-04": ("package", "place_robot", "sensor_read", "lap_api", "servo_to_pose"),
    "B-05": ("package", "sim_run"),
    "B-06": ("package", "sim_run"),
}


def run_case(cid):
    log = ResultLog(f"M1L-{cid}", OUT)
    if not require(log, *CASE_DEPS[cid]):
        return log.finalize()
    # TODO(冻结): 契约面已探测到——在此落真实 AAA 断言体（见模块 docstring 设计）。
    # 骨架阶段即使探测命中也不判 PASS：断言体未实现，如实记受阻。
    log.blocked("契约面已探测到但断言体待契约冻结后实现（防骨架空判）")
    return log.finalize()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", choices=list(CASE_DEPS), default=None)
    args = ap.parse_args()
    codes = [run_case(c) for c in ([args.case] if args.case else CASE_DEPS)]
    sys.exit(1 if 1 in codes else (2 if 2 in codes else 0))