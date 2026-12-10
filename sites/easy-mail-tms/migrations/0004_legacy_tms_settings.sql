CREATE TABLE tms_user_settings (
    owner_id TEXT PRIMARY KEY,
    nickname TEXT NOT NULL DEFAULT '',
    theme TEXT NOT NULL DEFAULT 'light' CHECK (theme IN ('light', 'dark')),
    updated_at TEXT NOT NULL
);

CREATE TABLE tms_favorite_projects (
    owner_id TEXT NOT NULL,
    project_code TEXT NOT NULL,
    comment TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (owner_id, project_code)
);

CREATE TABLE tms_favorite_tasks (
    owner_id TEXT NOT NULL,
    task_number TEXT NOT NULL,
    project_code TEXT NOT NULL DEFAULT '',
    comment TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (owner_id, task_number, project_code)
);
