DELETE FROM audit_events WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM workspace_challenges WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM idempotency_records WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM history_import_previews WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM knowledge_observations WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM historical_imports WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM knowledge_mapping_audit WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM knowledge_confirmed_mappings WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM knowledge_code_aliases WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM xlsx_exports WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM timesheet_backups WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM timesheet_entries WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM daily_timesheets WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM calendar_exceptions WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM work_calendars WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM employee_profiles WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM projects WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM activity_tasks WHERE owner_id = 'lex-synthetic-owner';
DELETE FROM client_tasks WHERE owner_id = 'lex-synthetic-owner';

INSERT INTO employee_profiles(owner_id, employee_id, timezone, created_at)
VALUES ('lex-synthetic-owner', 'SYN-001', 'Europe/Moscow', '2026-12-10T00:00:00.000Z');
INSERT INTO work_calendars(owner_id, employee_id, weekday, planned_hundredths)
VALUES ('lex-synthetic-owner', 'SYN-001', 4, 800);
INSERT INTO projects(owner_id, project_code, project_name, synthetic)
VALUES ('lex-synthetic-owner', 'DEMO-ALPHA', 'Synthetic Alpha Delivery', 1),
       ('lex-synthetic-owner', 'DEMO-BETA', 'Synthetic Beta Support', 1);
INSERT INTO activity_tasks(owner_id, task_code, task_name, synthetic)
VALUES ('lex-synthetic-owner', 'GT-SYN-101', 'Synthetic implementation', 1),
       ('lex-synthetic-owner', 'GT-SYN-102', 'Synthetic review', 1);
INSERT INTO client_tasks(owner_id, task_code, task_name, synthetic)
VALUES ('lex-synthetic-owner', 'INC-SYN-901', 'Synthetic incident A', 1),
       ('lex-synthetic-owner', 'INC-SYN-902', 'Synthetic incident B', 1);
INSERT INTO knowledge_confirmed_mappings(owner_id, project_code, activity_task_code, client_task_code, source, active, created_at, updated_at)
VALUES ('lex-synthetic-owner', 'DEMO-ALPHA', 'GT-SYN-101', 'INC-SYN-901', 'workspace_correction', 1, '2026-12-10T00:00:00.000Z', '2026-12-10T00:00:00.000Z'),
       ('lex-synthetic-owner', 'DEMO-BETA', 'GT-SYN-102', 'INC-SYN-902', 'workspace_correction', 1, '2026-12-10T00:00:00.000Z', '2026-12-10T00:00:00.000Z');
INSERT INTO daily_timesheets(id, owner_id, employee_id, work_date, state, version, created_at, updated_at)
VALUES ('lex-synthetic-timesheet-2026-12-10', 'lex-synthetic-owner', 'SYN-001', '2026-12-10', 'open', 3,
        '2026-12-10T00:00:00.000Z', '2026-12-10T00:00:00.000Z');
INSERT INTO timesheet_entries(id, owner_id, timesheet_id, project_code, activity_task_code, client_task_code, task_name,
                              work_description, duration_hundredths, state, version, confirmation_digest, created_at, updated_at)
VALUES ('lex-synthetic-confirmed-01', 'lex-synthetic-owner', 'lex-synthetic-timesheet-2026-12-10', 'DEMO-ALPHA', 'GT-SYN-101', 'INC-SYN-901',
        'Synthetic API contract review', 'Reviewed only synthetic task fixtures', 150, 'confirmed', 2, 'synthetic-approval-digest-01',
        '2026-12-10T09:00:00.000Z', '2026-12-10T09:00:00.000Z'),
       ('lex-synthetic-draft-01', 'lex-synthetic-owner', 'lex-synthetic-timesheet-2026-12-10', 'DEMO-BETA', 'GT-SYN-102', 'INC-SYN-902',
        'Synthetic test fixture preparation', 'Prepared isolated test fixtures', 50, 'draft', 1, NULL,
        '2026-12-10T10:00:00.000Z', '2026-12-10T10:00:00.000Z');
