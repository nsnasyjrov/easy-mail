CREATE TABLE knowledge_code_aliases (
    owner_id TEXT NOT NULL,
    identifier_type TEXT NOT NULL CHECK (identifier_type IN ('project', 'activity_task', 'client_task')),
    alias TEXT NOT NULL,
    canonical_code TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('workspace_correction', 'legacy_favorite')),
    confirmed INTEGER NOT NULL CHECK (confirmed IN (0, 1)),
    created_at TEXT NOT NULL,
    PRIMARY KEY (owner_id, identifier_type, alias, canonical_code)
);

CREATE TABLE knowledge_confirmed_mappings (
    owner_id TEXT NOT NULL,
    project_code TEXT NOT NULL,
    activity_task_code TEXT NOT NULL DEFAULT '',
    client_task_code TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL CHECK (source IN ('workspace_correction', 'legacy_favorite')),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (length(trim(project_code)) > 0),
    CHECK (activity_task_code != '' OR client_task_code != ''),
    PRIMARY KEY (owner_id, project_code, activity_task_code, client_task_code)
);

CREATE UNIQUE INDEX one_active_knowledge_mapping
ON knowledge_confirmed_mappings(owner_id, project_code, activity_task_code, client_task_code)
WHERE active = 1;

CREATE TABLE knowledge_observations (
    owner_id TEXT NOT NULL,
    source_sha256 TEXT NOT NULL CHECK (length(source_sha256) = 64),
    source_row INTEGER NOT NULL CHECK (source_row > 0),
    work_date TEXT NOT NULL,
    project_code TEXT,
    activity_task_code TEXT,
    client_task_code TEXT,
    provenance TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (owner_id, source_sha256, source_row)
);

CREATE TABLE knowledge_mapping_audit (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('mapping_confirmed', 'alias_confirmed')),
    mapping_json TEXT NOT NULL,
    payload_digest TEXT NOT NULL CHECK (length(payload_digest) = 64),
    created_at TEXT NOT NULL
);

CREATE INDEX knowledge_alias_lookup ON knowledge_code_aliases(owner_id, identifier_type, alias);
CREATE INDEX knowledge_observation_codes ON knowledge_observations(owner_id, client_task_code, project_code, activity_task_code);
