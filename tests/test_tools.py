"""Tool answers match the same question asked directly of the database."""

from __future__ import annotations

import pytest

from kaveri_mcp import tools
from kaveri_mcp.tools import ToolError, mask_phone


def test_attendance_matches_direct_sql(owner, kce):
    expected = owner.execute(
        """
        SELECT count(*) FROM (
            SELECT a.student_id FROM attendance a
            JOIN students s ON s.id = a.student_id JOIN colleges c ON c.id = s.college_id
            JOIN departments d ON d.id = s.department_id
            WHERE c.code = 'KCE' AND d.code = 'CSE'
            GROUP BY a.student_id
            HAVING round(100.0 * count(*) FILTER (WHERE a.present) / count(*), 1) < 75
        ) x
        """).fetchone()[0]
    result = tools.attendance_below(kce, 75, "cse", limit=200)
    assert result["count"] == expected
    pcts = [r["attendance_pct"] for r in result["rows"]]
    assert pcts == sorted(pcts) and all(p < 75 for p in pcts)


def test_fee_dues_total_matches_direct_sql(owner, kce):
    expected = owner.execute(
        """
        SELECT sum(i.amount_inr - coalesce(p.paid, 0))
        FROM fee_invoices i JOIN colleges c ON c.id = i.college_id
        LEFT JOIN (SELECT invoice_id, sum(amount_inr) paid FROM fee_payments GROUP BY invoice_id) p
               ON p.invoice_id = i.id
        WHERE c.code = 'KCE'
        """).fetchone()[0]
    result = tools.fee_dues(kce, min_due_inr=0, limit=200)
    assert result["total_due_inr"] == pytest.approx(float(expected))


def test_results_are_capped_and_flagged(kce):
    result = tools.search_students(kce, limit=10)
    assert result["returned"] == 10 and result["truncated"] is True and result["count"] > 10


def test_phone_numbers_are_masked(kce):
    row = tools.search_students(kce, limit=1)["rows"][0]
    assert row["phone"].startswith("******") and len(row["phone"]) == 10


def test_mask_phone():
    assert mask_phone("+91 9876543210") == "******3210"
    assert mask_phone("12") == "******"


def test_unknown_department_lists_valid_codes(kce):
    with pytest.raises(ToolError, match="Known: BCOM, CIVIL, CSE, ECE, MECH"):
        tools.attendance_below(kce, department="ARTS")


def test_exam_results_for_own_student(kce):
    roll = tools.search_students(kce, limit=1)["rows"][0]["roll_no"]
    result = tools.exam_results(kce, roll.lower())
    assert result["count"] == 3 and all(0 <= r["marks"] <= 100 for r in result["rows"])


def test_draft_is_saved_for_approval_not_sent(owner, kce):
    ids = [r["student_id"] for r in tools.fee_dues(kce, limit=3)["rows"]]
    draft = tools.draft_fee_reminder(kce, ids, "Your fee payment is pending. Please pay this week.")
    assert draft["status"] == "pending_approval" and draft["recipients"] == len(ids)
    stored = owner.execute("SELECT status, decided_by FROM reminder_drafts WHERE id = %s", (draft["id"],)).fetchone()
    assert stored == ("pending_approval", None)


def test_every_call_is_audited_including_failures(owner, kce):
    before = owner.execute("SELECT count(*) FROM audit_log").fetchone()[0]
    tools.whoami(kce)
    with pytest.raises(ToolError):
        tools.exam_results(kce, "NOPE0000")
    rows = owner.execute(
        "SELECT tool, ok, error IS NOT NULL FROM audit_log ORDER BY id DESC LIMIT 2").fetchall()
    assert owner.execute("SELECT count(*) FROM audit_log").fetchone()[0] == before + 2
    assert rows == [("exam_results", False, True), ("whoami", True, False)]
