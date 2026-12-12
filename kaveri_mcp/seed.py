"""Seed the synthetic Kaveri College Group ERP.

Run as the database owner (not kaveri_app). Everything here is generated:
names, phone numbers and emails come from Faker and belong to nobody.

    python -m kaveri_mcp.seed --students-per-college 2000
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import os
import random

import psycopg
from faker import Faker

COLLEGES = [
    ("KCE", "Kaveri College of Engineering", "Coimbatore"),
    ("KAS", "Kaveri Arts and Science College", "Erode"),
    ("KIT", "Kaveri Institute of Technology", "Salem"),
]
DEPARTMENTS = [
    ("CSE", "Computer Science and Engineering"),
    ("ECE", "Electronics and Communication Engineering"),
    ("MECH", "Mechanical Engineering"),
    ("CIVIL", "Civil Engineering"),
    ("BCOM", "Commerce"),
]
SUBJECTS = {
    "CSE": [("CS301", "Data Structures"), ("CS302", "Database Systems"), ("CS303", "Operating Systems")],
    "ECE": [("EC301", "Signals and Systems"), ("EC302", "Digital Electronics"), ("EC303", "Microprocessors")],
    "MECH": [("ME301", "Thermodynamics"), ("ME302", "Fluid Mechanics"), ("ME303", "Machine Design")],
    "CIVIL": [("CE301", "Structural Analysis"), ("CE302", "Surveying"), ("CE303", "Geotechnics")],
    "BCOM": [("BC301", "Financial Accounting"), ("BC302", "Business Law"), ("BC303", "Taxation")],
}
TERM = ("2026-ODD", dt.date(2026, 7, 1), dt.date(2026, 11, 30))
SESSIONS_PER_TERM = 60


def dev_key(code: str) -> str:
    """Development API keys. Printed by the seeder, never used outside a laptop."""
    return f"kaveri-dev-{code.lower()}"


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def grade_for(marks: int) -> str:
    for floor, grade in ((90, "O"), (80, "A+"), (70, "A"), (60, "B+"), (50, "B"), (40, "C")):
        if marks >= floor:
            return grade
    return "F"


def copy_rows(cur: psycopg.Cursor, table: str, columns: list[str], rows: list[tuple]) -> None:
    with cur.copy(f"COPY {table} ({', '.join(columns)}) FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)


def seed(dsn: str, students_per_college: int, seed_value: int) -> None:
    rng = random.Random(seed_value)
    fake = Faker("en_IN")
    Faker.seed(seed_value)

    session_days = []
    day = TERM[1]
    while len(session_days) < SESSIONS_PER_TERM:
        if day.weekday() < 5:
            session_days.append(day)
        day += dt.timedelta(days=2)

    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "TRUNCATE audit_log, reminder_drafts, exam_results, fee_payments, fee_invoices, "
            "attendance, terms, students, departments, api_keys, colleges RESTART IDENTITY CASCADE"
        )
        cur.execute("INSERT INTO terms (code, starts_on, ends_on) VALUES (%s, %s, %s) RETURNING id", TERM)
        term_id = cur.fetchone()[0]

        for code, name, city in COLLEGES:
            cur.execute("INSERT INTO colleges (code, name, city) VALUES (%s, %s, %s) RETURNING id", (code, name, city))
            college_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO api_keys (college_id, key_hash, label) VALUES (%s, %s, %s)",
                (college_id, key_hash(dev_key(code)), "development key"),
            )

            dept_ids = {}
            for dcode, dname in DEPARTMENTS:
                cur.execute(
                    "INSERT INTO departments (college_id, code, name) VALUES (%s, %s, %s) RETURNING id",
                    (college_id, dcode, dname),
                )
                dept_ids[dcode] = cur.fetchone()[0]

            student_rows = []
            for n in range(students_per_college):
                dcode = rng.choice(list(dept_ids))
                year = rng.randint(1, 4)
                student_rows.append((
                    college_id, dept_ids[dcode], f"{code}{26 - year}{dcode}{n:04d}",
                    fake.name(), year, f"student{n:04d}@{code.lower()}.kaveri.example",
                    f"+91 9{rng.randint(100000000, 999999999)}",
                ))
            copy_rows(cur, "students",
                      ["college_id", "department_id", "roll_no", "full_name", "year_of_study", "email", "phone"],
                      student_rows)
            cur.execute(
                "SELECT s.id, d.code FROM students s JOIN departments d ON d.id = s.department_id "
                "WHERE s.college_id = %s ORDER BY s.id", (college_id,))
            students = cur.fetchall()

            attendance, invoices, results = [], [], []
            for sid, dcode in students:
                # Most students attend well; a tail does not, which is what the registrar asks about.
                rate = rng.betavariate(9, 2)
                attendance.extend(
                    (college_id, sid, term_id, d, rng.random() < rate) for d in session_days)
                invoices.append((college_id, sid, term_id, "tuition", rng.choice([45000, 55000, 65000]), dt.date(2026, 8, 15)))
                invoices.append((college_id, sid, term_id, "exam", 2500, dt.date(2026, 10, 15)))
                if rng.random() < 0.35:
                    invoices.append((college_id, sid, term_id, "hostel", 38000, dt.date(2026, 8, 31)))
                for scode, sname in SUBJECTS[dcode]:
                    marks = max(0, min(100, int(rng.gauss(66, 14))))
                    results.append((college_id, sid, term_id, scode, sname, marks, grade_for(marks)))

            copy_rows(cur, "attendance", ["college_id", "student_id", "term_id", "session_on", "present"], attendance)
            copy_rows(cur, "fee_invoices", ["college_id", "student_id", "term_id", "fee_type", "amount_inr", "due_on"], invoices)
            copy_rows(cur, "exam_results", ["college_id", "student_id", "term_id", "subject_code", "subject_name", "marks", "grade"], results)

            cur.execute("SELECT id, amount_inr FROM fee_invoices WHERE college_id = %s ORDER BY id", (college_id,))
            payments = []
            for inv_id, amount in cur.fetchall():
                roll = rng.random()
                if roll < 0.78:      # paid in full
                    payments.append((college_id, inv_id, amount, dt.date(2026, 8, rng.randint(1, 28))))
                elif roll < 0.90:    # part paid
                    payments.append((college_id, inv_id, round(float(amount) * rng.choice([0.25, 0.5, 0.75])), dt.date(2026, 9, rng.randint(1, 28))))
                # else: nothing paid yet
            copy_rows(cur, "fee_payments", ["college_id", "invoice_id", "amount_inr", "paid_on"], payments)
            print(f"{code}: {len(students)} students, {len(attendance)} attendance rows, "
                  f"{len(invoices)} invoices, key {dev_key(code)}")
        conn.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dsn", default=os.environ.get("KAVERI_OWNER_DSN", "postgresql://postgres@localhost:5432/kaveri"))
    parser.add_argument("--students-per-college", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()
    seed(args.dsn, args.students_per_college, args.seed)


if __name__ == "__main__":
    main()
