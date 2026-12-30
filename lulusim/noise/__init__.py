# -*- coding: utf-8 -*-
"""硬件非理想参数包（FR-27，苏算子 b9 实现 / M1c c2 完整交付）。

注入点已预留（高见远批准，位置须 b9 契约与苏算子会签）：
  - backends.simplecore.backend._Session.noise_hook
  - backends.mujoco.backend._Session.noise_hook
默认 None；None 路径与无 hook 比特级一致（苏算子 a6 负向对偶验收）。
"""