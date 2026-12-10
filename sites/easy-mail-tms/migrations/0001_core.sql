CREATE TABLE employee_profiles (
    owner_id TEXT NOT NULL,
    employee_id TEXT NOT NULL,
    timezone TEXT NOT NULL DEFAULT 'Europe/Moscow',
    created_at TEXT NOT NULL,
    PRIMARY KEY (owner_id, employee_id)
);

CREATE TABLE work_calendars (
    owner_id TEXT NOT NULL,
    employee_id TEXT NOT NULL,
    weekday INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    planned_hundredths INTEGER NOT NULL CHECK (planned_hundredths BETWEEN 0 AND 2400),
    PRIMARY KEY (owner_id, employee_id, weekday),
    FOREIGN KEY (owner_id, employee_id) REFERENCES employee_profiles(owner_id, employee_id)
);

CREATE TABLE calendar_exceptions (
    owner_id TEXT NOT NULL,
    employee_id TEXT NOT NULL,
    work_date TEXT NOT NULL,
    planned_hundredths INTEGER NOT NULL CHECK (planned_hundredths BETWEEN 0 AND 2400),
    PRIMARY KEY (owner_id, employee_id, work_date),
    FOREIGN KEY (owner_id, employee_id) REFERENCES employee_profiles(owner_id, employee_id)
);

CREATE TABLE daily_timesheets (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    employee_id TEXT NOT NULL,
    work_date TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'finalized')),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (owner_id, employee_id, work_date),
    FOREIGN KEY (owner_id, employee_id) REFERENCES employee_profiles(owner_id, employee_id)
);

CREATE TABLE projects (
    owner_id TEXT NOT NULL,
    project_code TEXT NOT NULL,
    project_name TEXT NOT NULL,
    synthetic INTEGER NOT NULL DEFAULT 0 CHECK (synthetic IN (0, 1)),
    PRIMARY KEY (owner_id, project_code)
);

CREATE TABLE activity_tasks (
    owner_id TEXT NOT NULL,
    task_code TEXT NOT NULL,
    task_name TEXT NOT NULL,
    synthetic INTEGER NOT NULL DEFAULT 0 CHECK (synthetic IN (0, 1)),
    PRIMARY KEY (owner_id, task_code)
);

CREATE TABLE client_tasks (
    owner_id TEXT NOT NULL,
    task_code TEXT NOT NULL,
    task_name TEXT NOT NULL,
    synthetic INTEGER NOT NULL DEFAULT 0 CHECK (synthetic IN (0, 1)),
    PRIMARY KEY (owner_id, task_code)
);

CREATE TABLE timesheet_entries (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    timesheet_id TEXT NOT NULL,
    project_code TEXT,
    activity_task_code TEXT,
    client_task_code TEXT,
    task_name TEXT NOT NULL,
    work_description TEXT NOT NULL,
    duration_hundredths INTEGER NOT NULL CHECK (duration_hundredths BETWEEN 1 AND 2400),
    state TEXT NOT NULL DEFAULT 'draft' CHECK (state IN ('draft', 'confirmed', 'voided')),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    confirmation_digest TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (timesheet_id) REFERENCES daily_timesheets(id)
);

CREATE INDEX timesheet_entries_by_owner_day ON timesheet_entries(owner_id, timesheet_id, state);

CREATE TABLE idempotency_records (
    owner_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    request_digest TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (owner_id, idempotency_key)
);

CREATE TABLE audit_events (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    timesheet_id TEXT NOT NULL,
    entry_id TEXT,
    action TEXT NOT NULL,
    prior_version INTEGER,
    new_version INTEGER NOT NULL,
    payload_digest TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (timesheet_id) REFERENCES daily_timesheets(id)
);

CREATE TABLE xlsx_exports (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    timesheet_id TEXT NOT NULL,
    timesheet_version INTEGER NOT NULL,
    payload_digest TEXT NOT NULL,
    output_sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (timesheet_id) REFERENCES daily_timesheets(id)
);

CREATE TABLE timesheet_backups (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    employee_id TEXT NOT NULL,
    work_date TEXT NOT NULL,
    timesheet_version INTEGER NOT NULL,
    payload_digest TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (owner_id, employee_id) REFERENCES employee_profiles(owner_id, employee_id)
);
