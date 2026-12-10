import { appendMutationGuard, isMutationGuardFailure, TmsError } from "./repository.mjs";

const MAX_PROJECTS = 500;
const MAX_TASKS = 2000;
const MAX_COMMENT = 500;
const MAX_NICKNAME = 120;

function invalid(message) {
  throw new TmsError("settings_import_invalid", message);
}

function text(value, field, max, { empty = true } = {}) {
  if (typeof value !== "string" || value.length > max || (!empty && !value.trim())) invalid(`${field} is invalid`);
  return value.trim();
}

export function parseLegacySettings(value) {
  if (!value || typeof value !== "object" || Array.isArray(value) ||
      value.type !== "TMS_settings_export" || value.version !== 1 ||
      !Array.isArray(value.favorites) || !Array.isArray(value.tasks) ||
      Object.keys(value).sort().join(",") !== "exportedAt,favorites,nickname,tasks,theme,type,version" ||
      value.favorites.length > MAX_PROJECTS || value.tasks.length > MAX_TASKS) {
    invalid("Expected TMS_settings_export v1 with bounded favorites and tasks");
  }
  const exportedAt = text(value.exportedAt, "exportedAt", 40, { empty: false });
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,3})?(Z|[+-]\d{2}:\d{2})$/.test(exportedAt) || Number.isNaN(Date.parse(exportedAt))) invalid("exportedAt must be an ISO date-time");
  const nickname = text(value.nickname ?? "", "nickname", MAX_NICKNAME);
  const theme = value.theme ?? "light";
  if (theme !== "light" && theme !== "dark") invalid("theme must be light or dark");
  const favorites = value.favorites.map((item, index) => {
    if (!item || typeof item !== "object" || Array.isArray(item) || Object.keys(item).sort().join(",") !== "code,comment") invalid(`favorites[${index}] is invalid`);
    return { code: text(item.code ?? "", `favorites[${index}].code`, 100, { empty: false }), comment: text(item.comment ?? "", `favorites[${index}].comment`, MAX_COMMENT) };
  });
  const tasks = value.tasks.map((item, index) => {
    if (!item || typeof item !== "object" || Array.isArray(item) || Object.keys(item).sort().join(",") !== "comment,number,project") invalid(`tasks[${index}] is invalid`);
    return {
      number: text(item.number ?? "", `tasks[${index}].number`, 100, { empty: false }),
      project: text(item.project ?? "", `tasks[${index}].project`, 100),
      comment: text(item.comment ?? "", `tasks[${index}].comment`, MAX_COMMENT),
    };
  });
  if (new Set(favorites.map((item) => item.code)).size !== favorites.length) invalid("favorites contains duplicate project codes");
  if (new Set(tasks.map((item) => `${item.number}\u0000${item.project}`)).size !== tasks.length) invalid("tasks contains duplicate number/project pairs");
  return { exportedAt, nickname, theme, favorites, tasks };
}

export async function previewLegacySettings(db, ownerId, source) {
  const incoming = parseLegacySettings(source);
  const [settingsRow, projects, tasks] = await db.batch([
    db.prepare("SELECT nickname, theme FROM tms_user_settings WHERE owner_id = ?").bind(ownerId),
    db.prepare("SELECT project_code, comment FROM tms_favorite_projects WHERE owner_id = ? ORDER BY project_code").bind(ownerId),
    db.prepare("SELECT task_number, project_code, comment FROM tms_favorite_tasks WHERE owner_id = ? ORDER BY task_number, project_code").bind(ownerId),
  ]);
  const currentSettings = settingsRow.results?.[0] ?? null;
  const currentProjects = new Map((projects.results ?? []).map((item) => [item.project_code, item.comment]));
  const currentTasks = new Map((tasks.results ?? []).map((item) => [`${item.task_number}\u0000${item.project_code}`, item]));
  const conflicts = [];
  if (currentSettings && (currentSettings.nickname !== incoming.nickname || currentSettings.theme !== incoming.theme)) {
    conflicts.push({ kind: "settings", key: "settings", current: currentSettings, incoming: { nickname: incoming.nickname, theme: incoming.theme } });
  }
  const projectItems = incoming.favorites.map((item) => {
    const current = currentProjects.has(item.code) ? currentProjects.get(item.code) : undefined;
    const status = current === undefined ? "new" : current === item.comment ? "same" : "conflict";
    const result = { kind: "favorite_project", key: item.code, status, current: current ?? null, incoming: item };
    if (status === "conflict") conflicts.push(result);
    return result;
  });
  const taskItems = incoming.tasks.map((item) => {
    const key = `${item.number}\u0000${item.project}`;
    const current = currentTasks.get(key);
    const status = !current ? "new" : current.comment === item.comment ? "same" : "conflict";
    const result = { kind: "favorite_task", key: `${item.number}|${item.project}`, status, current: current ?? null, incoming: item };
    if (status === "conflict") conflicts.push(result);
    return result;
  });
  return {
    format: "TMS_settings_export/v1",
    counts: { favorites: incoming.favorites.length, tasks: incoming.tasks.length, conflicts: conflicts.length },
    settings: { current: currentSettings, incoming: { nickname: incoming.nickname, theme: incoming.theme } },
    projects: projectItems,
    tasks: taskItems,
    conflicts,
  };
}

export async function applyLegacySettings(db, ownerId, source, choices) {
  const preview = await previewLegacySettings(db, ownerId, source);
  if (!choices || typeof choices !== "object" || Array.isArray(choices)) invalid("Explicit conflict choices are required");
  const conflictKeys = new Set(preview.conflicts.map((item) => `${item.kind}:${item.key}`));
  const supplied = new Set();
  const choiceFor = (kind, key) => {
    const value = kind === "settings" ? choices.settings : choices[kind]?.[key];
    if (conflictKeys.has(`${kind}:${key}`)) {
      supplied.add(`${kind}:${key}`);
      if (value !== "keep" && value !== "replace") invalid(`Choose keep or replace for ${kind}:${key}`);
    }
    return value;
  };
  // Validate all choices before any write.
  for (const conflict of preview.conflicts) choiceFor(conflict.kind, conflict.key);
  const unresolved = [...conflictKeys].filter((key) => !supplied.has(key));
  if (unresolved.length) invalid("Every conflict must have an explicit keep or replace choice");

  const normalized = parseLegacySettings(source);
  const now = new Date().toISOString();
  const operationId = crypto.randomUUID();
  const statements = [];
  const add = (statement, suffix) => {
    statements.push(statement);
    appendMutationGuard(statements, db, `${operationId}-${suffix}`);
  };
  const settingsChoice = choiceFor("settings", "settings");
  if (!preview.settings.current) {
    add(db.prepare("INSERT INTO tms_user_settings(owner_id, nickname, theme, updated_at) VALUES (?, ?, ?, ?)").bind(ownerId, normalized.nickname, normalized.theme, now), "settings-insert");
  } else if (settingsChoice === "replace") {
    add(db.prepare("UPDATE tms_user_settings SET nickname = ?, theme = ?, updated_at = ? WHERE owner_id = ? AND nickname = ? AND theme = ?")
      .bind(normalized.nickname, normalized.theme, now, ownerId, preview.settings.current.nickname, preview.settings.current.theme), "settings-update");
  }
  for (const item of preview.projects) {
    if (item.status === "new") {
      add(db.prepare("INSERT INTO tms_favorite_projects(owner_id, project_code, comment) VALUES (?, ?, ?)").bind(ownerId, item.incoming.code, item.incoming.comment), `project-${crypto.randomUUID()}`);
    } else if (item.status === "conflict" && choiceFor(item.kind, item.key) === "replace") {
      add(db.prepare("UPDATE tms_favorite_projects SET comment = ? WHERE owner_id = ? AND project_code = ? AND comment = ?")
        .bind(item.incoming.comment, ownerId, item.key, item.current), `project-${crypto.randomUUID()}`);
    }
  }
  for (const item of preview.tasks) {
    const number = item.incoming.number;
    const project = item.incoming.project;
    if (item.status === "new") {
      add(db.prepare("INSERT INTO tms_favorite_tasks(owner_id, task_number, project_code, comment) VALUES (?, ?, ?, ?)")
        .bind(ownerId, item.incoming.number, item.incoming.project, item.incoming.comment), `task-${crypto.randomUUID()}`);
    } else if (item.status === "conflict" && choiceFor(item.kind, item.key) === "replace") {
      add(db.prepare("UPDATE tms_favorite_tasks SET comment = ? WHERE owner_id = ? AND task_number = ? AND project_code = ? AND comment = ?")
        .bind(item.incoming.comment, ownerId, number, project, item.current.comment), `task-${crypto.randomUUID()}`);
    }
  }
  if (statements.length) {
    try {
      await db.batch(statements);
    } catch (error) {
      if (isMutationGuardFailure(error)) throw new TmsError("settings_changed_retry_preview", "Settings changed during import; run the preview again");
      throw error;
    }
  }
  return { added_projects: preview.projects.filter((item) => item.status === "new").length,
    added_tasks: preview.tasks.filter((item) => item.status === "new").length,
    replaced_conflicts: preview.conflicts.filter((item) => choiceFor(item.kind, item.key) === "replace").length,
    kept_conflicts: preview.conflicts.filter((item) => choiceFor(item.kind, item.key) === "keep").length };
}
