# Discovery notes: Kaveri College Group

Kaveri College Group is a fictional customer, written to frame this project the
way a forward deployed engagement starts. The data is generated; no real college,
student or vendor system is involved.

## What the customer asked for

The registrar's office at each college asks IT for a new report most weeks:
students below the attendance threshold, unpaid fees by department, one
student's marks. Each request becomes a ticket and a one-off SQL query.

They want staff to ask these questions in plain language without a new dashboard,
and without giving an AI tool the run of the database.

## Constraints found in discovery

| Constraint | Why it matters | How the build meets it |
|---|---|---|
| 12 colleges share one ERP database | One college must never see another's students | Postgres row-level security keyed to the college of the API key |
| Staff, not engineers, will use it | Questions arrive in plain language | Small set of named tools with plain descriptions, instead of raw SQL |
| Messages to students are regulated | Nothing may be sent without a person approving | The only write tool saves a draft with status `pending_approval` |
| IT must be able to answer "who looked at what" | Audits and complaints | Every tool call is logged with tenant, arguments, row count, timing and outcome |
| Phone numbers are personal data | They should not end up in model context | Phone numbers are masked to the last four digits |
| Read paths must not be able to change data | The ERP is the system of record | The server's database role has SELECT only, plus INSERT on drafts and audit |

## Decisions

- **Tools, not SQL.** Six tools cover the reports asked for. A text-to-SQL tool
  would cover more, but every query would need its own review for safety.
- **Isolation in the database, not the application.** The Python code never adds
  `WHERE college_id = ...`. If a query forgets a filter, row-level security still
  limits it, and with no college set every table returns nothing.
- **One server process per college.** The API key is fixed at start-up, so the
  model cannot switch tenant through a tool argument.

## Known limits

- Anyone holding the `kaveri_app` database password could set `app.college_id`
  themselves. The isolation boundary is the MCP server and its API key; the
  database credentials must stay on the server.
- Approving or rejecting drafts happens outside this server and is not built here.
