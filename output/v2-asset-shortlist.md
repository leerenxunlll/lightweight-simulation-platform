# V2 资产库收录候选清单（0-B 弹药 · 许清楚预筛）

- 2026-12-31 · 供艾皮安评审单开工用；许可列=仓库级已核实（12-31 联网），**网格/纹理层按纪律逐资产复审后才能上架**（同 PRD v3.0 myCobot 注法）
- 优先序=建议，转换阻力判断归艾皮安；每款附「找源耗时」已替评审人省掉

## 小车（15:58 定案：成熟开源整车一款即可）

| 候选 | 源 | 许可 | 现成格式 | 备注 |
|---|---|---|---|---|
| **TurtleBot3 Burger（首推）** | ROBOTIS-GIT/turtlebot3 → `turtlebot3_description` | Apache-2.0（ROS Index 实证，12-01 维护中） | URDF+mesh 全 | 经典循迹车心智；Burger/Stop/Waffle 三代可选；社区仿真实例海量（对照验证方便） |
| 备选：hector-models | SimLab ETH 等 ROS 生态车包 | BSD 系 | URDF | 造型偏科研平台，辨识度弱于 TB3 |

- 自纠记录：v0.3 曾转述「Menagerie 有现成参照」——12-31 逐目录实核**Menagerie 无车**，该说法作废（7bde3a5 留痕）。

## 无人机（换脸 1~2 款）

| 候选 | 源 | 许可 | 现成格式 | 备注 |
|---|---|---|---|---|
| **x500（首推 → 定案）** | PX4/PX4-gazebo-models | **BSD-3-Clause（文件级已核：`models/x500/LICENSE`，Rudis Labs 2022——艾皮安读正文，比仓库级更硬）** | SDF+mesh | PX4 官方维护、参数化四旋翼基准机；与 V1 quad 的 4×2 桨布局同构，控制映射改动小；**体积实测：剔除电池 NXP-HGD-CF.dae（占 92%）后核心 zlib ≈0.46MB**（入库省钱发现） |
| ~~Iris（次推）~~ **更正：源不实，降「换仓库再议」** | ~~同上仓库~~ **clone 实核：PX4-gazebo-models 的 models/ 35 项无 iris**（x500 十变体/omnicopter/omniquad/standard_vtol/r1_rover 在，iris 不在；iris_prop 只是他机桨文件名）。真身在旧仓 PX4/PX4-SITL_gazebo-classic 系，**未核** | 待查（需换仓库） | SDF+mesh | **S4 留痕：本行「Iris 源=同上仓库」系我转述未核的断言（今日第二例同族，前例=小车 Menagerie），由艾皮安 fbdae3f clone 逐目录实核推翻**；若老板/后续仍要第二款机，先补源核实再谈工时，不硬凑 |
| 备选：ethz-asl/mav_simulator 系 | asctrc/hummingbird 等 | BSD 系 | URDF | 外形偏实验室风格 |

- ~~注意：PX4 仓库内个别模型 mesh 自带独立版权声明（历史上 Iris 网格源自第三方），收录时按 mesh 文件头复审，不过关就换 x500 保平安。~~ → **升级为「x500 一款定案」**（艾皮安建议，理由更硬：文件级 BSD-3 在手+体积可控+桨布局同构；原「Iris 复审不过退回 x500」预案随 iris 无源作废）。换款仍需 mesh 文件头复审纪律不变。
- 换脸≠换物理：运动规则仍走我们 V1 的 quad 动力学（4 推力通道+惯量参数），替换的只是外观 mesh 与几何体——艾皮安转换时把质量/惯量对齐现 quad 参数表（0.82kg 锚点），**AC-H1 悬停 2.42cm 判据换脸后必须复跑**（这条我盯）。

## myCobot 预研（列候选不列死）

- 源已核：elephantrobotics/myCobot（Apache-2.0 主库）+ mycobot_ros（BSD-3，附 280/320/mechArm/myPalletizer 全系 URDF 清单含夹爪/吸泵变体）。
- 预研三问**已回填（艾皮安实测，fbdae3f@b47790a）**：
  ① 第一卡点——**不是 transmission（我与艾皮安共同预判，实测双双推翻，S4 留痕）**：真身=**mesh 引用路径与仓库布局不一致**（URDF 写 `urdf/mycobot/jointN.dae`、实际在 `urdf/mycobot/mesh/linkN.dae`，按声明路径 curl 全 404）+ **全链无 `<inertial>` 段**（六臂零质量，须自建惯量表对齐真实 1.5kg 级参数）+ collision 是 mesh 建议降基元近似；xacro 展开非新卡点（TB3 已趟同类）。
  ② 体积：280 m5 核心 7 dae 未压 13.55MB → zlib 估 3~5MB；**全系警惕 .dae ≈173MB（jetsonNano 单文件 47MB）——收录必须 LOD+「清单进包、内容拉取」，不能整包进 wheel**。
  ③ 差异化（技术侧原话，产品文案我接）：**英雄栏唯一「真实可买的百元级六轴臂+官方 ROS 描述」双属性**——SO101 偏开源教育、Rebot 偏国产复刻，myCobot 撑「仿真调好的关节角直接下发真机」闭环叙事；一仓库覆盖全系=后续扩面成本最低来源。首批坑位值不值，这句子就是老板看的那句。
- 扩充候选 +1 采纳：艾皮安报 **r1_rover**（PX4-gazebo-models，阿克曼/差速地面车）为小车第二候补——与无人机同仓库同许可体系，边际成本低，并入下方阵容建议的扩充池。

## 英雄栏阵容建议（拍板⑧「可提候选」通道，待老板过）

首发五=老板已批（SO101/Rebot/myCobot*/TB3 小车/换脸无人机，*myCobot 以预研结论定去留）。
扩充候选（我产品侧提名，理由=赛题覆盖）：①UR5e（已收录未上栏——工业臂场景，电赛非必需但教学吸睛）②xArm7（已收录未上栏）③第二轮式机器人（巡检叙事，开源有源可查后再报）④夹爪变体作为配件非英雄。零新增收录成本的两款（UR5e/xArm7 已在包）建议直接进英雄栏，只花前端立绘+简介文案的成本。

*诚实声明：许可列核到仓库级（12-31 联网，来源 ROS Index/GitHub 镜像多源一致），mesh 级复审是艾皮安收录流程的固定闸门，本表不越权判「可上架」；体积均「待实测」——四栏评审单第四栏填数为准。*
