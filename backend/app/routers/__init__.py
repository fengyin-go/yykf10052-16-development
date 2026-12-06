"""业务路由汇总：交接包固定路径先注册，通用资源动态路由兜底。"""
from __future__ import annotations

from app.routers import handoff, resource

ROUTERS = [handoff, resource]
