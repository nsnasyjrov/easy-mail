ALTER TABLE knowledge_observations ADD COLUMN active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1));

CREATE TABLE historical_imports (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    file_sha256 TEXT NOT NULL CHECK (length(file_sha256) = 64),
    report_date TEXT NOT NULL,
    source_name TEXT NOT NULL,
    row_count INTEGER NOT NULL CHECK (row_count BETWEEN 1 AND 500),
    status TEXT NOT NULL CHECK (status IN ('current', 'superseded')),
    supersedes_import_id TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (owner_id, file_sha256)
);

CREATE INDEX historical_imports_by_report ON historical_imports(owner_id, report_date, status);

CREATE TABLE history_import_previews (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    file_sha256 TEXT NOT NULL CHECK (length(file_sha256) = 64),
    report_date TEXT NOT NULL,
    row_count INTEGER NOT NULL CHECK (row_count BETWEEN 1 AND 500),
    conflict_hashes_json TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX history_import_previews_by_owner ON history_import_previews(owner_id, expires_at);
