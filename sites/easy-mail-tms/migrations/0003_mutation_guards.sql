CREATE TABLE mutation_guards (
    operation_id TEXT PRIMARY KEY,
    success INTEGER NOT NULL CONSTRAINT mutation_guard_success CHECK (success = 1)
);

CREATE TABLE backup_restore_claims (
    owner_id TEXT NOT NULL,
    payload_digest TEXT NOT NULL,
    timesheet_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (owner_id, payload_digest),
    FOREIGN KEY (timesheet_id) REFERENCES daily_timesheets(id)
);
