import pytest

from app.tools import mock_tools as T


def test_verify_identity_ok_and_bad_pin() -> None:
    assert T.verify_identity("C-1001", "4321").tier == "pro"
    assert not T.verify_identity("C-1001", "0000").verified


def test_refund_limits_by_tier_and_contract() -> None:
    pro = T.verify_identity("C-1001", "4321")
    assert T.issue_refund(pro, 40).approved
    assert not T.issue_refund(pro, 60).approved
    ent_past_due = T.verify_identity("C-1003", "2468")
    assert "past_due" in T.issue_refund(ent_past_due, 10).reason


def test_failure_injection() -> None:
    with pytest.raises(T.ToolFailure):
        T.verify_identity("C-1001", "4321", failure_rate=1.0)
