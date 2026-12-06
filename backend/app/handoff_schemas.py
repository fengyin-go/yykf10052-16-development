"""证书链交接包导入与入册的接口契约。"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SegmentPayload(BaseModel):
    cert_no: str = ""
    version: str = ""


class ChainPayload(BaseModel):
    root: SegmentPayload = Field(default_factory=SegmentPayload)
    intermediate: SegmentPayload = Field(default_factory=SegmentPayload)
    end: SegmentPayload = Field(default_factory=SegmentPayload)
    chain_key: str | None = None
    adopted_version: str | None = None


class PackageImportPayload(BaseModel):
    package_no: str
    filename: str | None = None
    fingerprint: str | None = None
    adopted_version: str | None = None
    received_at: str | None = None
    remark: str | None = None
    chains: list[ChainPayload]


class SupplementPayload(BaseModel):
    # 机构补报的新交接包号（如 P9）
    package_no: str
    # 原受理交接包号（如 P8），批准后补件证书纳入该受理边界
    target_package_no: str
    approved: bool = False
    remark: str | None = None
    chains: list[ChainPayload]


class ChainKeyPayload(BaseModel):
    chain_key: str


class ResumePayload(BaseModel):
    package_no: str
    chain_key: str


class HandoffResult(BaseModel):
    ok: bool
    message: str
    data: dict[str, Any] | list[Any] | None = None
