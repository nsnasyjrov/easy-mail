CREATE TABLE workspace_challenges (
    nonce_digest TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    timesheet_id TEXT NOT NULL,
    work_date TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('approve_one', 'approve_batch')),
    expected_timesheet_version INTEGER NOT NULL,
    selection_json TEXT NOT NULL,
    selection_digest TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (timesheet_id) REFERENCES daily_timesheets(id)
);

CREATE INDEX workspace_challenges_by_owner ON workspace_challenges(owner_id, expires_at);
