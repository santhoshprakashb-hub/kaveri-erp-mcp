"""The ERP operations behind each MCP tool.

Every function runs inside `Tenant.run`, which opens a transaction, pins it to
one college with `app.college_id`, and records the call in `audit_log`.
Row-level security in Postgres does the isolation; the Python code never adds
its own `WHERE college_id = ...`, so a bug here cannot widen what a key sees.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable

import psycopg
from mcp.server.mcpserver.exceptions import ToolError as MCPToolError
from psycopg.rows import dict_row

MAX_ROWS = 200


class ToolError(MCPToolError):
    """A bad request from the caller. The MCP SDK passes its message to the model;
    any other exception reaches the model only as a generic error."""


@dataclass(frozen=True)
class Tenant:
    conn: psycopg.Connection
    college_id: int
    college_code: str
    college_name: str

    @classmethod
    def from_api_key(cls, conn: psycopg.Connection, api_key: str) -> "Tenant":
        digest = hashlib.sha256(api_key.encode()).hexdigest()
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("SELECT college_id, college_code, college_name FROM resolve_api_key(%s)", (digest,))
            row = cur.fetchone()
        if row is None:
            raise PermissionError("Unknown or revoked API key")
        return cls(conn, row[0], row[1], row[2])

    def run(self, tool: str, arguments: dict[str, Any], fn: Callable[[psycopg.Cursor], Any]) -> Any:
        started = time.perf_counter()
        result, error = None, None
        try:
            with self.conn.transaction(), self.conn.cursor(row_factory=dict_row) as cur:
                cur.execute("SELECT set_config('app.college_id', %s, true)", (str(self.college_id),))
                result = fn(cur)
            return result
        except ToolError as exc:
            error = str(exc)
            raise
        except psycopg.Error as exc:
            error = type(exc).__name__
            raise ToolError("The ERP query failed. Try narrower arguments.") from exc
        finally:
            self._audit(tool, arguments, result, error, (time.perf_counter() - started) * 1000)

    def _audit(self, tool: str, arguments: dict, result: Any, error: str | None, ms: float) -> None:
        rows = None
        if isinstance(result, dict):
            rows = result.get("count", len(result.get("rows", [])))
        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.execute("SELECT set_config('app.college_id', %s, true)", (str(self.college_id),))
            cur.execute(
                "INSERT INTO audit_log (college_id, tool, arguments, row_count, duration_ms, ok, error) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (self.college_id, tool, json.dumps(arguments, default=str), rows, round(ms, 2), error is None, error),
            )


# ---------------------------------------------------------------- helpers

def _limit(limit: int) -> int:
    if not 1 <= limit <= MAX_ROWS:
        raise ToolError(f"limit must be between 1 and {MAX_ROWS}")
    return limit


def _department(cur: psycopg.Cursor, code: str | None) -> int | None:
    if code is None:
        return None
    cur.execute("SELECT id FROM departments WHERE code = %s", (code.upper(),))
    row = cur.fetchone()
    if row is None:
        cur.execute("SELECT string_agg(code, ', ' ORDER BY code) AS codes FROM departments")
        raise ToolError(f"Unknown department {code!r}. Known: {cur.fetchone()['codes']}")
    return row["id"]


def _term(cur: psycopg.Cursor, code: str | None) -> int:
    if code is None:
        cur.execute("SELECT id FROM terms ORDER BY starts_on DESC LIMIT 1")
    else:
        cur.execute("SELECT id FROM terms WHERE code = %s", (code,))
    row = cur.fetchone()
    if row is None:
        raise ToolError(f"Unknown term {code!r}")
    return row["id"]


def mask_phone(phone: str) -> str:
    """Show only the last four digits: enough to confirm, not enough to call."""
    digits = [c for c in phone if c.isdigit()]
    return "******" + "".join(digits[-4:]) if len(digits) >= 4 else "******"


def _clean(row: dict) -> dict:
    out = {}
    for key, value in row.items():
        if key == "phone":
            value = mask_phone(value)
        elif isinstance(value, Decimal):
            value = float(value)
        out[key] = value
    return out


def _page(rows: list[dict], count: int, limit: int) -> dict:
    return {"count": count, "returned": len(rows), "truncated": count > limit, "rows": [_clean(r) for r in rows]}


# ---------------------------------------------------------------- tools

def whoami(t: Tenant) -> dict:
    def q(cur):
        cur.execute("SELECT code, name, city FROM colleges")
        college = cur.fetchone()
        cur.execute("SELECT code, name FROM departments ORDER BY code")
        departments = cur.fetchall()
        cur.execute("SELECT code, starts_on, ends_on FROM terms ORDER BY starts_on DESC")
        terms = [{**r, "starts_on": str(r["starts_on"]), "ends_on": str(r["ends_on"])} for r in cur.fetchall()]
        return {"college": college, "departments": departments, "terms": terms, "count": 1}
    return t.run("whoami", {}, q)


def search_students(t: Tenant, query: str | None = None, department: str | None = None,
                    year: int | None = None, limit: int = 25) -> dict:
    args = {"query": query, "department": department, "year": year, "limit": limit}
    limit = _limit(limit)
    if year is not None and not 1 <= year <= 4:
        raise ToolError("year must be between 1 and 4")

    def q(cur):
        dept_id = _department(cur, department)
        where, params = ["TRUE"], []
        if query:
            where.append("(s.full_name ILIKE %s OR s.roll_no ILIKE %s)")
            params += [f"%{query}%", f"%{query}%"]
        if dept_id is not None:
            where.append("s.department_id = %s")
            params.append(dept_id)
        if year is not None:
            where.append("s.year_of_study = %s")
            params.append(year)
        cur.execute(
            f"SELECT s.id AS student_id, s.roll_no, s.full_name, d.code AS department, s.year_of_study, "
            f"s.email, s.phone, count(*) OVER () AS total "
            f"FROM students s JOIN departments d ON d.id = s.department_id "
            f"WHERE {' AND '.join(where)} ORDER BY s.roll_no LIMIT %s",
            params + [limit],
        )
        rows = cur.fetchall()
        total = rows[0]["total"] if rows else 0
        for r in rows:
            r.pop("total")
        return _page(rows, total, limit)
    return t.run("search_students", args, q)


def attendance_below(t: Tenant, threshold_pct: float = 75.0, department: str | None = None,
                     term: str | None = None, limit: int = 50) -> dict:
    args = {"threshold_pct": threshold_pct, "department": department, "term": term, "limit": limit}
    limit = _limit(limit)
    if not 0 <= threshold_pct <= 100:
        raise ToolError("threshold_pct must be between 0 and 100")

    def q(cur):
        dept_id = _department(cur, department)
        term_id = _term(cur, term)
        cur.execute(
            """
            WITH pct AS (
                SELECT a.student_id,
                       round(100.0 * count(*) FILTER (WHERE a.present) / count(*), 1) AS attendance_pct,
                       count(*) AS sessions
                FROM attendance a WHERE a.term_id = %(term)s GROUP BY a.student_id
            )
            SELECT s.id AS student_id, s.roll_no, s.full_name, d.code AS department, s.year_of_study,
                   p.attendance_pct, p.sessions, count(*) OVER () AS total
            FROM pct p JOIN students s ON s.id = p.student_id JOIN departments d ON d.id = s.department_id
            WHERE p.attendance_pct < %(threshold)s AND (%(dept)s::int IS NULL OR s.department_id = %(dept)s)
            ORDER BY p.attendance_pct, s.roll_no LIMIT %(limit)s
            """,
            {"term": term_id, "threshold": threshold_pct, "dept": dept_id, "limit": limit},
        )
        rows = cur.fetchall()
        total = rows[0]["total"] if rows else 0
        for r in rows:
            r.pop("total")
        return _page(rows, total, limit)
    return t.run("attendance_below", args, q)


def fee_dues(t: Tenant, department: str | None = None, min_due_inr: float = 1.0,
             fee_type: str | None = None, limit: int = 50) -> dict:
    args = {"department": department, "min_due_inr": min_due_inr, "fee_type": fee_type, "limit": limit}
    limit = _limit(limit)
    if fee_type is not None and fee_type not in {"tuition", "hostel", "exam"}:
        raise ToolError("fee_type must be tuition, hostel or exam")

    def q(cur):
        dept_id = _department(cur, department)
        cur.execute(
            """
            WITH due AS (
                SELECT i.student_id,
                       sum(i.amount_inr - coalesce(p.paid, 0)) AS due_inr,
                       min(i.due_on) FILTER (WHERE i.amount_inr > coalesce(p.paid, 0)) AS oldest_due_on
                FROM fee_invoices i
                LEFT JOIN (SELECT invoice_id, sum(amount_inr) AS paid FROM fee_payments GROUP BY invoice_id) p
                       ON p.invoice_id = i.id
                WHERE %(fee_type)s::text IS NULL OR i.fee_type = %(fee_type)s
                GROUP BY i.student_id
            )
            SELECT s.id AS student_id, s.roll_no, s.full_name, d.code AS department, s.year_of_study,
                   due.due_inr, due.oldest_due_on::text, count(*) OVER () AS total,
                   sum(due.due_inr) OVER () AS total_due_inr
            FROM due JOIN students s ON s.id = due.student_id JOIN departments d ON d.id = s.department_id
            WHERE due.due_inr >= %(min_due)s AND (%(dept)s::int IS NULL OR s.department_id = %(dept)s)
            ORDER BY due.due_inr DESC, s.roll_no LIMIT %(limit)s
            """,
            {"fee_type": fee_type, "min_due": min_due_inr, "dept": dept_id, "limit": limit},
        )
        rows = cur.fetchall()
        total = rows[0]["total"] if rows else 0
        total_due = float(rows[0]["total_due_inr"]) if rows else 0.0
        for r in rows:
            r.pop("total"); r.pop("total_due_inr")
        return {**_page(rows, total, limit), "total_due_inr": total_due}
    return t.run("fee_dues", args, q)


def exam_results(t: Tenant, roll_no: str, term: str | None = None) -> dict:
    args = {"roll_no": roll_no, "term": term}

    def q(cur):
        term_id = _term(cur, term)
        cur.execute("SELECT id, full_name FROM students WHERE roll_no = %s", (roll_no.upper(),))
        student = cur.fetchone()
        if student is None:
            # Same answer whether the roll number is in another college or nowhere.
            raise ToolError(f"No student with roll number {roll_no!r} in this college")
        cur.execute(
            "SELECT subject_code, subject_name, marks, grade FROM exam_results "
            "WHERE student_id = %s AND term_id = %s ORDER BY subject_code",
            (student["id"], term_id),
        )
        rows = cur.fetchall()
        return {"roll_no": roll_no.upper(), "full_name": student["full_name"], "count": len(rows),
                "rows": rows}
    return t.run("exam_results", args, q)


def draft_fee_reminder(t: Tenant, student_ids: list[int], message: str) -> dict:
    """Store a reminder for a person to approve. Nothing is sent."""
    args = {"student_ids": student_ids, "message": message}
    if not 1 <= len(student_ids) <= MAX_ROWS:
        raise ToolError(f"Give between 1 and {MAX_ROWS} student ids")
    if not 10 <= len(message) <= 600:
        raise ToolError("message must be 10 to 600 characters")

    def q(cur):
        ids = sorted(set(student_ids))
        cur.execute("SELECT id FROM students WHERE id = ANY(%s)", (ids,))
        found = {r["id"] for r in cur.fetchall()}
        missing = [i for i in ids if i not in found]
        if missing:
            raise ToolError(f"Not students of this college: {missing[:10]}")
        cur.execute(
            "INSERT INTO reminder_drafts (college_id, student_ids, message) VALUES (%s, %s, %s) "
            "RETURNING id, status, created_at::text",
            (t.college_id, ids, message),
        )
        draft = cur.fetchone()
        return {**draft, "recipients": len(ids), "count": 1,
                "note": "Saved as a draft. A staff member must approve it before anything is sent."}
    return t.run("draft_fee_reminder", args, q)
