"""证书链交接包导入与入册路由。

固定路径必须先于通用资源路由注册：/api/handoff/import 等不能被
/api/{module}/{entry_id} 动态路径抢先匹配。
"""
from __future__ import annotations

from fastapi import APIRouter

from app.handoff_schemas import (
    ChainKeyPayload,
    HandoffResult,
    PackageImportPayload,
    ResumePayload,
    SupplementPayload,
)
from app.services import service_for

router = APIRouter(prefix="/api/handoff", tags=["证书链交接包"])


def _handoff_service():
    return service_for("handoff")


def _result(outcome: tuple) -> HandoffResult:
    data, message = outcome
    return HandoffResult(ok=data is not None, message=message, data=data)


@router.post("/import", response_model=HandoffResult)
def import_package(payload: PackageImportPayload) -> HandoffResult:
    """成组接收根/中间/末端三段链；同包号去重，缺件链进补件清单，齐备链单独准入。"""
    return _result(_handoff_service().import_package(payload.model_dump()))


@router.post("/supplement", response_model=HandoffResult)
def supplement_package(payload: SupplementPayload) -> HandoffResult:
    """机构补报新包且获批后，把其中证书纳入原受理包的受理边界。"""
    return _result(_handoff_service().supplement_package(payload.model_dump()))


@router.post("/chains/confirm", response_model=HandoffResult)
def confirm_chain(payload: ChainKeyPayload) -> HandoffResult:
    """末端入册确认：须带同一采纳版本的完整三段链，否则不能确认成功。"""
    return _result(_handoff_service().confirm_chain(payload.chain_key))


@router.post("/chains/downstream", response_model=HandoffResult)
def confirm_downstream(payload: ChainKeyPayload) -> HandoffResult:
    """下游证书确认：能否办理取决于本次实际受理边界内链是否齐备。"""
    return _result(_handoff_service().confirm_downstream(payload.chain_key))


@router.post("/chains/interrupt", response_model=HandoffResult)
def interrupt_registration(payload: ChainKeyPayload) -> HandoffResult:
    """办结回包中断：挂起末端并保留原交接包号。"""
    return _result(_handoff_service().interrupt_registration(payload.chain_key))


@router.post("/chains/resume", response_model=HandoffResult)
def resume_registration(payload: ResumePayload) -> HandoffResult:
    """按原交接包号恢复：核对独立接办条件与各段证书的实际来源材料。"""
    return _result(
        _handoff_service().resume_registration(payload.package_no, payload.chain_key)
    )


@router.get("/supplements", response_model=HandoffResult)
def supplement_list() -> HandoffResult:
    """补件清单：与入册台账实时同步。"""
    return HandoffResult(ok=True, message="补件清单", data=_handoff_service().supplement_list())


@router.get("/chains/{chain_key}/trace", response_model=HandoffResult)
def trace_chain(chain_key: str) -> HandoffResult:
    """来源追溯：已入册末端使用的来源包与各证书号全程可查。"""
    data = _handoff_service().trace_chain(chain_key)
    if data is None:
        return HandoffResult(ok=False, message=f"末端 {chain_key} 无受理记录", data=None)
    return HandoffResult(ok=True, message="来源追溯", data=data)
