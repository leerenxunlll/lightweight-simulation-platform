# -*- coding: utf-8 -*-
"""L3 传感器封装：统一 read(name) 带量纲（camera/contact/gray/range）。

M1a：传感器经 Scene.mount_sensor 声明、后端实现、Sim.read_sensor 读取；
本模块的独立封装类（Camera/Touch/RangeScan）M1b 补齐。
量纲约定：touch=N、framepos=m、gray=0..1（0=黑线）、camera=uint8 RGB。
"""