# m1/vendor — dev/ai-pian 资产只读导出（不入库）

T4 车臂组合测试依赖艾皮安平台增强资产（so101_platform.xml 含 tcp site / home
keyframe / sts3215 执行器），及其引用的第三方 STL mesh（vendor/robotstudio_so101/
assets，合计 69M，按项目大文件原则不入 dev/yan-api）。

复现导出（在任意含 origin 的克隆中执行）：

    mkdir -p user-tests/m1/vendor
    git fetch origin dev/ai-pian
    git archive FETCH_HEAD assets | tar -x -C user-tests/m1/vendor

导出基线 commit：**e5ede9e**（dev/ai-pian，2026-12-30）。
XML 本体（so101_platform.xml，20K）如需脱离 vendor 单独留档，可 `git add -f` 并注明理由。
