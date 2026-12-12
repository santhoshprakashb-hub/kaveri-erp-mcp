"""MCP server for the Kaveri College Group ERP.

One server process serves one college, chosen by KAVERI_API_KEY. Run it over
stdio from an MCP client such as Claude Desktop:

    KAVERI_DSN=postgresql://kaveri_app:kaveri_app_dev@localhost:5432/kaveri \
    KAVERI_API_KEY=kaveri-dev-kce  python -m kaveri_mcp.server
"""

from __future__ import annotations

import os
from typing import Annotated

import psycopg
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from kaveri_mcp import tools
from kaveri_mcp.tools import Tenant

SCHEMA_GUIDE = """\
Kaveri College Group ERP (one college per connection)

students       roll_no, full_name, department code, year_of_study (1-4); phone numbers are masked
attendance     one row per class session; attendance_below() returns the percentage per student
fee_invoices   tuition, hostel and exam fees per term; fee_dues() nets off payments
exam_results   marks (0-100) and grade per subject per term
reminder_drafts  fee reminders a person must approve; nothing is ever sent from here

Terms are coded like 2026-ODD. Department codes: call whoami().
"""

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)


def build_server(tenant: Tenant) -> MCPServer:
    mcp = MCPServer(
        name="kaveri-erp",
        title=f"Kaveri ERP: {tenant.college_name}",
        instructions=(
            f"You are connected to the ERP of {tenant.college_name} only. "
            "Answer staff questions with these tools. Results are capped at 200 rows; "
            "say so when 'truncated' is true. To contact students, use draft_fee_reminder: "
            "it only saves a draft for a person to approve, so tell the user that."
        ),
    )

    @mcp.resource("kaveri://schema", name="schema", mime_type="text/plain",
                  description="What the ERP holds and how the tools map to it")
    def schema() -> str:
        return SCHEMA_GUIDE

    @mcp.tool(annotations=READ_ONLY)
    def whoami() -> dict:
        """The connected college, its department codes and its terms. Call this first."""
        return tools.whoami(tenant)

    @mcp.tool(annotations=READ_ONLY)
    def search_students(
        query: Annotated[str | None, Field(description="Part of a name or roll number")] = None,
        department: Annotated[str | None, Field(description="Department code, e.g. CSE")] = None,
        year: Annotated[int | None, Field(description="Year of study, 1 to 4")] = None,
        limit: Annotated[int, Field(description="Rows to return, 1 to 200")] = 25,
    ) -> dict:
        """Find students by name, roll number, department or year."""
        return tools.search_students(tenant, query, department, year, limit)

    @mcp.tool(annotations=READ_ONLY)
    def attendance_below(
        threshold_pct: Annotated[float, Field(description="Attendance percentage cut-off")] = 75.0,
        department: Annotated[str | None, Field(description="Department code, e.g. CSE")] = None,
        term: Annotated[str | None, Field(description="Term code; latest term if omitted")] = None,
        limit: Annotated[int, Field(description="Rows to return, 1 to 200")] = 50,
    ) -> dict:
        """Students whose attendance in a term is below a threshold, lowest first."""
        return tools.attendance_below(tenant, threshold_pct, department, term, limit)

    @mcp.tool(annotations=READ_ONLY)
    def fee_dues(
        department: Annotated[str | None, Field(description="Department code, e.g. CSE")] = None,
        min_due_inr: Annotated[float, Field(description="Only students owing at least this many rupees")] = 1.0,
        fee_type: Annotated[str | None, Field(description="tuition, hostel or exam")] = None,
        limit: Annotated[int, Field(description="Rows to return, 1 to 200")] = 50,
    ) -> dict:
        """Students with unpaid fees, largest balance first, with the total outstanding."""
        return tools.fee_dues(tenant, department, min_due_inr, fee_type, limit)

    @mcp.tool(annotations=READ_ONLY)
    def exam_results(
        roll_no: Annotated[str, Field(description="Student roll number")],
        term: Annotated[str | None, Field(description="Term code; latest term if omitted")] = None,
    ) -> dict:
        """One student's marks and grades for a term."""
        return tools.exam_results(tenant, roll_no, term)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False))
    def draft_fee_reminder(
        student_ids: Annotated[list[int], Field(description="student_id values from another tool")],
        message: Annotated[str, Field(description="Reminder text, 10 to 600 characters")],
    ) -> dict:
        """Save a fee reminder as a draft for staff approval. It does not send anything."""
        return tools.draft_fee_reminder(tenant, student_ids, message)

    return mcp


def main() -> None:
    dsn = os.environ.get("KAVERI_DSN", "postgresql://kaveri_app:kaveri_app_dev@localhost:5432/kaveri")
    api_key = os.environ.get("KAVERI_API_KEY")
    if not api_key:
        raise SystemExit("Set KAVERI_API_KEY to the key of the college this server serves")
    conn = psycopg.connect(dsn, autocommit=True)
    tenant = Tenant.from_api_key(conn, api_key)
    build_server(tenant).run("stdio")


if __name__ == "__main__":
    main()
