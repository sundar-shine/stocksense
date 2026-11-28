"""Week 3 alert rules + Week 5 approval-before-send workflow."""
import pytest

from app import alerts as A
from app.rbac import AccessDenied


def test_expected_alerts_found(db):
    alerts = A.run_alerts(db.sales(), db.inventory(), db.products())
    rules = {(a.rule, a.store_id, a.sku) for a in alerts}
    assert ("SALES_DROP", "S002", "P001") in rules          # injected drop
    assert any(r[0] in ("OUT_OF_STOCK", "LOW_STOCK") for r in rules)
    for a in alerts:
        assert a.evidence["as_of"] == "2026-10-31"
        assert a.severity in ("high", "medium", "low")


def test_alerts_sorted_by_severity(db):
    alerts = A.run_alerts(db.sales(), db.inventory(), db.products())
    order = [A.SEVERITY_ORDER[a.severity] for a in alerts]
    assert order == sorted(order)


def test_threshold_override_turns_rule_off(db):
    alerts = A.run_alerts(db.sales(), db.inventory(), db.products(), rules={"sales_drop_pct": -99})
    assert not any(a.rule == "SALES_DROP" for a in alerts)


def test_digest_needs_approval_before_send(db, users, tmp_path):
    alerts = A.run_alerts(db.sales(), db.inventory(), db.products())
    did = A.create_digest(db, alerts, users["analyst"], "2026-10-31", "2025-11-01 to 2026-10-31")
    assert "DRAFT" in db.get_approval(did)["body"]
    with pytest.raises(PermissionError):
        A.send(db, did, users["ops_manager"], tmp_path)
    with pytest.raises(AccessDenied):
        A.approve(db, did, users["analyst"])        # analyst cannot approve
    A.approve(db, did, users["ops_manager"])
    path = A.send(db, did, users["ops_manager"], tmp_path)
    assert path.exists() and "APPROVED" in path.read_text(encoding="utf-8")
    assert db.get_approval(did)["status"] == "sent"
    with pytest.raises(ValueError):
        A.approve(db, did, users["ops_manager"])    # cannot approve twice
    log = db.query("SELECT action FROM audit_log")["action"].tolist()
    assert "approve" in log and "send" in log


def test_rejected_digest_cannot_be_sent(db, users, tmp_path):
    did = A.create_digest(db, [], users["ops_manager"], "2026-10-31", "x")
    A.reject(db, did, users["ops_manager"])
    with pytest.raises(PermissionError):
        A.send(db, did, users["ops_manager"], tmp_path)


def test_edited_body_is_saved(db, users):
    did = A.create_digest(db, [], users["ops_manager"], "2026-10-31", "x")
    A.approve(db, did, users["admin"], edited_body="Status: DRAFT - needs approval before sending\nCustom note")
    body = db.get_approval(did)["body"]
    assert "Custom note" in body and "APPROVED" in body
