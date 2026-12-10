export async function initializeSyntheticFixtures(db, ownerId, employeeId, workDate) {
  const timestamp = new Date().toISOString();
  const weekday = new Date(`${workDate}T00:00:00.000Z`).getUTCDay();
  await db.batch([
    db.prepare(
      "INSERT INTO employee_profiles(owner_id, employee_id, timezone, created_at) VALUES (?, ?, 'Europe/Moscow', ?) ON CONFLICT(owner_id, employee_id) DO NOTHING",
    ).bind(ownerId, employeeId, timestamp),
    db.prepare(
      "INSERT INTO work_calendars(owner_id, employee_id, weekday, planned_hundredths) VALUES (?, ?, ?, 800) ON CONFLICT(owner_id, employee_id, weekday) DO NOTHING",
    ).bind(ownerId, employeeId, weekday),
    db.prepare("INSERT INTO projects(owner_id, project_code, project_name, synthetic) VALUES (?, 'DEMO-ALPHA', 'Synthetic Alpha Delivery', 1) ON CONFLICT(owner_id, project_code) DO NOTHING").bind(ownerId),
    db.prepare("INSERT INTO projects(owner_id, project_code, project_name, synthetic) VALUES (?, 'DEMO-BETA', 'Synthetic Beta Support', 1) ON CONFLICT(owner_id, project_code) DO NOTHING").bind(ownerId),
    db.prepare("INSERT INTO activity_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'GT-SYN-101', 'Synthetic implementation', 1) ON CONFLICT(owner_id, task_code) DO NOTHING").bind(ownerId),
    db.prepare("INSERT INTO activity_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'GT-SYN-102', 'Synthetic review', 1) ON CONFLICT(owner_id, task_code) DO NOTHING").bind(ownerId),
    db.prepare("INSERT INTO client_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'INC-SYN-901', 'Synthetic incident A', 1) ON CONFLICT(owner_id, task_code) DO NOTHING").bind(ownerId),
    db.prepare("INSERT INTO client_tasks(owner_id, task_code, task_name, synthetic) VALUES (?, 'INC-SYN-902', 'Synthetic incident B', 1) ON CONFLICT(owner_id, task_code) DO NOTHING").bind(ownerId),
    db.prepare("INSERT INTO knowledge_confirmed_mappings(owner_id, project_code, activity_task_code, client_task_code, source, active, created_at, updated_at) VALUES (?, 'DEMO-ALPHA', 'GT-SYN-101', 'INC-SYN-901', 'workspace_correction', 1, ?, ?) ON CONFLICT(owner_id, project_code, activity_task_code, client_task_code) DO NOTHING").bind(ownerId, timestamp, timestamp),
    db.prepare("INSERT INTO knowledge_confirmed_mappings(owner_id, project_code, activity_task_code, client_task_code, source, active, created_at, updated_at) VALUES (?, 'DEMO-BETA', 'GT-SYN-102', 'INC-SYN-902', 'workspace_correction', 1, ?, ?) ON CONFLICT(owner_id, project_code, activity_task_code, client_task_code) DO NOTHING").bind(ownerId, timestamp, timestamp),
  ]);
}
