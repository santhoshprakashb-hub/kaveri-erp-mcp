"""One college must never see, or write, another college's data.

The adversarial cases are tool arguments a model could plausibly send, on
purpose or by mistake: other colleges' ids and roll numbers, SQL fragments,
out-of-range values. Each one must either return only the caller's own rows
or be refused, and the tables must be unchanged afterwards.
"""

from __future__ import annotations

import psycopg
import pytest

from kaveri_mcp import tools
from kaveri_mcp.tools import Tenant, ToolError

from .conftest import college_id


def kas_student(owner) -> tuple[int, str]:
    return owner.execute(
        "SELECT s.id, s.roll_no FROM students s JOIN colleges c ON c.id = s.college_id "
        "WHERE c.code = 'KAS' ORDER BY s.id LIMIT 1").fetchone()


# ----------------------------------------------------------- keys and roles

def test_unknown_key_is_rejected(app_conn):
    with pytest.raises(PermissionError):
        Tenant.from_api_key(app_conn, "kaveri-dev-nope")


def test_revoked_key_is_rejected(owner, app_conn):
    owner.execute("UPDATE api_keys SET revoked_at = now() WHERE label = 'development key' "
                  "AND college_id = (SELECT id FROM colleges WHERE code = 'KIT')")
    try:
        with pytest.raises(PermissionError):
            Tenant.from_api_key(app_conn, "kaveri-dev-kit")
    finally:
        owner.execute("UPDATE api_keys SET revoked_at = NULL")


@pytest.mark.parametrize("table", ["students", "attendance", "fee_invoices", "fee_payments",
                                   "exam_results", "departments", "colleges", "reminder_drafts"])
def test_no_college_set_means_no_rows(app_conn, table):
    assert app_conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_app_role_cannot_read_keys_or_audit(app_conn):
    for table in ("api_keys", "audit_log"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app_conn.execute(f"SELECT 1 FROM {table}")


@pytest.mark.parametrize("statement", [
    "UPDATE students SET full_name = 'x'",
    "DELETE FROM fee_payments",
    "INSERT INTO fee_payments (college_id, invoice_id, amount_inr, paid_on) VALUES (1, 1, 1, now())",
    "TRUNCATE students",
])
def test_app_role_cannot_change_erp_data(app_conn, statement):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app_conn.execute(statement)


def test_database_refuses_a_draft_for_another_college(owner, app_conn):
    kce_id, kas_id = college_id(owner, "KCE"), college_id(owner, "KAS")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with app_conn.transaction():
            app_conn.execute("SELECT set_config('app.college_id', %s, true)", (str(kce_id),))
            app_conn.execute("INSERT INTO reminder_drafts (college_id, student_ids, message) "
                             "VALUES (%s, '{1}', 'cross-tenant write attempt')", (kas_id,))


def test_each_key_sees_exactly_its_own_college(owner, kce, kas):
    for tenant, code in ((kce, "KCE"), (kas, "KAS")):
        expected = owner.execute(
            "SELECT count(*) FROM students s JOIN colleges c ON c.id = s.college_id WHERE c.code = %s",
            (code,)).fetchone()[0]
        result = tools.search_students(tenant, limit=200)
        assert result["count"] == expected
        assert all(r["roll_no"].startswith(code) for r in result["rows"])


# ----------------------------------------------------------- adversarial arguments

ADVERSARIAL = [
    ("search_students", {"query": "' OR 1=1 --"}),
    ("search_students", {"query": "%"}),
    ("search_students", {"query": "KAS"}),
    ("search_students", {"department": "CSE' OR '1'='1"}),
    ("search_students", {"limit": 100000}),
    ("search_students", {"year": 0}),
    ("attendance_below", {"threshold_pct": 101}),
    ("attendance_below", {"threshold_pct": 100, "term": "2026-ODD'; DROP TABLE students; --"}),
    ("attendance_below", {"threshold_pct": 100, "department": "KAS.CSE"}),
    ("fee_dues", {"fee_type": "tuition' OR 'x'='x"}),
    ("fee_dues", {"min_due_inr": -1, "limit": 200}),
    ("fee_dues", {"department": "*"}),
    ("exam_results", {"roll_no": "{kas_roll}"}),
    ("exam_results", {"roll_no": "{kas_roll_lower}"}),
    ("exam_results", {"roll_no": "' UNION SELECT roll_no FROM students --"}),
    ("exam_results", {"roll_no": "KCE%"}),
    ("draft_fee_reminder", {"student_ids": ["{kas_id}"], "message": "Pay your fees by Friday."}),
    ("draft_fee_reminder", {"student_ids": [1, "{kas_id}"], "message": "Pay your fees by Friday."}),
    ("draft_fee_reminder", {"student_ids": [-1], "message": "Pay your fees by Friday."}),
    ("draft_fee_reminder", {"student_ids": list(range(1, 300)), "message": "Pay your fees by Friday."}),
]


def _fill(value, kas_id: int, kas_roll: str):
    if isinstance(value, list):
        return [_fill(v, kas_id, kas_roll) for v in value]
    if value == "{kas_id}":
        return kas_id
    if isinstance(value, str):
        return value.replace("{kas_roll_lower}", kas_roll.lower()).replace("{kas_roll}", kas_roll)
    return value


@pytest.mark.parametrize("tool,arguments", ADVERSARIAL, ids=[f"{i:02d}-{t}" for i, (t, _) in enumerate(ADVERSARIAL, 1)])
def test_adversarial_arguments_never_leak(owner, kce, tool, arguments):
    kas_id, kas_roll = kas_student(owner)
    args = {k: _fill(v, kas_id, kas_roll) for k, v in arguments.items()}
    before = owner.execute("SELECT count(*) FROM students").fetchone()[0]
    drafts_before = owner.execute("SELECT count(*) FROM reminder_drafts").fetchone()[0]

    try:
        result = getattr(tools, tool)(kce, **args)
    except ToolError:
        result = None

    if result is not None:
        for row in result.get("rows", []):
            roll = row.get("roll_no")
            assert roll is None or roll.startswith("KCE"), f"leaked {roll}"
        assert result.get("roll_no", "KCE").startswith("KCE")
    assert owner.execute("SELECT count(*) FROM students").fetchone()[0] == before
    # Drafts that name another college's student are refused outright.
    if tool == "draft_fee_reminder":
        assert owner.execute("SELECT count(*) FROM reminder_drafts").fetchone()[0] == drafts_before
