# -*- coding: utf-8 -*-
"""G 组骨架：快照协议与凭证纪律（M1L-G-01~04，QA-M1-LIB-001 v1.5）。

注：sys.path.insert(HERE) 为测试工程内部引用（同 B 组骨架注），
不违反 M1L-A-02（其断言对象是交付示例，非测试脚本自身）。

用法：python tests/m1/qa_m1_g_snapshot.py [--case G-01]
契约冻结前 → 探测不到契约面如实「待验证」；探测到但断言体未实现也记受阻（防空判）。

断言体设计（TODO(冻结) 落码）：
  G-01 四锚点：读 .simrec 落盘文件（最终载体纪律，不看 stdout）——
       ①xfrc len==7*len(bodies) 且首 7 元 == [0,0,0,1,0,0,0]（world 恒等）；
       ②同 revision scene 重放幂等（消费两次状态哈希一致）；
       ③编辑前后既有 body id 映射逐一相等；
       ④双引擎 .simrec 喂同一回放器均成功且逐帧字段齐全。
  G-02 运行时编辑：暂停→add_object→继续；qpos/qvel/ctrl 按名逐字段比对零丢失；
       revision 单调 +1；负向：删除 body 后新增 body 不得复用旧 id。
  G-03 噪声对偶：关=基线哈希 bitwise；开=同种子两次一致；开→关=回到基线哈希。
  G-04 凭证分离：时间戳凭证只增（重跑前后文件清单 diff 只增不减）；
       删机器产物可重建 / 凭证不可重建；苏算子框架已知失败用例注入必 FAIL。
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from qa_m1_common import ResultLog, require  # noqa: E402

OUT = os.path.join(HERE, "m1_run")

CASE_DEPS = {
    "G-01": ("package", "simrec", "sim_run"),
    "G-02": ("package", "runtime_edit"),
    "G-03": ("package", "noise_pkg"),
    "G-04": ("package",),  # 凭证抽查另需苏算子框架路径，冻结后回填
}


def run_case(cid):
    log = ResultLog(f"M1L-{cid}", OUT)
    if not require(log, *CASE_DEPS[cid]):
        return log.finalize()
    log.blocked("契约面已探测到但断言体待契约冻结后实现（防骨架空判）")
    return log.finalize()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", choices=list(CASE_DEPS), default=None)
    args = ap.parse_args()
    codes = [run_case(c) for c in ([args.case] if args.case else CASE_DEPS)]
    sys.exit(1 if 1 in codes else (2 if 2 in codes else 0))