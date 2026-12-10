import { appendMutationGuard, isMutationGuardFailure, sha256, TmsError } from "./repository.mjs";

const BACKUP_SCHEMA = "easy-mail-tms-date-backup/v1";
const MAX_ENTRIES = 200;
const MAX_TEXT = 5000;
const MAX_BACKUP_BYTES = 500_000;

export async function createDateBackup(db, ownerId, employeeId, workDate) {
  const [sheetResult, entryResult] = await db.batch([
    db.prepare("SELECT * FROM daily_timesheets WHERE owner_id = ? AND employee_id = ? AND work_date = ?").bind(ownerId, employeeId, workDate),
    db.prepare(
      `SELECT e.project_code AS projectCode, e.activity_task_code AS activityTaskCode, e.client_task_code AS clientTaskCode,
        e.task_name AS taskName, e.work_description AS workDescription, e.duration_hundredths AS durationHundredths, e.state, e.version
       FROM timesheet_entries e JOIN daily_timesheets s ON s.id = e.timesheet_id
       WHERE e.owner_id = ? AND s.owner_id = ? AND s.employee_id = ? AND s.work_date = ? AND e.state != 'voided'
       ORDER BY e.created_at, e.id LIMIT ?`,
    ).bind(ownerId, ownerId, employeeId, workDate, MAX_ENTRIES + 1),
  ]);
  const sheet = sheetResult.results?.[0] ?? null;
  const entries = sheet ? (entryResult.results ?? []) : [];
  if (entries.length > MAX_ENTRIES) throw new TmsError("backup_too_large", "Date has too many entries for one backup");
  const payload = {
    schema: BACKUP_SCHEMA,
    owner_id: ownerId,
    employee_id: employeeId,
    work_date: workDate,
    timesheet_version: sheet?.version ?? null,
    entries,
  };
  const digest = await sha256(payload);
  const backup = { ...payload, sha256: digest };
  if (new TextEncoder().encode(JSON.stringify(backup)).byteLength > MAX_BACKUP_BYTES) {
    throw new TmsError("backup_too_large", "Date backup exceeds the 500 KB limit");
  }
  if (sheet) {
    await db.prepare(
      "INSERT INTO timesheet_backups(id, owner_id, employee_id, work_date, timesheet_version, payload_digest, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
    ).bind(crypto.randomUUID(), ownerId, employeeId, workDate, sheet.version, digest, new Date().toISOString()).run();
  }
  return backup;
}

export async function restoreDateBackup(db, ownerId, employeeId, backup, workspaceBaseUrl) {
  validateBackup(backup);
  if (backup.owner_id !== ownerId || backup.employee_id !== employeeId) {
    throw new TmsError("backup_scope_mismatch", "Backup belongs to a different owner or employee");
  }
  const { sha256: submittedDigest, ...payload } = backup;
  const digest = await sha256(payload);
  if (digest !== submittedDigest) throw new TmsError("backup_digest_invalid", "Backup integrity check failed");
  if (backup.entries.length === 0) return { restored_count: 0, daily_summary: null };

  const now = new Date().toISOString();
  const sheetId = crypto.randomUUID();
  await db.batch([
    db.prepare("INSERT INTO employee_profiles(owner_id, employee_id, timezone, created_at) VALUES (?, ?, 'Europe/Moscow', ?) ON CONFLICT(owner_id, employee_id) DO NOTHING").bind(ownerId, employeeId, now),
    db.prepare("INSERT INTO daily_timesheets(id, owner_id, employee_id, work_date, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(owner_id, employee_id, work_date) DO NOTHING").bind(sheetId, ownerId, employeeId, backup.work_date, now, now),
  ]);
  const sheet = await db.prepare("SELECT * FROM daily_timesheets WHERE owner_id = ? AND employee_id = ? AND work_date = ?").bind(ownerId, employeeId, backup.work_date).first();
  if (!sheet || sheet.state !== "open") throw new TmsError("timesheet_not_open", "Backup can only be restored to an open date");
  const restoreKey = `restore:${digest}`;
  const prior = await db.prepare(
    `SELECT 1 AS found FROM backup_restore_claims WHERE owner_id = ? AND payload_digest = ?
     UNION ALL SELECT 1 AS found FROM audit_events WHERE owner_id = ? AND idempotency_key = ? LIMIT 1`,
  ).bind(ownerId, digest, ownerId, restoreKey).first();
  if (prior) throw new TmsError("backup_already_restored", "This backup has already been restored");
  const entryCount = backup.entries.length;
  const operationId = crypto.randomUUID();
  const claim = db.prepare(
    "INSERT INTO backup_restore_claims(owner_id, payload_digest, timesheet_id, created_at) VALUES (?, ?, ?, ?) ON CONFLICT(owner_id, payload_digest) DO NOTHING",
  ).bind(ownerId, digest, sheet.id, now);
  const versionUpdate = db.prepare(
    `UPDATE daily_timesheets SET version = version + ?, updated_at = ?
     WHERE id = ? AND owner_id = ? AND version = ? AND state = 'open'`,
  ).bind(entryCount, now, sheet.id, ownerId, sheet.version);
  const entryIds = backup.entries.map(() => crypto.randomUUID());
  const statements = [claim];
  appendMutationGuard(statements, db, `${operationId}-claim`);
  statements.push(versionUpdate);
  appendMutationGuard(statements, db, `${operationId}-sheet`);
  backup.entries.forEach((entry, index) => {
    statements.push(db.prepare(
      `INSERT INTO timesheet_entries(id, owner_id, timesheet_id, project_code, activity_task_code, client_task_code, task_name, work_description, duration_hundredths, state, version, confirmation_digest, created_at, updated_at)
       SELECT ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', 1, NULL, ?, ?
       WHERE changes() = 1 AND EXISTS (SELECT 1 FROM daily_timesheets WHERE id = ? AND owner_id = ? AND version = ? AND state = 'open')`,
    ).bind(entryIds[index], ownerId, sheet.id, entry.projectCode, entry.activityTaskCode, entry.clientTaskCode, entry.taskName, entry.workDescription, entry.durationHundredths, now, now, sheet.id, ownerId, sheet.version + entryCount));
    appendMutationGuard(statements, db, `${operationId}-entry-${index}`);
    statements.push(db.prepare(
      `INSERT INTO audit_events(id, owner_id, timesheet_id, entry_id, action, prior_version, new_version, payload_digest, idempotency_key, created_at)
       SELECT ?, ?, ?, ?, 'entry_restored_as_draft', ?, 1, ?, ?, ?
       WHERE changes() = 1 AND EXISTS (SELECT 1 FROM timesheet_entries WHERE id = ? AND owner_id = ? AND state = 'draft')`,
    ).bind(crypto.randomUUID(), ownerId, sheet.id, entryIds[index], entry.version, digest, restoreKey, now, entryIds[index], ownerId));
    appendMutationGuard(statements, db, `${operationId}-audit-${index}`);
  });
  try {
    await db.batch(statements);
  } catch (error) {
    if (!isMutationGuardFailure(error)) throw error;
    const restored = await db.prepare(
      `SELECT 1 AS found FROM backup_restore_claims WHERE owner_id = ? AND payload_digest = ?
       UNION ALL SELECT 1 AS found FROM audit_events WHERE owner_id = ? AND idempotency_key = ? LIMIT 1`,
    ).bind(ownerId, digest, ownerId, restoreKey).first();
    if (restored) throw new TmsError("backup_already_restored", "This backup has already been restored");
    throw new TmsError("version_conflict", "Timesheet changed during restore; no entries were restored");
  }
  const { buildDailySummary } = await import("./summary.mjs");
  const updatedSheet = await db.prepare("SELECT * FROM daily_timesheets WHERE id = ?").bind(sheet.id).first();
  return { restored_count: entryCount, daily_summary: await buildDailySummary(db, { ...updatedSheet, entries: [] }, workspaceBaseUrl) };
}

function validateBackup(value) {
  if (value && new TextEncoder().encode(JSON.stringify(value)).byteLength > MAX_BACKUP_BYTES) {
    throw new TmsError("backup_too_large", "Date backup exceeds the 500 KB limit");
  }
  if (!value || typeof value !== "object" || Array.isArray(value) || Object.keys(value).sort().join(",") !== "employee_id,entries,owner_id,schema,sha256,timesheet_version,work_date") {
    throw new TmsError("backup_invalid", "Backup structure is invalid");
  }
  if (value.schema !== BACKUP_SCHEMA || typeof value.owner_id !== "string" || typeof value.employee_id !== "string" ||
      value.owner_id.length < 1 || value.owner_id.length > 512 || value.employee_id.length < 1 || value.employee_id.length > 100 ||
      !isIsoDate(value.work_date) || !(value.timesheet_version === null || (Number.isInteger(value.timesheet_version) && value.timesheet_version >= 1)) ||
      !Array.isArray(value.entries) || value.entries.length > MAX_ENTRIES ||
      typeof value.sha256 !== "string" || !/^[a-f0-9]{64}$/.test(value.sha256)) {
    throw new TmsError("backup_invalid", "Backup metadata is invalid");
  }
  for (const entry of value.entries) {
    if (!entry || typeof entry !== "object" || Array.isArray(entry) ||
        Object.keys(entry).sort().join(",") !== "activityTaskCode,clientTaskCode,durationHundredths,projectCode,state,taskName,version,workDescription" ||
        !["draft", "confirmed"].includes(entry.state) || !Number.isInteger(entry.version) || entry.version < 1 ||
        !Number.isInteger(entry.durationHundredths) || entry.durationHundredths < 1 || entry.durationHundredths > 2400 ||
        typeof entry.taskName !== "string" || !entry.taskName.trim() || entry.taskName.length > MAX_TEXT ||
        typeof entry.workDescription !== "string" || !entry.workDescription.trim() || entry.workDescription.length > MAX_TEXT ||
        [entry.projectCode, entry.activityTaskCode, entry.clientTaskCode].some((code) => code != null && (typeof code !== "string" || code.length > 100))) {
      throw new TmsError("backup_invalid", "Backup entry is invalid");
    }
  }
}

function isIsoDate(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00.000Z`);
  return !Number.isNaN(parsed.valueOf()) && parsed.toISOString().slice(0, 10) === value;
}

export { BACKUP_SCHEMA };
