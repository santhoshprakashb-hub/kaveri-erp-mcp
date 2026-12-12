-- Kaveri College Group: a synthetic college ERP.
-- Every row that belongs to a college carries college_id, and row-level
-- security (02_security.sql) makes the app role see one college at a time.

CREATE TABLE colleges (
    id          serial PRIMARY KEY,
    code        text UNIQUE NOT NULL,
    name        text NOT NULL,
    city        text NOT NULL
);

-- One API key per college. Only the SHA-256 hash is stored.
CREATE TABLE api_keys (
    id          serial PRIMARY KEY,
    college_id  int NOT NULL REFERENCES colleges(id),
    key_hash    text UNIQUE NOT NULL,
    label       text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    revoked_at  timestamptz
);

CREATE TABLE departments (
    id          serial PRIMARY KEY,
    college_id  int NOT NULL REFERENCES colleges(id),
    code        text NOT NULL,
    name        text NOT NULL,
    UNIQUE (college_id, code)
);

CREATE TABLE students (
    id             serial PRIMARY KEY,
    college_id     int NOT NULL REFERENCES colleges(id),
    department_id  int NOT NULL REFERENCES departments(id),
    roll_no        text NOT NULL,
    full_name      text NOT NULL,
    year_of_study  int NOT NULL CHECK (year_of_study BETWEEN 1 AND 4),
    email          text NOT NULL,
    phone          text NOT NULL,
    UNIQUE (college_id, roll_no)
);

CREATE TABLE terms (
    id          serial PRIMARY KEY,
    code        text UNIQUE NOT NULL,      -- e.g. 2026-ODD
    starts_on   date NOT NULL,
    ends_on     date NOT NULL
);

-- One row per student per class session.
CREATE TABLE attendance (
    id          bigserial PRIMARY KEY,
    college_id  int NOT NULL REFERENCES colleges(id),
    student_id  int NOT NULL REFERENCES students(id),
    term_id     int NOT NULL REFERENCES terms(id),
    session_on  date NOT NULL,
    present     boolean NOT NULL
);
CREATE INDEX attendance_student_term ON attendance (college_id, student_id, term_id);

CREATE TABLE fee_invoices (
    id           serial PRIMARY KEY,
    college_id   int NOT NULL REFERENCES colleges(id),
    student_id   int NOT NULL REFERENCES students(id),
    term_id      int NOT NULL REFERENCES terms(id),
    fee_type     text NOT NULL,             -- tuition, hostel, exam
    amount_inr   numeric(12,2) NOT NULL CHECK (amount_inr >= 0),
    due_on       date NOT NULL
);
CREATE INDEX fee_invoices_student ON fee_invoices (college_id, student_id);

CREATE TABLE fee_payments (
    id           serial PRIMARY KEY,
    college_id   int NOT NULL REFERENCES colleges(id),
    invoice_id   int NOT NULL REFERENCES fee_invoices(id),
    amount_inr   numeric(12,2) NOT NULL CHECK (amount_inr > 0),
    paid_on      date NOT NULL
);
CREATE INDEX fee_payments_invoice ON fee_payments (college_id, invoice_id);

CREATE TABLE exam_results (
    id           serial PRIMARY KEY,
    college_id   int NOT NULL REFERENCES colleges(id),
    student_id   int NOT NULL REFERENCES students(id),
    term_id      int NOT NULL REFERENCES terms(id),
    subject_code text NOT NULL,
    subject_name text NOT NULL,
    marks        int NOT NULL CHECK (marks BETWEEN 0 AND 100),
    grade        text NOT NULL
);
CREATE INDEX exam_results_student ON exam_results (college_id, student_id, term_id);

-- The one write path: the model drafts, a person approves elsewhere.
CREATE TABLE reminder_drafts (
    id            serial PRIMARY KEY,
    college_id    int NOT NULL REFERENCES colleges(id),
    student_ids   int[] NOT NULL,
    message       text NOT NULL,
    status        text NOT NULL DEFAULT 'pending_approval'
                  CHECK (status IN ('pending_approval', 'approved', 'rejected')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    decided_by    text,
    decided_at    timestamptz
);

-- Every tool call, successful or not.
CREATE TABLE audit_log (
    id            bigserial PRIMARY KEY,
    college_id    int NOT NULL REFERENCES colleges(id),
    tool          text NOT NULL,
    arguments     jsonb NOT NULL,
    row_count     int,
    duration_ms   numeric(10,2) NOT NULL,
    ok            boolean NOT NULL,
    error         text,
    called_at     timestamptz NOT NULL DEFAULT now()
);
