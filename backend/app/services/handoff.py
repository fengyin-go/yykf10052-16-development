"""证书链交接包导入与入册领域服务。

业务规则（对应证书管理交接包办理口径）：

- 交接包按根/中间/末端三段成组接收，证书管理凭“证书接收回执”办理入册。
- 同一交接包号（内容指纹一致）重复导入只记一次接收依据；换文件名重传仍是同一个包。
- 末端入册必须带同一采纳版本的完整三段链；缺中间证书时入册申请不能确认成功。
- 一个包内可含多条链：链齐备的末端可单独准予入册，缺件链进入补件清单，互不阻塞。
- 机构补报新包并获批后可把其中证书纳入原受理包（如 P9 的 C2 纳入 P8）；
  实际受理边界（哪些链/证书被批准纳入）决定下游证书确认能否先行办理。
- 办结回包中断时按原交接包号恢复，核对末端能否独立接办及缺件证书的实际来源材料。
- 每个末端的来源包、三段证书号、采纳版本全程可追溯；已入册末端重投不改变编号。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

SEGMENT_ROOT = "root"
SEGMENT_INTERMEDIATE = "intermediate"
SEGMENT_END = "end"
SEGMENT_LABELS = {
    SEGMENT_ROOT: "根号",
    SEGMENT_INTERMEDIATE: "中间号",
    SEGMENT_END: "末端号",
}
REQUIRED_SEGMENTS = (SEGMENT_ROOT, SEGMENT_INTERMEDIATE, SEGMENT_END)

# 入册台账（chain_registry）状态
REGISTRY_PENDING = "待补件"
REGISTRY_READY = "可入册"
REGISTRY_CONFIRMED = "已入册"
REGISTRY_INTERRUPTED = "入册中断"

# 交接包回执（handoff）状态
PACKAGE_RECEIVED = "已接收"
PACKAGE_PROCESSING = "办理中"
PACKAGE_COMPLETED = "已办结"

NO_ADOPTED_VERSION = ""


class HandoffError(Exception):
    """领域校验失败：抛出后由 store 事务回滚，方法层转成 (None, 提示)。"""


class HandoffService(BaseModuleService):
    """交接包导入、补件、入册确认、中断恢复与来源追溯。"""

    MODULE = "handoff"
    ENTITY = "交接包"
    OPERATION_TERM = "交接包接收"
    LIST_FIELDS = [
        "交接包号", "文件名", "内容指纹", "采纳版本", "受理包号",
        "接收时间", "回执号", "包状态", "链数量", "待补件数", "已入册数", "附注",
    ]
    REQUIRED_FIELDS = ["交接包号"]
    STATUS_ORDER = [PACKAGE_RECEIVED, PACKAGE_PROCESSING, PACKAGE_COMPLETED]
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []

    # ------------------------------------------------------------------ 辅助
    @staticmethod
    def _next_id(rows: list[dict[str, Any]]) -> int:
        return max((int(row.get("id", 0)) for row in rows), default=0) + 1

    @staticmethod
    def _chain_key(chain: dict[str, Any]) -> str:
        end = chain.get(SEGMENT_END)
        if isinstance(end, dict):
            return str(end.get("cert_no", "")).strip()
        return str(end or "").strip()

    @staticmethod
    def _segments(chain: dict[str, Any]) -> dict[str, dict[str, str]]:
        return {seg: dict(chain.get(seg) or {}) for seg in REQUIRED_SEGMENTS}

    def _find_package(self, package_no: str) -> dict[str, Any] | None:
        return next(
            (row for row in store.rows(self.MODULE) if row.get("交接包号") == package_no),
            None,
        )

    @staticmethod
    def _segment_versions(segments: dict[str, dict[str, str]]) -> set[str]:
        return {
            str(seg.get("version", "")).strip()
            for seg in segments.values()
            if str(seg.get("cert_no", "")).strip()
        }

    def _evaluate_chain(
        self, chain: dict[str, Any], package_version: str
    ) -> tuple[bool, list[str], str]:
        """返回（三段是否齐备且版本一致、缺失段说明、采纳版本）。"""
        segments = self._segments(chain)
        missing = [
            SEGMENT_LABELS[seg]
            for seg in REQUIRED_SEGMENTS
            if not str(segments[seg].get("cert_no", "")).strip()
        ]
        versions = self._segment_versions(segments)
        adopted = str(chain.get("adopted_version") or package_version).strip()
        if missing:
            return False, missing, adopted
        if len(versions) > 1:
            return False, [f"三段证书采纳版本不一致：{'/'.join(sorted(versions))}"], adopted
        if adopted == NO_ADOPTED_VERSION:
            adopted = next(iter(versions))
        return True, [], adopted

    def _refresh_package(self, receipt: dict[str, Any]) -> None:
        """按入册台账当前状态回算交接包回执的统计与办结状态，并同步补件清单。"""
        keys = receipt.get("链编号列表", [])
        registry = [
            row for row in store.rows("chain_registry") if row.get("链键") in keys
        ]
        receipt["链数量"] = len(registry)
        receipt["待补件数"] = sum(1 for row in registry if row["状态"] == REGISTRY_PENDING)
        receipt["已入册数"] = sum(1 for row in registry if row["状态"] == REGISTRY_CONFIRMED)
        receipt["补件清单"] = [
            {
                "链键": row["链键"],
                "末端证书号": row["末端证书号"],
                "缺失段": list(row.get("缺失段", [])),
                "状态": row["状态"],
                "来源交接包号": row["来源交接包号"],
            }
            for row in registry
            if row["状态"] in (REGISTRY_PENDING, REGISTRY_INTERRUPTED)
        ]
        if receipt["待补件数"] == 0 and receipt["已入册数"] == receipt["链数量"]:
            receipt["包状态"] = PACKAGE_COMPLETED
            receipt["status"] = PACKAGE_COMPLETED
            receipt["pending"] = False
        else:
            receipt["包状态"] = PACKAGE_PROCESSING
            receipt["status"] = PACKAGE_PROCESSING
            receipt["pending"] = True

    # ------------------------------------------------------------------ 导入
    def import_package(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        try:
            with store.edit(self.MODULE, "chain_registry"):
                receipt, message = self._import_package(payload)
        except HandoffError as exc:
            return None, str(exc)
        return receipt, message

    def _import_package(self, payload: dict[str, Any]) -> tuple[dict[str, Any], str]:
        package_no = str(payload.get("package_no") or "").strip()
        if not package_no:
            raise HandoffError("缺少交接包号 package_no")
        filename = str(payload.get("filename") or package_no).strip()
        fingerprint = str(payload.get("fingerprint") or package_no).strip()
        package_version = str(payload.get("adopted_version") or "").strip()
        chains = payload.get("chains")
        if not isinstance(chains, list) or not chains:
            raise HandoffError("交接包至少要含一条根/中间/末端成组的证书链 chains")

        existing = self._find_package(package_no)
        if existing is not None:
            # 同包号必须是同一内容；换文件名不改变“同一个包”的判定。
            if existing.get("内容指纹") != fingerprint:
                raise HandoffError(
                    f"交接包号 {package_no} 已按不同内容接收，不能以同号重复导入不同内容"
                )
            existing["重复导入次数"] = int(existing.get("重复导入次数", 0)) + 1
            self._refresh_package(existing)
            return existing, (
                f"交接包 {package_no} 已接收过，重复导入只记一次接收依据，"
                f"原回执号 {existing['回执号']}"
            )

        registry_rows = store.rows("chain_registry")
        chain_results: list[dict[str, Any]] = []
        for chain in chains:
            if not isinstance(chain, dict):
                raise HandoffError("证书链必须是 root/intermediate/end 三段结构")
            segments = self._segments(chain)
            complete, missing, adopted = self._evaluate_chain(chain, package_version)
            key = self._chain_key(chain) or (
                segments[SEGMENT_ROOT].get("cert_no", "") or package_no
            )
            key = str(key).strip()
            entry = next(
                (row for row in registry_rows if row.get("链键") == key), None
            )
            if entry is None:
                entry = {"id": self._next_id(registry_rows)}
                registry_rows.append(entry)
                entry.update({
                    "链键": key,
                    "入册编号": f"REG-{entry['id']:04d}",
                    "根证书号": str(segments[SEGMENT_ROOT].get("cert_no", "")).strip(),
                    "中间证书号": str(segments[SEGMENT_INTERMEDIATE].get("cert_no", "")).strip(),
                    "末端证书号": str(segments[SEGMENT_END].get("cert_no", "")).strip(),
                    "采纳版本": adopted,
                    "来源交接包号": package_no,
                    "来源材料": [
                        {
                            "交接包号": package_no,
                            "段": SEGMENT_LABELS[seg],
                            "证书号": str(segments[seg].get("cert_no", "")).strip(),
                            "版本": str(segments[seg].get("version", "")).strip(),
                        }
                        for seg in REQUIRED_SEGMENTS
                        if str(segments[seg].get("cert_no", "")).strip()
                    ],
                    "缺失段": missing,
                    "受理包号": package_no,
                    "末次来源包号": package_no,
                })
            else:
                # 同一末端已在其他受理包登记：保留其既有来源包、证书号与受理边界状态，
                # 新包材料只有经 supplement 获批后才改变台账；此处仅留跨包受理痕迹。
                entry.setdefault("跨包受理记录", []).append({
                    "交接包号": package_no,
                    "文件名": filename,
                    "评估齐备": complete,
                    "缺失段": missing,
                })
            already_confirmed = entry.get("状态") == REGISTRY_CONFIRMED
            if already_confirmed:
                # 已入册末端重投：编号与状态不变。
                pass
            elif entry.get("来源交接包号") == package_no and complete:
                entry["状态"] = REGISTRY_READY
                entry["缺失段"] = []
            elif entry.get("来源交接包号") == package_no:
                entry["状态"] = REGISTRY_PENDING
            entry["status"] = entry["状态"]
            entry["pending"] = entry["状态"] != REGISTRY_CONFIRMED
            entry["abnormal"] = entry["状态"] == REGISTRY_PENDING
            chain_results.append({
                "链键": key,
                "入册编号": entry["入册编号"],
                "齐备": complete,
                "缺失段": missing,
                "采纳版本": adopted,
                "状态": entry["状态"],
            })

        handoff_rows = store.rows(self.MODULE)
        receipt_id = self._next_id(handoff_rows)
        receipt = {
            "id": receipt_id,
            "交接包号": package_no,
            "文件名": filename,
            "内容指纹": fingerprint,
            "采纳版本": package_version,
            "受理包号": package_no,
            "接收时间": str(payload.get("received_at") or ""),
            "回执号": f"RCV-{receipt_id:04d}",
            "重复导入次数": 0,
            "链编号列表": [item["链键"] for item in chain_results],
            "链评估": chain_results,
            "附注": str(payload.get("remark") or ""),
        }
        handoff_rows.append(receipt)
        self._refresh_package(receipt)
        return receipt, f"交接包 {package_no} 已接收，回执号 {receipt['回执号']}"

    # ------------------------------------------------------------------ 补件

    # ------------------------------------------------------------------ 补件
    def supplement_package(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        try:
            with store.edit(self.MODULE, "chain_registry"):
                receipt = self._supplement_package(payload)
        except HandoffError as exc:
            return None, str(exc)
        return receipt, (
            f"补件包 {str(payload.get('package_no', '')).strip()} 已批准并纳入 "
            f"{str(payload.get('target_package_no', '')).strip()} 的受理边界"
        )

    def _supplement_package(self, payload: dict[str, Any]) -> dict[str, Any]:
        supplement_no = str(payload.get("package_no") or "").strip()
        target_no = str(payload.get("target_package_no") or "").strip()
        approved = bool(payload.get("approved"))
        if not supplement_no or not target_no:
            raise HandoffError("缺少补件包号 package_no 或受理包号 target_package_no")
        chains = payload.get("chains")
        if not isinstance(chains, list) or not chains:
            raise HandoffError("补件包至少要含一条补报证书链 chains")

        target = self._find_package(target_no)
        if target is None:
            raise HandoffError(f"受理交接包 {target_no} 不存在，无法补件")
        if not approved:
            raise HandoffError(
                f"补件包 {supplement_no} 未获批准，其中证书不能纳入 {target_no} 的受理边界"
            )

        registry_rows = store.rows("chain_registry")
        applied: list[dict[str, Any]] = []
        for chain in chains:
            if not isinstance(chain, dict):
                raise HandoffError("补件证书链必须是 root/intermediate/end 三段结构")
            segments = self._segments(chain)
            key = str(chain.get("chain_key") or self._chain_key(chain)).strip()
            entry = next(
                (row for row in registry_rows if row.get("链键") == key), None
            )
            # 受理边界：补件目标链必须是原受理包受理过的链，且已入册链不再改动。
            if entry is None or entry.get("受理包号") != target_no:
                raise HandoffError(
                    f"补件目标链 {key} 不在 {target_no} 的受理边界内"
                )
            if entry.get("状态") == REGISTRY_CONFIRMED:
                applied.append({"链键": key, "入册编号": entry["入册编号"], "结果": "已入册，不改动"})
                continue

            field_for_segment = {
                SEGMENT_ROOT: "根证书号",
                SEGMENT_INTERMEDIATE: "中间证书号",
                SEGMENT_END: "末端证书号",
            }
            for seg in REQUIRED_SEGMENTS:
                cert_no = str(segments[seg].get("cert_no", "")).strip()
                if not cert_no:
                    continue
                entry[field_for_segment[seg]] = cert_no
                entry.setdefault("来源材料", []).append({
                    "交接包号": supplement_no,
                    "段": SEGMENT_LABELS[seg],
                    "证书号": cert_no,
                    "版本": str(segments[seg].get("version", "")).strip(),
                })

            entry["末次来源包号"] = supplement_no
            complete, missing, adopted = self._evaluate_chain(
                {
                    SEGMENT_ROOT: {"cert_no": entry.get("根证书号", "")},
                    SEGMENT_INTERMEDIATE: {"cert_no": entry.get("中间证书号", "")},
                    SEGMENT_END: {"cert_no": entry.get("末端证书号", "")},
                },
                entry.get("采纳版本", ""),
            )
            if complete:
                entry["采纳版本"] = adopted or entry.get("采纳版本", "")
                entry["状态"] = REGISTRY_READY
                entry["缺失段"] = []
                entry["abnormal"] = False
            else:
                entry["状态"] = REGISTRY_PENDING
                entry["缺失段"] = missing
                entry["abnormal"] = True
            entry["status"] = entry["状态"]
            entry["pending"] = True
            applied.append({
                "链键": key,
                "入册编号": entry["入册编号"],
                "结果": entry["状态"],
                "缺失段": entry["缺失段"],
            })

        target.setdefault("补件记录", []).append({
            "补件包号": supplement_no,
            "纳入受理包号": target_no,
            "已批准": approved,
            "办理链": applied,
        })
        self._refresh_package(target)
        return target

    # ------------------------------------------------------------- 入册确认
    def confirm_chain(self, chain_key: str) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE, "chain_registry"):
            entry = next(
                (row for row in store.rows("chain_registry") if row.get("链键") == chain_key),
                None,
            )
            if entry is None:
                return None, f"末端 {chain_key} 没有受理记录"
            if entry.get("状态") == REGISTRY_CONFIRMED:
                return entry, f"末端 {chain_key} 已入册，编号 {entry['入册编号']}（幂等）"
            segment_values = {
                SEGMENT_ROOT: entry.get("根证书号", ""),
                SEGMENT_INTERMEDIATE: entry.get("中间证书号", ""),
                SEGMENT_END: entry.get("末端证书号", ""),
            }
            missing = [
                SEGMENT_LABELS[seg]
                for seg in REQUIRED_SEGMENTS
                if not str(segment_values[seg] or "").strip()
            ]
            if missing or entry.get("状态") == REGISTRY_PENDING:
                detail = "、".join(missing or entry.get("缺失段", []) or ["证书段"])
                return None, (
                    f"末端 {chain_key} 的三段链不完整（缺：{detail}），入册申请不能确认成功"
                )
            # 同一采纳版本的完整三段链是入册硬条件。
            versions = {
                str(material.get("版本", "")).strip()
                for material in entry.get("来源材料", [])
                if material.get("版本")
            }
            if len(versions) > 1 and not entry.get("采纳版本"):
                return None, f"末端 {chain_key} 三段证书采纳版本不一致，不能入册"
            entry["状态"] = REGISTRY_CONFIRMED
            entry["status"] = REGISTRY_CONFIRMED
            entry["pending"] = False
            entry["abnormal"] = False
            entry["缺失段"] = []
            receipt = self._find_package(entry["受理包号"])
            if receipt is not None:
                self._refresh_package(receipt)
            return entry, f"末端 {chain_key} 已入册，入册编号 {entry['入册编号']}"

    # ------------------------------------------------------- 下游证书确认
    def confirm_downstream(self, chain_key: str) -> tuple[dict[str, Any] | None, str]:
        """下游证书确认能否办理，取决于该末端在本次实际受理边界内链是否齐备。"""
        with store.edit("chain_registry"):
            entry = next(
                (row for row in store.rows("chain_registry") if row.get("链键") == chain_key),
                None,
            )
            if entry is None:
                return None, f"末端 {chain_key} 不在任何受理边界内"
            if entry.get("状态") == REGISTRY_PENDING:
                return None, (
                    f"末端 {chain_key} 仍在补件清单（缺：{'、'.join(entry.get('缺失段', []))}），"
                    "受理边界内链未齐备，下游证书确认不能办理"
                )
            entry["下游确认状态"] = "已确认"
            return entry, (
                f"末端 {chain_key} 受理边界内三段链齐备，"
                f"可独立办理下游证书确认（入册状态：{entry['状态']}）"
            )

    # ------------------------------------------------------------- 中断恢复
    def interrupt_registration(self, chain_key: str) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE, "chain_registry"):
            entry = next(
                (row for row in store.rows("chain_registry") if row.get("链键") == chain_key),
                None,
            )
            if entry is None:
                return None, f"末端 {chain_key} 没有受理记录"
            if entry.get("状态") == REGISTRY_CONFIRMED:
                return None, f"末端 {chain_key} 已办结入册，不存在中断回包"
            entry["状态"] = REGISTRY_INTERRUPTED
            entry["status"] = REGISTRY_INTERRUPTED
            entry["pending"] = True
            entry["abnormal"] = True
            receipt = self._find_package(entry["受理包号"])
            if receipt is not None:
                self._refresh_package(receipt)
            return entry, f"末端 {chain_key} 的入册回包已中断，挂到原交接包 {entry['受理包号']}"

    def resume_registration(self, package_no: str, chain_key: str) -> tuple[dict[str, Any] | None, str]:
        """按原交接包号恢复：核对能否独立接办，以及缺件两段实际来自哪份获批材料。"""
        with store.edit(self.MODULE, "chain_registry"):
            receipt = self._find_package(package_no)
            if receipt is None:
                return None, f"交接包 {package_no} 的接收回执不存在，无法恢复"
            entry = next(
                (row for row in store.rows("chain_registry") if row.get("链键") == chain_key),
                None,
            )
            if entry is None or entry.get("受理包号") != package_no:
                return None, f"末端 {chain_key} 不属于交接包 {package_no} 的受理边界"
            if entry.get("状态") == REGISTRY_CONFIRMED:
                return entry, f"末端 {chain_key} 已入册，无需恢复"
            sources = entry.get("来源材料", [])
            segment_sources = {
                SEGMENT_LABELS[seg]: sorted({
                    str(item.get("交接包号", ""))
                    for item in sources
                    if item.get("段") == SEGMENT_LABELS[seg]
                })
                for seg in REQUIRED_SEGMENTS
            }
            segment_values = {
                SEGMENT_ROOT: entry.get("根证书号", ""),
                SEGMENT_INTERMEDIATE: entry.get("中间证书号", ""),
                SEGMENT_END: entry.get("末端证书号", ""),
            }
            missing = [
                SEGMENT_LABELS[seg]
                for seg in REQUIRED_SEGMENTS
                if not str(segment_values[seg] or "").strip()
            ]
            if entry.get("状态") == REGISTRY_PENDING or missing:
                missing = missing or entry.get("缺失段", []) or ["证书段"]
                return None, (
                    f"按原交接包 {package_no} 恢复失败：末端 {chain_key} 仍缺 "
                    f"{'、'.join(missing)}；各段实际来源 {segment_sources}"
                )
            entry["状态"] = REGISTRY_READY
            entry["status"] = REGISTRY_READY
            entry["pending"] = True
            entry["abnormal"] = False
            entry["恢复核对"] = {
                "原交接包号": package_no,
                "可独立接办": True,
                "各段来源包": segment_sources,
            }
            self._refresh_package(receipt)
            return entry, (
                f"已按原交接包号 {package_no} 恢复，末端 {chain_key} 可独立接办；"
                f"各段来源包：{segment_sources}"
            )

    # ------------------------------------------------------------------ 查询
    def trace_chain(self, chain_key: str) -> dict[str, Any] | None:
        entry = next(
            (row for row in store.rows("chain_registry") if row.get("链键") == chain_key),
            None,
        )
        if entry is None:
            return None
        return {
            "链键": entry["链键"],
            "入册编号": entry["入册编号"],
            "状态": entry["状态"],
            "采纳版本": entry.get("采纳版本", ""),
            "三段证书号": {
                "根号": entry.get("根证书号", ""),
                "中间号": entry.get("中间证书号", ""),
                "末端号": entry.get("末端证书号", ""),
            },
            "来源交接包号": entry.get("来源交接包号", ""),
            "受理包号": entry.get("受理包号", ""),
            "末次来源包号": entry.get("末次来源包号", ""),
            "来源材料": entry.get("来源材料", []),
            "恢复核对": entry.get("恢复核对"),
        }

    def supplement_list(self) -> list[dict[str, Any]]:
        return [
            {
                "入册编号": row["入册编号"],
                "链键": row["链键"],
                "末端证书号": row.get("末端证书号", ""),
                "状态": row["状态"],
                "缺失段": list(row.get("缺失段", [])),
                "受理包号": row.get("受理包号", ""),
                "末次来源包号": row.get("末次来源包号", ""),
            }
            for row in store.rows("chain_registry")
            if row.get("状态") in (REGISTRY_PENDING, REGISTRY_INTERRUPTED)
        ]

    # 通用资源写入口对交接包关闭：必须走 import/supplement 等领域接口，保证包号去重等规则生效。
    def create_entry(self, values):
        return None, ["交接包必须通过 /api/handoff/import 成组导入，不接受手工登记"]

    def run_action(self, entry_id, action):
        return None, "交接包没有通用动作，请使用导入、补件、入册确认等专用接口"
