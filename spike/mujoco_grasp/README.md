# MuJoCo 抓方块 demo（M0 spike③）

验证 MuJoCoCore 路线的接触抓取链路：桌面 + 40mm/60g 方块 + **自建简易平行夹爪**（内联 MJCF，未用 Menagerie 资产——避免网络下载依赖，如实说明；Robotiq 2F-85 收录属 M1 资产库任务）。

## 运行

```bash
python spike/mujoco_grasp/grasp_demo.py
```

依赖：`spike/requirements.txt`（mujoco==4.2.0 / numpy==2.6.0，已实测组合）。
流程：下降→闭合→提升→保持 5s，断言不滑落；种子 0–9 共 10 次（方块初始 ±3mm/±5° 扰动）。
输出：`spike/reports/grasp-report.md`（实测数据+调参记录）；退出码 0 = 10/10。

## 实测结论（详见报告）

- **成功率 10/10**，保持期漂移 <0.001mm，单次墙钟 ≈0.13s（仿真 10.5s，≈82× 实时）。
- **关键工程经验**：默认软约束参数下首版 0/10（夹持力不足/两指不对称/静摩擦蠕滑 ≈0.5mm/s）。修正 = 提高伺服增益 + 收紧 equality + **noslip_iterations=20**（MuJoCo 官方抗蠕滑求解器）。该配置必须固化进 M1 MuJoCoCore 默认场景参数。