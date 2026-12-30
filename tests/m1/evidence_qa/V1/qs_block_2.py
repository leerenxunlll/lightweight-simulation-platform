# 【待 #37 落地后可运行——现在跑会 AttributeError】
import lulusim

scene = lulusim.Scene()
scene.add_quad("drone", pos=(0, 0, 0.5), target=(0, 0, 1.2))  # MuJoCo 真动力学资产（asset_id="quad"），auto 路由 MuJoCo
sim = lulusim.Sim(scene)

# 四转子推力，单位牛顿 N（每电机 ctrlrange 0..6N，超限自动 clamp）：
sim.robot("drone").set_ctrl({"t1": 1.5, "t2": 1.5, "t3": 1.5, "t4": 1.5})
# 悬停/航点闭环 helper 用法与预期输出：待合入后按 examples/quad_hover.py 实测回填
# 姿态/位置读取：read_state() 的 qpos 中 drone 段 7 维（命名见 sim.scene_message()["qpos_layout"]，勿裸切）
