# 证书链交接包导入与入册：P8/P9 端到端业务场景
import pytest

from app.main import app
from app.services import SERVICES
from app.services.handoff import (
    REGISTRY_CONFIRMED,
    REGISTRY_PENDING,
    REGISTRY_READY,
    REGISTRY_INTERRUPTED,
    HandoffService,
)
from app.store import store


@pytest.fixture(autouse=True)
def reset_handoff_tables():
    """每个用例从空的交接包/入册台账开始，保证编号与计数可断言。"""
    with store.edit("handoff", "chain_registry"):
        store.rows("handoff").clear()
        store.rows("chain_registry").clear()
    yield


def seg(cert_no: str, version: str = "v1") -> dict:
    return {"cert_no": cert_no, "version": version}


P8_CHAINS = [
    {  # C3 链：缺中间证书 C2
        "root": seg("R1"),
        "intermediate": seg(""),
        "end": seg("C3"),
    },
    {  # C4 链：三段齐备且同版本
        "root": seg("R1"),
        "intermediate": seg("C2"),
        "end": seg("C4"),
    },
]


def svc() -> HandoffService:
    return SERVICES["handoff"]


def import_p8(filename: str = "P8.p7b", fingerprint: str = "fp-p8"):
    return svc().import_package({
        "package_no": "P8",
        "filename": filename,
        "fingerprint": fingerprint,
        "adopted_version": "v1",
        "chains": P8_CHAINS,
    })


class TestP8Import:
    def test_grouped_reception_and_partial_admission(self):
        receipt, msg = import_p8()
        assert receipt is not None, msg
        assert receipt["回执号"].startswith("RCV-")
        assert receipt["链数量"] == 2
        assert receipt["待补件数"] == 1
        assert receipt["已入册数"] == 0
        assert receipt["包状态"] == "办理中"

        registry = {row["链键"]: row for row in store.rows("chain_registry")}
        c3, c4 = registry["C3"], registry["C4"]
        # C3 缺中间证书 C2，进补件清单，不能入册
        assert c3["状态"] == REGISTRY_PENDING
        assert c3["缺失段"] == ["中间号"]
        assert c3["abnormal"] is True
        # C4 链齐备，单独准予入册
        assert c4["状态"] == REGISTRY_READY
        assert c4["缺失段"] == []
        assert c4["根证书号"] == "R1"
        assert c4["中间证书号"] == "C2"
        assert c4["末端证书号"] == "C4"
        assert c4["采纳版本"] == "v1"

    def test_incomplete_chain_confirm_rejected(self):
        import_p8()
        entry, msg = svc().confirm_chain("C3")
        assert entry is None
        assert "不能确认成功" in msg
        # 台账中 C3 仍是待补件，没有被错误入册
        c3 = next(r for r in store.rows("chain_registry") if r["链键"] == "C3")
        assert c3["状态"] == REGISTRY_PENDING

    def test_complete_chain_registered_independently(self):
        import_p8()
        entry, msg = svc().confirm_chain("C4")
        assert entry is not None, msg
        assert entry["状态"] == REGISTRY_CONFIRMED
        assert entry["入册编号"] == "REG-0002"

        receipt = svc()._find_package("P8")
        # C4 已入册、C3 待补件，包整体仍在办理中
        assert receipt["已入册数"] == 1
        assert receipt["待补件数"] == 1
        assert receipt["包状态"] == "办理中"

    def test_downstream_confirm_follows_acceptance_boundary(self):
        import_p8()
        # 受理边界内 C3 缺件，下游证书确认不能办理
        blocked, block_msg = svc().confirm_downstream("C3")
        assert blocked is None
        assert "受理边界" in block_msg
        # C4 链齐备，可独立办理下游证书确认，不依赖 C3 补件完成
        ok, ok_msg = svc().confirm_downstream("C4")
        assert ok is not None
        assert ok["下游确认状态"] == "已确认"
        assert "可独立办理" in ok_msg

    def test_import_requires_grouped_chains(self):
        entry, msg = svc().import_package({"package_no": "PX", "chains": []})
        assert entry is None
        entry, msg = svc().import_package({"chains": P8_CHAINS})
        assert entry is None and "package_no" in msg


class TestDuplicateImport:
    def test_rename_resend_is_same_package(self):
        first, _ = import_p8(filename="P8.p7b")
        first_reg_ids = {r["链键"]: r["id"] for r in store.rows("chain_registry")}
        svc().confirm_chain("C4")

        # 换文件名重传，内容指纹一致：仍是同一个包
        again, msg = import_p8(filename="P8-renamed.p7b")
        assert again is not None
        assert again["id"] == first["id"]
        assert again["回执号"] == first["回执号"]
        assert again["重复导入次数"] == 1
        assert "只记一次接收依据" in msg

        # 没有新增回执，也没有新增/覆盖入册记录
        receipts = store.rows("handoff")
        assert len(receipts) == 1
        registry = store.rows("chain_registry")
        assert len(registry) == 2
        assert {r["链键"]: r["id"] for r in registry} == first_reg_ids
        # C4 的准入与入册依据保持有效
        c4 = next(r for r in registry if r["链键"] == "C4")
        assert c4["状态"] == REGISTRY_CONFIRMED

    def test_same_number_different_content_rejected(self):
        import_p8()
        entry, msg = svc().import_package({
            "package_no": "P8",
            "fingerprint": "fp-different",
            "chains": P8_CHAINS,
        })
        assert entry is None
        assert "不同内容" in msg


class TestP9Supplement:
    def test_approved_supplement_fills_c2_then_confirm(self):
        import_p8()
        svc().confirm_chain("C4")

        # 未批准的补件不能纳入受理边界，且不改动台账
        rejected, reject_msg = svc().supplement_package({
            "package_no": "P9",
            "target_package_no": "P8",
            "approved": False,
            "chains": [{"chain_key": "C3", "intermediate": seg("C2")}],
        })
        assert rejected is None
        assert "未获批准" in reject_msg
        c3_before = next(r for r in store.rows("chain_registry") if r["链键"] == "C3")
        assert c3_before["状态"] == REGISTRY_PENDING

        # 机构补报 P9 且批准把 C2 纳入 P8
        receipt, msg = svc().supplement_package({
            "package_no": "P9",
            "target_package_no": "P8",
            "approved": True,
            "chains": [{"chain_key": "C3", "intermediate": seg("C2")}],
        })
        assert receipt is not None, msg
        c3 = next(r for r in store.rows("chain_registry") if r["链键"] == "C3")
        assert c3["状态"] == REGISTRY_READY
        assert c3["缺失段"] == []
        assert c3["末次来源包号"] == "P9"

        # 现在 C3 可以确认入册；P8 两条链全部办结
        confirmed, confirm_msg = svc().confirm_chain("C3")
        assert confirmed is not None, confirm_msg
        assert confirmed["状态"] == REGISTRY_CONFIRMED
        p8 = svc()._find_package("P8")
        assert p8["包状态"] == "已办结"
        assert p8["待补件数"] == 0
        assert p8["已入册数"] == 2

    def test_supplement_target_must_be_within_boundary(self):
        import_p8()
        entry, msg = svc().supplement_package({
            "package_no": "P9",
            "target_package_no": "P8",
            "approved": True,
            "chains": [{"chain_key": "CX", "intermediate": seg("C2")}],
        })
        assert entry is None
        assert "受理边界" in msg

    def test_resend_p9_after_completion_keeps_identity(self):
        import_p8()
        svc().supplement_package({
            "package_no": "P9",
            "target_package_no": "P8",
            "approved": True,
            "chains": [{"chain_key": "C3", "intermediate": seg("C2")}],
        })
        svc().confirm_chain("C3")
        svc().confirm_chain("C4")
        ids_before = {r["链键"]: r["入册编号"] for r in store.rows("chain_registry")}

        # 实际完结后再送原 P9：已入册末端不改动，编号不因重投而变
        receipt, msg = svc().supplement_package({
            "package_no": "P9",
            "target_package_no": "P8",
            "approved": True,
            "chains": [{"chain_key": "C3", "intermediate": seg("C2")}],
        })
        assert receipt is not None
        ids_after = {r["链键"]: r["入册编号"] for r in store.rows("chain_registry")}
        assert ids_after == ids_before
        assert all(r["状态"] == REGISTRY_CONFIRMED for r in store.rows("chain_registry"))


class TestInterruptAndResume:
    def test_interrupt_then_resume_by_original_package_no(self):
        import_p8()
        # C4 的证书确认与 P9 补齐 C3 相交时回包中断
        interrupted, msg = svc().interrupt_registration("C4")
        assert interrupted is not None, msg
        assert interrupted["状态"] == REGISTRY_INTERRUPTED
        assert interrupted["abnormal"] is True

        # 按原交接包号恢复：C4 链齐备，可独立接办
        resumed, resume_msg = svc().resume_registration("P8", "C4")
        assert resumed is not None, resume_msg
        assert resumed["状态"] == REGISTRY_READY
        assert resumed["恢复核对"]["可独立接办"] is True
        assert resumed["恢复核对"]["原交接包号"] == "P8"

    def test_resume_missing_chain_reports_actual_sources(self):
        import_p8()
        svc().interrupt_registration("C3")
        # 缺件未补时恢复失败，并给出各段实际来源材料
        resumed, msg = svc().resume_registration("P8", "C3")
        assert resumed is None
        assert "P8" in msg
        sources = svc().trace_chain("C3")["来源材料"]
        assert {item["段"] for item in sources} == {"根号", "末端号"}

        # P9 补 C2 后恢复，核对三段实际从哪份获批材料来
        svc().supplement_package({
            "package_no": "P9",
            "target_package_no": "P8",
            "approved": True,
            "chains": [{"chain_key": "C3", "intermediate": seg("C2")}],
        })
        resumed, msg = svc().resume_registration("P8", "C3")
        assert resumed is not None, msg
        seg_sources = resumed["恢复核对"]["各段来源包"]
        assert seg_sources["根号"] == ["P8"]
        assert seg_sources["中间号"] == ["P9"]
        assert seg_sources["末端号"] == ["P8"]

    def test_resume_unknown_package_rejected(self):
        import_p8()
        entry, msg = svc().resume_registration("P0", "C4")
        assert entry is None
        assert "接收回执不存在" in msg


class TestTraceability:
    def test_registered_end_traceable_to_sources_and_certs(self):
        import_p8()
        svc().supplement_package({
            "package_no": "P9",
            "target_package_no": "P8",
            "approved": True,
            "chains": [{"chain_key": "C3", "intermediate": seg("C2")}],
        })
        svc().confirm_chain("C3")
        svc().confirm_chain("C4")

        c3 = svc().trace_chain("C3")
        assert c3["状态"] == REGISTRY_CONFIRMED
        assert c3["三段证书号"] == {"根号": "R1", "中间号": "C2", "末端号": "C3"}
        assert c3["来源交接包号"] == "P8"
        assert c3["末次来源包号"] == "P9"
        c2_material = [m for m in c3["来源材料"] if m["证书号"] == "C2"]
        assert len(c2_material) == 1 and c2_material[0]["交接包号"] == "P9"

        c4 = svc().trace_chain("C4")
        assert c4["三段证书号"] == {"根号": "R1", "中间号": "C2", "末端号": "C4"}
        assert {m["交接包号"] for m in c4["来源材料"]} == {"P8"}

    def test_supplement_list_synced_with_registry(self):
        import_p8()
        pending = svc().supplement_list()
        assert len(pending) == 1
        assert pending[0]["链键"] == "C3"
        assert pending[0]["缺失段"] == ["中间号"]

        svc().supplement_package({
            "package_no": "P9",
            "target_package_no": "P8",
            "approved": True,
            "chains": [{"chain_key": "C3", "intermediate": seg("C2")}],
        })
        assert svc().supplement_list() == []

    def test_unknown_trace(self):
        assert svc().trace_chain("NOPE") is None


class TestAdoptedVersion:
    def test_mixed_segment_versions_cannot_register(self):
        receipt, msg = svc().import_package({
            "package_no": "PV",
            "fingerprint": "fp-pv",
            "chains": [{
                "root": seg("R1", "v1"),
                "intermediate": seg("C2", "v2"),
                "end": seg("C9", "v1"),
            }],
        })
        assert receipt is not None
        entry = next(r for r in store.rows("chain_registry") if r["链键"] == "C9")
        assert entry["状态"] == REGISTRY_PENDING
        confirmed, confirm_msg = svc().confirm_chain("C9")
        assert confirmed is None
        assert "采纳版本不一致" in confirm_msg or "不能确认成功" in confirm_msg


class TestTransactionAndBoundary:
    def test_invalid_import_rolls_back_everything(self):
        bad_payload = {"package_no": "PBAD", "chains": ["不是链结构"]}
        entry, msg = svc().import_package(bad_payload)
        assert entry is None
        assert "三段结构" in msg
        # 事务整体回滚：没有留下半截回执或台账记录
        assert all(row.get("交接包号") != "PBAD" for row in store.rows("handoff"))
        assert all(row.get("来源交接包号") != "PBAD" for row in store.rows("chain_registry"))

    def test_supplement_rolls_back_when_second_chain_outside_boundary(self):
        import_p8()
        before = [dict(r) for r in store.rows("chain_registry")]
        entry, msg = svc().supplement_package({
            "package_no": "P9",
            "target_package_no": "P8",
            "approved": True,
            "chains": [
                {"chain_key": "C3", "intermediate": seg("C2")},
                {"chain_key": "CX", "intermediate": seg("C2")},
            ],
        })
        assert entry is None
        assert "受理边界" in msg
        # 第一条的写入随事务回滚，C3 仍是待补件
        c3 = next(r for r in store.rows("chain_registry") if r["链键"] == "C3")
        assert c3["状态"] == REGISTRY_PENDING
        assert c3.get("中间证书号", "") == ""
        assert [dict(r) for r in store.rows("chain_registry")] == before
        assert all("补件记录" not in r for r in store.rows("handoff"))

    def test_supplement_chain_must_belong_to_target_package(self):
        # P8 先入册 C4；再导入另一个包 P11 受理末端 C5
        import_p8()
        svc().confirm_chain("C4")
        svc().import_package({
            "package_no": "P11",
            "fingerprint": "fp-p11",
            "chains": [{
                "root": seg("R2"), "intermediate": seg("C8"), "end": seg("C5"),
            }],
        })
        # P9 想补 P8 边界之外的 C5，被拒绝
        entry, msg = svc().supplement_package({
            "package_no": "P9",
            "target_package_no": "P8",
            "approved": True,
            "chains": [{"chain_key": "C5", "intermediate": seg("C2")}],
        })
        assert entry is None
        assert "受理边界" in msg

    def test_cross_package_import_keeps_original_provenance(self):
        import_p8()
        svc().supplement_package({
            "package_no": "P9", "target_package_no": "P8", "approved": True,
            "chains": [{"chain_key": "C3", "intermediate": seg("C2")}],
        })
        svc().confirm_chain("C4")
        original_trace = svc().trace_chain("C4")

        # 另一个机构包 P12 也含同一末端 C4（不同内容、不同包号，允许接收）
        receipt, msg = svc().import_package({
            "package_no": "P12",
            "filename": "P12.p7b",
            "fingerprint": "fp-p12",
            "chains": [{
                "root": seg("R99"), "intermediate": seg("C99"), "end": seg("C4"),
            }],
        })
        assert receipt is not None, msg
        # C4 的来源包、三段证书号、入册编号保持原 P8 口径不变
        trace = svc().trace_chain("C4")
        assert trace["三段证书号"] == original_trace["三段证书号"]
        assert trace["来源交接包号"] == "P8"
        assert trace["入册编号"] == original_trace["入册编号"]
        c4 = next(r for r in store.rows("chain_registry") if r["链键"] == "C4")
        assert c4["状态"] == REGISTRY_CONFIRMED
        assert any(item["交接包号"] == "P12" for item in c4.get("跨包受理记录", []))

    def test_cross_package_complete_material_does_not_bypass_boundary(self):
        # P8 的 C3 缺 C2、处于待补件；另一个包 P13 直接带齐 C3 完整链
        import_p8()
        c3_before = next(r for r in store.rows("chain_registry") if r["链键"] == "C3")
        assert c3_before["状态"] == REGISTRY_PENDING

        receipt, msg = svc().import_package({
            "package_no": "P13",
            "fingerprint": "fp-p13",
            "chains": [{
                "root": seg("R1"), "intermediate": seg("C2"), "end": seg("C3"),
            }],
        })
        assert receipt is not None, msg
        # 未走 P8 受理边界内的获批补件，C3 仍是待补件，不能直接入册
        c3 = next(r for r in store.rows("chain_registry") if r["链键"] == "C3")
        assert c3["状态"] == REGISTRY_PENDING
        assert c3["来源交接包号"] == "P8"
        confirmed, _ = svc().confirm_chain("C3")
        assert confirmed is None
        # P13 的受理痕迹仍可查
        assert any(item["交接包号"] == "P13" for item in c3.get("跨包受理记录", []))


class TestGenericResourcesAndRoutes:
    def test_new_modules_listable(self):
        import_p8()
        for module in ("handoff", "chain_registry"):
            service = SERVICES[module]
            items, total = service.list_entries(page=1, size=10)
            assert total >= 1
            assert service.domain_snapshot()["module"] == module

    def test_generic_write_bypass_blocked(self):
        import_p8()
        # 交接包与入册台账都不接受通用资源写入口，链规则只能走领域接口
        entry, missing = SERVICES["handoff"].create_entry({"交接包号": "PX"})
        assert entry is None and missing
        action, _ = SERVICES["handoff"].run_action(1, "证书确认")
        assert action is None
        entry, missing = SERVICES["chain_registry"].create_entry({"链键": "CZ"})
        assert entry is None and missing
        action, _ = SERVICES["chain_registry"].run_action(1, "入册确认")
        assert action is None
        # 台账未被旁路写入污染
        assert {r["链键"] for r in store.rows("chain_registry")} == {"C3", "C4"}

    def test_handoff_routes_registered_before_resource(self):
        paths = set(app.openapi()["paths"])
        for path in (
            "/api/handoff/import",
            "/api/handoff/supplement",
            "/api/handoff/chains/confirm",
            "/api/handoff/chains/downstream",
            "/api/handoff/chains/interrupt",
            "/api/handoff/chains/resume",
            "/api/handoff/supplements",
            "/api/handoff/chains/{chain_key}/trace",
        ):
            assert path in paths
        # 交接包固定路由先于通用资源路由 include，避免被 /api/{module} 动态路径抢匹配
        included = [
            route.original_router
            for route in app.routes
            if type(route).__name__ == "_IncludedRouter"
        ]
        assert len(included) >= 2
        assert "/api/handoff/import" in {r.path for r in included[0].routes}
        assert "/api/{module}" in {r.path for r in included[1].routes}
