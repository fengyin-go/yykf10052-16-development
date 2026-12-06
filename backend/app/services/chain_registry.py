"""末端入册台账：只提供查询与统计，写入由交接包领域服务统一办理，保证链规则不被旁路。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class ChainRegistryService(BaseModuleService):
    MODULE = "chain_registry"
    ENTITY = "入册末端"
    OPERATION_TERM = "末端入册"
    LIST_FIELDS = [
        "入册编号", "链键", "根证书号", "中间证书号", "末端证书号",
        "采纳版本", "来源交接包号", "受理包号", "末次来源包号", "状态",
    ]
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER = ["待补件", "可入册", "入册中断", "已入册"]
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        return None, ["入册末端只能通过交接包导入/补件办理，不接受手工登记"]

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        return None, "入册末端的状态流转由交接包办理接口统一执行"
