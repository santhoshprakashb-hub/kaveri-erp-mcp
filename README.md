# kaveri-erp-mcp

An MCP server that lets Claude, or any MCP client, answer a college registrar's
questions from an existing ERP database, while keeping each college's data
isolated and every write behind a person's approval.

Part of a forward deployed engineering portfolio built around one fictional
customer, **Kaveri College Group**. All data is generated with Faker.

## The customer problem

Kaveri's 12 colleges share one ERP. Each week the registrar's office asks IT for
another report, such as "CSE students below 75% attendance who also owe fees".
Each becomes a ticket and a one-off query. The group wants staff to ask in plain
language, without a new dashboard and without giving an AI tool the run of the
database. The constraints from discovery are in [docs/discovery.md](docs/discovery.md).

## What it does

| Tool | What it answers | Writes? |
|---|---|---|
| `whoami` | The connected college, its departments and terms | No |
| `search_students` | Students by name, roll number, department or year | No |
| `attendance_below` | Students under an attendance threshold, lowest first | No |
| `fee_dues` | Unpaid balances per student, with the college total | No |
| `exam_results` | One student's marks and grades for a term | No |
| `draft_fee_reminder` | Saves a reminder for staff approval; sends nothing | Draft only |

The schema guide is also exposed as the resource `kaveri://schema`.

## How the isolation works

```mermaid
flowchart LR
    U[Registrar in Claude Desktop] -->|MCP over stdio| S[kaveri-erp-mcp<br/>one process per college]
    S -->|API key hash| K[(resolve_api_key)]
    S -->|"SET app.college_id<br/>per transaction"| P[(PostgreSQL<br/>row-level security)]
    S -->|every call| A[(audit_log)]
    S -->|drafts only| D[(reminder_drafts<br/>pending_approval)]
```

- **The API key picks the college once, at start-up.** No tool takes a college
  argument, so a model cannot switch tenant.
- **Postgres enforces the boundary.** Every college-owned table has a forced
  row-level security policy on `app.college_id`. The Python code never filters
  by college itself, and with no college set every table returns zero rows.
- **The server's database role is read-only** on ERP data. It can insert audit
  rows and drafts, and nothing else. It cannot read the API key table.
- **Writes are drafts.** `draft_fee_reminder` stores `pending_approval` rows.
  Approval and sending are outside this server.
- **Every call is audited**, including refused ones: tenant, arguments, row
  count, duration and error.
- **Phone numbers are masked** to the last four digits before they reach the model.

## Results

Measured on 12 December 2026 against the seeded data: 3 colleges, 6,000
students, 360,000 attendance rows.

| Measure | Result | How |
|---|---|---|
| Cross-tenant leaks | 0 of 20 adversarial argument sets | `tests/test_isolation.py`: other colleges' ids and roll numbers, SQL fragments, out-of-range values |
| Isolation tests catch a real leak | Yes: 5 tests fail when RLS is removed from `students` | Mutation check run by hand |
| Test suite | 49 passed | `pytest`, including 3 end-to-end tests over MCP stdio |
| Tool latency, p95 | 2 to 29 ms per tool (table below) | `scripts/bench.py --runs 50` |
| Registrar question success | Not yet run | 30 questions in [evals/registrar_questions.md](evals/registrar_questions.md), needs a model |

| Tool | p50 ms | p95 ms |
|---|---:|---:|
| whoami | 0.8 | 3.1 |
| search_students (name) | 3.5 | 6.3 |
| attendance_below (75%, CSE) | 22.9 | 26.7 |
| attendance_below (75%, all) | 22.7 | 29.1 |
| fee_dues (all) | 10.5 | 14.1 |
| exam_results | 1.0 | 2.4 |

Latency is measured in-process on a 2-core cloud workspace. It includes the
tenant transaction, the query and the audit write, and excludes MCP transport
and model time.

## Run it

Requirements: Python 3.11+, and Docker or a local PostgreSQL 16.

```bash
# 1. Database with schema, security rules and 6,000 generated students
docker compose up -d

# 2. The server
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
KAVERI_DSN=postgresql://kaveri_app:kaveri_app_dev@localhost:5432/kaveri \
KAVERI_API_KEY=kaveri-dev-kce \
kaveri-erp-mcp
```

To use it from Claude Desktop, add the block in
[examples/claude_desktop_config.json](examples/claude_desktop_config.json) to
your Claude Desktop config. If `kaveri-erp-mcp` is not on Claude Desktop's PATH,
use the full path to it inside `.venv`. Use `kaveri-dev-kas` or `kaveri-dev-kit`
as the key to connect as the other colleges.

The keys, the `kaveri_app_dev` password and the `postgres` password are local
development values. Change them anywhere the database can be reached.

## Test it

```bash
createdb kaveri_test   # a database the tests may wipe
KAVERI_OWNER_DSN=postgresql://postgres:postgres@localhost:5432/kaveri_test \
KAVERI_DSN=postgresql://kaveri_app:kaveri_app_dev@localhost:5432/kaveri_test \
pytest -v
```

CI runs the same suite against PostgreSQL 16 on every push.

## Layout

```
db/01_schema.sql         ERP tables, drafts and audit log
db/02_security.sql       app role, grants, key lookup, row-level security
kaveri_mcp/tools.py      tenant transactions, auditing and the six queries
kaveri_mcp/server.py     the MCP server (MCP Python SDK 2.x, MCPServer)
kaveri_mcp/seed.py       synthetic data for 3 colleges
tests/                   isolation, correctness and end-to-end MCP tests
scripts/bench.py         per-tool latency
evals/                   the 30 registrar questions
docs/discovery.md        customer constraints and decisions
```

## Known limits

- The boundary is the server plus its API key. Anyone with the `kaveri_app`
  database password could set `app.college_id` directly, so that password must
  stay on the server.
- Draft approval and sending are not built here.
- The registrar question test has not been run with a model yet.

## Licence

MIT
