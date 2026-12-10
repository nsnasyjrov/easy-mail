function dateWeekday(workDate) {
  return new Date(`${workDate}T00:00:00.000Z`).getUTCDay();
}

export function workspaceUrl(baseUrl, workDate) {
  const url = new URL("/workspace", baseUrl);
  url.searchParams.set("date", workDate);
  return url.toString();
}

export async function buildDailySummary(db, sheet, baseUrl) {
  const totals = await db.prepare(
    `SELECT
       s.work_date,
       s.version,
       COALESCE(SUM(CASE WHEN e.state <> 'voided' THEN e.duration_hundredths ELSE 0 END), 0) AS added,
       COALESCE(SUM(CASE WHEN e.state = 'confirmed' THEN e.duration_hundredths ELSE 0 END), 0) AS confirmed,
       COALESCE(SUM(CASE WHEN e.state = 'draft' THEN e.duration_hundredths ELSE 0 END), 0) AS draft,
       (SELECT c.planned_hundredths FROM calendar_exceptions c
        WHERE c.owner_id = s.owner_id AND c.employee_id = s.employee_id AND c.work_date = s.work_date) AS exception_norm,
       (SELECT c.planned_hundredths FROM work_calendars c
        WHERE c.owner_id = s.owner_id AND c.employee_id = s.employee_id AND c.weekday = ?) AS weekday_norm
     FROM daily_timesheets s
     LEFT JOIN timesheet_entries e ON e.owner_id = s.owner_id AND e.timesheet_id = s.id
     WHERE s.id = ? AND s.owner_id = ?
     GROUP BY s.id`,
  ).bind(dateWeekday(sheet.work_date), sheet.id, sheet.owner_id).first();

  return buildDailySummaryFromTotals(totals, baseUrl);
}

export function buildDailySummaryFromTotals(totals, baseUrl) {
  if (!totals) throw new Error("Timesheet not found while building summary");
  const addedHours = totals.added / 100;
  const normHundredths = totals.exception_norm ?? totals.weekday_norm;
  const dailyNormHours = normHundredths === null ? null : normHundredths / 100;
  return {
    work_date: totals.work_date,
    timesheet_url: workspaceUrl(baseUrl, totals.work_date),
    added_hours: addedHours,
    confirmed_hours: totals.confirmed / 100,
    draft_hours: totals.draft / 100,
    daily_norm_hours: dailyNormHours,
    remaining_to_norm_hours: dailyNormHours === null ? null : dailyNormHours - addedHours,
    norm_status: dailyNormHours === null ? "not_configured" : "configured",
    timesheet_version: totals.version,
  };
}
