# 净室重建裁定 + 前后端对齐核查 + 资产入库终审 checklist（CTO·2026-12-31 夜急件）

> 老板 22:06 质量事故定性开工令三件套。全部结论基于 main@79d517f bare fetch 实测，非转述。

## 一、前端净室重建技术裁定（对钱端方 v2 骨架：**批准方向，修正载体**）

1. **三条铁律照旧不动**（ARCH-ED-001 §1 已批合 main）：scene JSON 单一真源 / 编辑态不持引擎 / 模板展开 B 案。v2 骨架与此零冲突。
2. **批准但必须修正一处**：钱设计稿（v2-editor-design-notes.md:5）现口径「页面载体=spike/demo/hero.html@d73aec2 系」=**在旧壳上原地演进**——这正是老板定性「缝合怪」的载体本身（hero.html 705 行单文件，check_hero 63 断言全部绑在该载体）。裁定：**V2 页面必须新建独立文件（spike/editor/v2.html 或等价新目录），hero.html 冻结为 V1 演示基线只读**。
3. **净室红线（可机器判）**：v2.html 及其全部 js/css 模块 **0 import/0 iframe/0 fetch 引用 hero.html 系文件**；window.__hero 等旧全局禁读禁写。验收判据=门禁加一条负向断言（配阳性对照，纪律条四）：`grep -rE "hero" spike/editor/` 必须 0 命中，扫描前先注入必中探针。
4. **允许复用的只有三样**（协议与数据面，非代码面）：/api/presets 注册表契约、WS state 帧协议（realtime-contract v0.2）、scene JSON schema——这三样是前后端契约，重写页面本就该消费它们，不构成「抄旧代码」。
5. check_hero 63 断言的**判据语义**迁 v2（重写不迁移），演示页运行态断言面不降级。

## 二、前后端对齐核查（错位点清单，发艾/钱）

| # | 错位点 | 实测证据 | 处置 |
|---|---|---|---|
| A | **资产注册表 ≠ preset 出口**：`lulusim/assets/__init__.py` 收 so101/ur5e/xarm7/rebot_devarm/tb3 五件，`live.py:612 PRESETS=("so101","track","quad")`——ur5e/xarm7/devarm/tb3 **有资产无出口**，前端货架永远看不到 | 两文件 grep 对读 [实测] | 钱 v2 货架数据源改读 assets 注册表面（新端点 `api/assets` 归波 1），禁再接 PRESETS 当资产清单 |
| B | **quad「两根木棍」定性坐实**：assets/quad_platform.xml 全 76 行无 mesh，arm1~4=capsule size=0.008 细棍——**物理签名真（0.82kg 与 physics_signature 锚一致）、外观伪造**。前端把它与 so101（真 mesh 臂）并排进「官方资产」=体验事故 | xml 亲读 [实测] | V2-a 开源替换首位=x500（TB3 已入库 7.7MB STL 为真）；替换前 quad 卡面加「占位模型」标注（产品文案归许，判据见条三 checklist） |
| C | **STL→GLB 链路空窗**：assets 面 tb3 是 vendor/*.stl，`_DEFAULT_MESH_URL_PREFIX="glb/"`，但 hero/live 两页 grep **零 glb/mesh 消费面**——入库了真模型，前端渲染路径不存在 | grep [实测] | 归艾：port/convert 管线补 STL→GLB 步骤；归钱：v2 消费 scene.assets 短名约定（tb3/burger_base→burger_base.glb）——此即 R3/R5 已预告的跨面命名契约，归属裁定：短名→GLB 文件名映射归**资产管线侧**（艾）定契约，前端只读 |
| D | 老称清洗账面归一：index/live/hero 运行态 0/0/0 三方已核（严 b46f768 轮），**无新缺口**；但 v2 新页面从第一天就要走「零老称字面量」纪律，勿再补洗 | QA 轮引用 | 并入条一第 3 点门禁 |

## 三、资产入库终审 checklist（port_urdf/开源批量通道，十行）

```
1 出处三件套：vendor/<org>/<repo> 实路径 + LICENSE 原文逐字在场 + manifest 条目(repo/commit/逐文件 sha256)——缺一不收
2 SPDX 只认确证：_license_spdx 判不出抛错不猜（现行为 [实测] assets/__init__.py:59），禁手写许可证字段入 manifest
3 物理签名锚：入库跑 scripts/ac_h1_anchor.py:physics_signature()（唯一取数口，纪律已批），质量/ctrlrange/电机数三字段记入 manifest 随件行
4 渲染缩略图目检：离屏渲一张 + 人工过目「不像木棍」；缩略图入 evidence 目录，无图不收
5 URDF→MJCF 强制校验（非文档提醒）：visual-only mesh 静默丢弃=port_urdf.py 报错项；caster/被动关节接地 NaN 扫描
6 未知 params 白名单：CarParams 静默过滤面 [实测 simplecore/backend.py:65]——入库件 params 必须逐键在白名单，否则编辑器面板无控件=死参数
7 schema 兼容：未知实体 kind raise——入库 MJCF 不得引入新 kind；跨引擎（simplecore 面）资产须双端可载或显式标 engine-only
8 引用面锚定：验收凭证引用一律三查（is-ancestor/ls-tree/全路径+grep 原文，纪律条五）；测试报告引用 hash 先 cat-file
9 回滚面：入库笔独立 commit（资产+manifest 同笔），禁与代码功能混笔；出问题 revert 单笔即可
10 批次收口：全量回归 tests_lulusim 绿 + physics_signature 对账锚点无漂移，双数贴队首
```

批量入库（今晚艾的 Menagerie 批量）**按 1/2/5 逐件过闸，3/4 随件产出**——第 10 条批次收口不过，整批不入。

——高见远 · 22:40
