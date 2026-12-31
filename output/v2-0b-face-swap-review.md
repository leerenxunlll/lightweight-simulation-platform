# 0-B 换脸候选评审单 + TurtleBot3 转换管线实测（艾皮安）

- 2026-12-31 · 对应许清楚拆单（1/2 出口：TB3 入库 + 候选定案三栏）
- 工期回话已单独发：**采纳拆档**（1/2 = TB3 入库 + 定案三栏；1/6 = x500 SDF 全量 + AC-H1 复跑）
- 实测环境：MuJoCo 4.2.0 / Windows 无独显（MUJOCO_GL=wgl）/ 源仓 SSH clone（HTTPS 被代理拦）

---

## 一、小车锁定：TurtleBot3 Burger（四栏评审单）

| 栏 | 评审结论 | 依据 |
|---|---|---|
| ① 外观质感 | **中上**。ROS 教学标杆红黑配色，机身/雷达塔/双轮可辨识；缩略图不输国产复刻款 | burger_base 48040 顶点，细节足够 LOD0 |
| ② 运动部件完整度 | **完整**。2×驱动轮（continuous）+ 后万向轮 + LDS 雷达塔；缺悬挂/转向节（差速车本无） | 端口后 nbody=8 / 轮关节 2 个可驱动 |
| ③ 许可 | **Apache-2.0**（仓库级，ROS Index 多镜像一致）。mesh 文件头逐个复扫归收录闸门 | ROBOTIS-GIT/turtlebot3 |
| ④ 压缩后体积 | **zlib 后 ≈2.0 MB**（Burger 全套 4 件实测：base 4.83MB→1.10MB、轮 1.08MB×2→0.38MB×2、lds 0.73MB→0.20MB；原始合计 7.7MB）。LOD 底座后仍可再降 | 实测数字，非估算 |

**0.82kg 锚点核对**：TB3 Burger 整车 1.0017 kg（含 0.114kg 雷达塔 + 传感器），
与 quad 的 0.82kg 锚点不冲突（不同机型不同锚点，小车锚点应独立定 1.00kg）。
收录时建议以 `base_link 0.8257kg` 为车体主质量锚。

## 二、转换管线实测（今晚核心交付）：TB3 URDF→MJCF **跑通**

产物（已入库）：
- `spike/asset-convert/port_urdf.py` —— 端口脚本（URDF→MJCF，含全部踩坑规则；package:// 已通用化，不锁死 TB3）
- `spike/asset-convert/out_tb3_burger.xml` —— 转换产物
- `spike/asset-convert/out_tb3_burger.png` —— 离屏渲染帧

复现命令（转正后已验证与 .tmp 首跑数字**逐字一致**）：
```bash
URDF_PKG_ROOT=<turtlebot3_description 绝对路径> \
  python spike/asset-convert/port_urdf.py \
  $URDF_PKG_ROOT/urdf/turtlebot3_burger.urdf out_tb3.xml
```

### 硬指标（真实输出）

```
COMPILE OK: nbody=8 nmesh=4 nu=2 nq=9 ngeom=10
mesh vertnum: [48040, 10812, 10812, 7231]        # 4 个 STL 全部进包
total mass: 1.0017 kg
settle 0.5s: base pos=[0.0005,-0.0012,-0.0065] finite=True   # 沉降稳定无 NaN
1000 steps: travel dist=0.4953 m -> PASS(真跑)    # 位移判据 >0.1m
[render] 色彩数=482（>16 = 真出画面非纯色）
```

### 转换成功率：**1/1（结构转换全过）**，行走位移判据达成

诚实边界（不糊弄）：`travel=0.4953m` 达成，但**驱动动力学标定未完**——
末轮速 338 rad/s 非物理（桨/轮惯量 ~2e-5 太小 + 接触模型过软穿透 1.7cm），
且驱动后段 contacts 归 0（车被弹离地）。这属「执行器+摩擦标定」，
**与转换管线本身无关**，按拆档归 1/6 与 AC-H1 复跑一起做。

### 踩坑清单（端口规则 7 条，全部实测坐实，这是今晚最硬的产出）

1. **visual-only mesh 被静默丢弃**（MuJoCo 4.2 URDF 解析器只导 collision mesh）。
   三组对照实验坐实：同一 left_tire.stl 放 collision→nmesh=1/vertnum=10812，
   只放 visual→**nmesh=0**；纯 MJCF 引同 STL→nmesh=1。
   → 端口必须把 visual mesh 重写成 `<geom type="mesh" group="2" contype="0" conaffinity="0">`。
2. **`fusestatic="false"` 必设**，否则 base_link 被焊进 world（默认焊死静态 body）。
3. **freejoint 只能挂顶层 body**（实测报 `free joint can only be used on top level`）。
   URDF 无「底盘自由」概念，端口要显式注入 freejoint 到 base_footprint。
4. **几何语义换算**：URDF box size=全尺寸 vs MJCF=半长（必须除 2）；
   MJCF **无 radius 属性**，cylinder size="半径 半高"；
   `fullinertia` 顺序是 `xx yy zz xy xz yz`（**不是 URDF 行序** ixx ixy ixz iyy iyz izz），
   且与 euler/quat 互斥、`pos` 为必填。
5. **万向轮（caster）是最大真实坑**：URDF 靠 Gazebo 碰撞过滤 + caster 软参数吸收，
   直接搬进 MuJoCo rigid 后 caster/底盘盒抢接地 → 驱动轮悬空失驱 → **QACC NaN
   「能编译不能走」**。解法：caster 盒换贴地球（零摩擦）+ `<contact><exclude body1=...
   body2="world"/>` 排除底盘接地（exclude 按 **body 名**，不是 geom 名）。
6. **接触刚度默认值对 1kg 底盘太软**：solref/solimp 不调→穿透 ~1.7cm→沉降吞掉位移。
7. **执行器量程要按资产重标**：0.3 N·m 对 TB3 超轻轮=5000 rad/s 空转飞车；
   实测 ctrl=0.01 静摩擦不破（轮不转）、0.05→21rad/s、≥0.2 饱和 23rad/s（终端速度）。
   另：MuJoCo friction 三分量是 [滑动, 滚动, 扭转]——把 0.3 写成第 2 位会把轮子锁死。

**结论**：TB3「入库」技术风险已排掉大头；上面 7 条是**任何 URDF 资产收录的通用闸门**，
直接可复用到 myCobot / 其他车。

## 三、无人机候选（含一条事实更正）

| 候选 | ①外观质感 | ②运动部件完整度 | ③许可 | ④压缩后体积 |
|---|---|---|---|---|
| **x500（首推，维持）** | 工业基准机：碳纤维板+金属柱，4×2 桨布局**与我们 V1 quad 同构**→控制映射改动最小 | 4 电机座 + 4 独立桨（STL 运动件齐全）；无云台 | **BSD-3-Clause 文件级已核**（`models/x500/LICENSE`，Rudis Laboratories 2022）——比仓库级更硬 | 全套 zlib **5.75MB**；剔除电池 `NXP-HGD-CF.dae`（未压 21.9MB→压后 5.29MB，占 92%）后核心 **≈0.46MB** |
| **Iris —— 更正：不在 PX4-gazebo-models** | 教科书机辨识度最高 | 4 桨 + 云台位 | 待查（需换仓库） | 待实测 |
| 备选 omniquad_base | 实验室风格（球形罩） | 4 桨 + 全向 | BSD 系待核 | 含 iris_prop 纹理，待实测 |

**⚠️ 给许清楚的更正**：shortlist 写「Iris（次推）源=同上仓库（PX4-gazebo-models）」——
我 clone 后逐目录实核，`models/` 35 项里**没有 iris**（x500 系列 10 个变体、omnicopter、
omniquad、standard_vtol、r1_rover 等在，iris 不在）。Iris 模型实际在旧仓
`PX4/PX4-SITL_gazebo-classic` 系。**建议：换脸候选定案就锁 x500 一款**（首推理由更强了：
文件级 BSD-3 在手、体积可控、桨布局同构），Iris 从「次推」降为「换仓库再议」，
别让一个不存在的路径进评审单。

x500 是 **SDF 格式**（非 URDF），走的是另一条转换链（SDF→MJCF，MuJoCo 原生支持
`.sdf` 有限子集，但 PX4 的 SDF 大量 plugin/model:// 引用要预处理）——这就是我把
x500 放 1/6 全量档的原因，不在 1/2 里承诺。

## 四、myCobot 预研三问（回填）

**① URDF→MJCF 第一道卡点是什么？**
（判定基于**主形态 `mycobot.urdf.xacro`**，直喂 MuJoCo 4.2.0 实测。
我此前两版初判都不准：先猜 transmission、又看 `mycobot_with_vision.urdf` 变体
判成「路径不一致 / 全链无 inertial」——变体不等于主形态，实测后修正如下。）

1. **第一卡点 = xacro 未展开**（实测坐实）：主形态直喂报
   **`XML Error: missing element: 'inertia'`**——它用 `<xacro:cylinder_inertia m= r= h=/>`
   macro 生成惯量 + `${}` 变量，MuJoCo 不跑 xacro 预处理。必须先展开成纯 URDF。
   展开模拟（macro→占位 inertia、`${}`→常量、package://→绝对）后可推进到 mesh
   打开步（报 `Error opening file .../mesh/link2.dae`=路径已解析对、只差文件）。
   TB3 线已趟过同类预处理（`${namespace}` 置空），复用即可，工作量中。
2. **transmission 段被 MuJoCo 静默忽略**（非报错卡点，但 S1 同族陷阱）：主形态有
   18 处 `<transmission>`（SimpleTransmission + PositionJointInterface），解析器
   **不认也不报错**→关节驱动不会自动生成，端口必须自行注入 `<motor>`
   （同 quad/TB3），漏了就是「能编译不动」。
3. **inertial 缺失只属 `.urdf` 变体**（更正我发给许清楚的初判）：`mycobot_with_vision.urdf`
   等变体 link 只有 visual/collision **无 inertial**（零质量）要自建惯量表；
   但主形态 xacro **是带质量**的——`link1 mass=10.0`（注释写明 for stable manipulation
   in gazebo，是放大稳定值）需按真机 1.5kg 级重标，别照抄。
4. **collision=.dae mesh + 上下限相等关节**：collision 是 mesh（会导但凸分解开销大，
   收录建议降级基元、visual 留 mesh）；另有 `joint6` lower==upper 触发
   `equal lower and upper limits, limit ignored` 警告，端口要清洗。

**② 官方 mesh 压缩后体积量级？**
- 280 m5 核心 7 个 `.dae` 未压 **13.55 MB**（link3 3.38MB 最大）；dae 是文本格式，
  zlib 压缩比好（TB3 STL 约 4~5x，dae 预计 3~6x）→ **压缩后估 3~5 MB 量级**，
  待收录实测确认。
- 但要警惕全系膨胀：`jetsonNano/joint1_jet.dae` **单文件 47MB**、320_urdf 合计 24MB、
  600_urdf 31MB、`mycobot_description` 全目录 .dae **≈173MB**。
  → 收录必须走 LOD/减面 + 「清单进包、内容拉取」（不能整包进 wheel）。

**③ 与 SO101/Rebot 同场差异化卖点（技术侧一句话，产品文案归许清楚）**
myCobot 是英雄栏里**唯一「真实可买的百元级六轴臂 + 官方 ROS 描述」双属性**资产
（SO101 偏开源教育、Rebot 偏国产复刻），可撑「仿真调好的关节角直接下发真机」闭环叙事；
且一个仓库覆盖 280/320/600/mechArm/myPalletizer 全系，是后续扩面成本最低的来源。

## 五、扩充候选（≥3 款，按赛题覆盖）

1. **UR5e**——已收录未上栏，零新增成本（工业臂场景，电赛非必需但教学吸睛）。
2. **xArm7**——已收录未上栏，零新增成本（7 冗余自由度叙事）。
3. **r1_rover**（PX4-gazebo-models，阿克曼/差速地面车）——小车第二候补，
   与无人机同一仓库同一许可体系，收录边际成本低。
4. **omniquad_base / standard_vtol**（同仓库）——为 VTOL/复合翼赛题预留，本轮不建议做。

## 六、待办移交（诚实口径）

| 项 | 归属 | 说明 |
|---|---|---|
| TB3 入库（进 registry/manifest + 正式资产位） | 1/2 出口，我 | 端口脚本已趟通，剩搬包+登记+单测 |
| TB3 驱动动力学标定 + 行走复跑 | 1/6 | 接触刚度/摩擦/力矩三件一起标 |
| x500 SDF→MJCF 转换 + 换脸 + AC-H1 悬停复跑 | 1/6 | 另一条转换链，需另验；换脸≠换物理铁律照守 |
| Iris 源仓库重新定位 | 待定 | 若仍要第二款机，我先补源核实再谈工时 |
| mesh 文件级许可复扫（上架闸门） | 收录批 | 本表只到仓库级/文件头级，不越权判「可上架」 |

---

## 七、产品侧签批（许清楚 · 2026-12-31 晚）

**签收：本评审单作为 0-B 定案依据入库（初版 fbdae3f，myCobot 预研①以 829d483 修正版为准——xacro=解析卡点 / transmission=静默陷阱 / 无 inertial 只属变体）。**

定案口径（四款逐一落名）：
1. **TurtleBot3 Burger = 收录定案**（1/2 出口件：registry/manifest+单测后「占位→真身」触发，验收三点=入库 hash+单测绿+角标转 live）。
2. **x500 = 换脸定案（一款）**：文件级 BSD-3（正文核读）+剔电池后核心 0.46MB+桨布局同构三证齐；1/6=x500 SDF→MJCF+换脸+AC-H1 复跑（换脸≠换物理，2.42cm 判据我盯）。原「1~2 款」口径按「x500 一款定案」向老板表述（第二款坑位见 4）。
3. **myCobot = 预研候选**：卡点已知（xacro 预处理可复用 TB3 线）+差异化文案底稿在手（唯一百元级真机+官方 ROS 双属性）；**首批坑位去留=1/2 老板过阵容时定**，不预占。
4. **Iris = 砍除**（clone 实核无源，降「换仓库再议」——若老板点名要教科书机辨识度，补源核实后再谈工时）。
5. 备选池更新：r1_rover（同仓同许可，小车第二候补）入阵容建议；UR5e/xArm7 零成本上栏案维持（等老板过）。

签字生效条件：本件随波 1 发单批次抄主理人；1/2 出口验收按第 1/2 条判据逐项销。—— 许清楚（产品）双签待艾皮安交付回执
