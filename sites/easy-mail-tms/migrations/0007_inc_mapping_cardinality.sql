-- An explicit INC may have one active correction at a time. Project-level GT
-- defaults (client_task_code='') remain independently many-to-many.
CREATE UNIQUE INDEX one_active_knowledge_inc_mapping
ON knowledge_confirmed_mappings(owner_id, client_task_code)
WHERE active = 1 AND client_task_code != '';
