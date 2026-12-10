import { appendMutationGuard, canonicalJson, isMutationGuardFailure, sha256, TmsError } from "./repository.mjs";

const CODE_FIELDS = [
  ["project_code", "project", "projects", "project_code"],
  ["activity_task_code", "activity_task", "activity_tasks", "task_code"],
  ["client_task_code", "client_task", "client_tasks", "task_code"],
];

function cleanCode(value, field) {
  if (value == null || value === "") return null;
  if (typeof value !== "string" || value.trim() !== value || value.length > 100) {
    throw new TmsError("invalid_identifier", `${field} must be an exact identifier of at most 100 characters`);
  }
  return value;
}

async function exactIdentifier(db, ownerId, field, value) {
  if (!value) return null;
  const [, type, table, column] = field;
  const canonical = await db.prepare(`SELECT ${column} AS code FROM ${table} WHERE owner_id = ? AND ${column} = ?`)
    .bind(ownerId, value).first();
  if (canonical) return { code: canonical.code, match: "exact" };
  const aliases = await db.prepare(
    `SELECT canonical_code AS code FROM knowledge_code_aliases
     WHERE owner_id = ? AND identifier_type = ? AND upper(alias) = upper(?) AND confirmed = 1
     ORDER BY canonical_code LIMIT 3`,
  ).bind(ownerId, type, value).all();
  const codes = [...new Set((aliases.results ?? []).map((row) => row.code))];
  if (codes.length === 1) return { code: codes[0], match: "confirmed_alias" };
  if (codes.length > 1) return { ambiguous: codes };
  const observationColumn = type === "project" ? "project_code" : type === "activity_task" ? "activity_task_code" : "client_task_code";
  const observed = await db.prepare(
    `SELECT 1 AS found FROM knowledge_observations WHERE owner_id = ? AND active = 1 AND ${observationColumn} = ? LIMIT 1`,
  ).bind(ownerId, value).first();
  if (observed) return { code: value, match: "historical_observation" };
  if (type === "project") {
    const favoriteProject = await db.prepare("SELECT 1 AS found FROM tms_favorite_projects WHERE owner_id = ? AND project_code = ? LIMIT 1").bind(ownerId, value).first();
    if (favoriteProject) return { code: value, match: "legacy_favorite" };
  } else {
    const favoriteTask = await db.prepare("SELECT 1 AS found FROM tms_favorite_tasks WHERE owner_id = ? AND task_number = ? LIMIT 1").bind(ownerId, value).first();
    if (favoriteTask) return { code: value, match: "legacy_favorite" };
  }
  return null;
}

function mappingOutput(row, observationCount = 0) {
  return {
    project_code: row.project_code,
    activity_task_code: row.activity_task_code || null,
    client_task_code: row.client_task_code || null,
    observation_count: observationCount,
  };
}

async function mappingDigest(rows) {
  const stableRows = rows.map((row) => ({
    project_code: row.project_code,
    activity_task_code: row.activity_task_code,
    client_task_code: row.client_task_code,
    updated_at: row.updated_at,
  })).sort((a, b) => canonicalJson(a).localeCompare(canonicalJson(b)));
  return sha256(canonicalJson(stableRows));
}

async function activeIncMappings(db, ownerId, clientTaskCode) {
  const result = await db.prepare(
    `SELECT project_code, activity_task_code, client_task_code, updated_at FROM knowledge_confirmed_mappings
     WHERE owner_id = ? AND active = 1 AND client_task_code = ?
     ORDER BY project_code, activity_task_code LIMIT 51`,
  ).bind(ownerId, clientTaskCode).all();
  return result.results ?? [];
}

async function mappingConflict(db, ownerId, clientTaskCode) {
  const rows = await activeIncMappings(db, ownerId, clientTaskCode);
  return new TmsError("mapping_conflict", "An active mapping changed; review the current mapping before replacing it", {
    mappings: rows.map((row) => mappingOutput(row)),
    mapping_digest: await mappingDigest(rows),
  });
}

export async function resolveCodes(db, ownerId, input) {
  const provided = new Map();
  for (const field of CODE_FIELDS) provided.set(field[0], cleanCode(input[field[0]], field[0]));
  if (![...provided.values()].some(Boolean)) {
    throw new TmsError("identifier_required", "Provide at least one exact project, GT, or INC identifier");
  }

  const resolvedInputs = {};
  const identifierMatches = {};
  const aliasAmbiguities = [];
  const unknownIdentifiers = [];
  for (const field of CODE_FIELDS) {
    const raw = provided.get(field[0]);
    if (!raw) continue;
    const result = await exactIdentifier(db, ownerId, field, raw);
    if (result?.ambiguous) aliasAmbiguities.push({ field: field[0], candidates: result.ambiguous });
    else if (!result && field[0] === "client_task_code" && resolvedInputs.project_code &&
        ["exact", "confirmed_alias"].includes(identifierMatches.project_code)) {
      // An explicitly supplied, new INC is valid input for a project default.
      // Preserve it verbatim; only the GT is proposed from a confirmed default.
      resolvedInputs.client_task_code = raw;
      identifierMatches.client_task_code = "user_supplied";
    } else if (!result) unknownIdentifiers.push({ field: field[0], value: raw });
    else {
      resolvedInputs[field[0]] = result.code;
      identifierMatches[field[0]] = result.match;
    }
  }
  if (aliasAmbiguities.length) {
    return { status: "ambiguous", resolved: null, candidates: [], alias_ambiguities: aliasAmbiguities, unknown_identifiers: unknownIdentifiers };
  }
  if (unknownIdentifiers.length) {
    return { status: "unknown", resolved: null, candidates: [], alias_ambiguities: [], unknown_identifiers: unknownIdentifiers };
  }

  const conditions = ["owner_id = ?", "active = 1"];
  const bind = [ownerId];
  for (const key of ["project_code", "activity_task_code", "client_task_code"]) {
    if (resolvedInputs[key]) {
      conditions.push(`${key} = ?`);
      bind.push(resolvedInputs[key]);
    }
  }
  const mappings = await db.prepare(
    `SELECT DISTINCT project_code, activity_task_code, ${resolvedInputs.client_task_code ? "client_task_code" : "'' AS client_task_code"} FROM knowledge_confirmed_mappings
     WHERE ${conditions.join(" AND ")} ORDER BY project_code, activity_task_code, client_task_code LIMIT 51`,
  ).bind(...bind).all();
  if (mappings.results?.length === 1) {
    const row = mappings.results[0];
    const observation = await db.prepare(
      `SELECT COUNT(*) AS count FROM knowledge_observations WHERE owner_id = ? AND active = 1 AND project_code = ?
       AND COALESCE(activity_task_code, '') = ? AND COALESCE(client_task_code, '') = ?`,
    ).bind(ownerId, row.project_code, row.activity_task_code, row.client_task_code).first();
    return {
      status: "confirmed",
      resolved: mappingOutput(row, observation?.count ?? 0),
      candidates: [],
      evidence: { confirmed_mapping: true, observation_count: observation?.count ?? 0, legacy_favorite_count: await favoriteCount(db, ownerId, resolvedInputs) },
      unknown_identifiers: [],
    };
  }
  if ((mappings.results?.length ?? 0) > 1) {
    const candidates = await withObservationCounts(db, ownerId, mappings.results.slice(0, 50));
    return { status: "ambiguous", resolved: null, candidates, unknown_identifiers: [] };
  }

  if (resolvedInputs.client_task_code && identifierMatches.client_task_code !== "user_supplied") {
    const knownIncMappings = await activeIncMappings(db, ownerId, resolvedInputs.client_task_code);
    if (knownIncMappings.length) {
      return {
        status: "ambiguous",
        resolved: null,
        candidates: await withObservationCounts(db, ownerId, knownIncMappings),
        unknown_identifiers: [],
      };
    }
  }

  if (resolvedInputs.project_code && resolvedInputs.client_task_code && !provided.get("activity_task_code")) {
    const defaults = await db.prepare(
      `SELECT DISTINCT project_code, activity_task_code, '' AS client_task_code FROM knowledge_confirmed_mappings
       WHERE owner_id = ? AND active = 1 AND project_code = ? AND client_task_code = ''
       ORDER BY activity_task_code LIMIT 51`,
    ).bind(ownerId, resolvedInputs.project_code).all();
    if (defaults.results?.length) {
      const candidates = defaults.results.slice(0, 50).map((row) => ({
        ...mappingOutput(row),
        client_task_code: provided.get("client_task_code"),
      }));
      return {
        status: candidates.length > 1 ? "ambiguous" : "suggested",
        resolved: null,
        candidates,
        evidence: { confirmed_mapping: false, project_default_gt: candidates.length === 1, observation_count: 0, legacy_favorite_count: 0 },
        unknown_identifiers: [],
      };
    }
  }

  const observationConditions = ["owner_id = ?"];
  const observationBind = [ownerId];
  for (const key of ["project_code", "activity_task_code", "client_task_code"]) {
    if (resolvedInputs[key]) {
      observationConditions.push(`${key} = ?`);
      observationBind.push(resolvedInputs[key]);
    }
  }
  const observationIncClause = resolvedInputs.client_task_code
    ? "COALESCE(client_task_code, '') AS client_task_code"
    : "'' AS client_task_code";
  const observationGroup = resolvedInputs.client_task_code
    ? "project_code, activity_task_code, client_task_code"
    : "project_code, activity_task_code";
  const observed = await db.prepare(
    `SELECT project_code, COALESCE(activity_task_code, '') AS activity_task_code,
       ${observationIncClause}, COUNT(*) AS observation_count
     FROM knowledge_observations WHERE active = 1 AND ${observationConditions.join(" AND ")}
     GROUP BY ${observationGroup}
     ORDER BY observation_count DESC, project_code, activity_task_code, client_task_code LIMIT 51`,
  ).bind(...observationBind).all();
  const favorites = await favoriteSuggestions(db, ownerId, resolvedInputs);

  // A canonical project is itself a known identifier; relationships are suggestions until confirmed.
  if (resolvedInputs.project_code && !resolvedInputs.activity_task_code && !resolvedInputs.client_task_code &&
      ["exact", "confirmed_alias"].includes(identifierMatches.project_code) && !observed.results?.length) {
    return {
      status: "confirmed",
      resolved: { project_code: resolvedInputs.project_code, activity_task_code: null, client_task_code: null, observation_count: 0 },
      candidates: [],
      evidence: { confirmed_mapping: false, observation_count: 0, legacy_favorite_count: 0 },
      unknown_identifiers: [],
    };
  }

  const candidates = (observed.results ?? []).slice(0, 50).map((row) => mappingOutput(row, row.observation_count));
  return {
    status: candidates.length > 1 ? "ambiguous" : candidates.length === 1 || favorites.length ? "suggested" : "unknown",
    resolved: null,
    candidates,
    evidence: { confirmed_mapping: false, observation_count: candidates.reduce((sum, item) => sum + item.observation_count, 0), legacy_favorite_count: favorites.length },
    legacy_favorite_suggestions: favorites,
    unknown_identifiers: [],
  };
}

async function withObservationCounts(db, ownerId, rows) {
  return Promise.all(rows.map(async (row) => {
    const observation = await db.prepare(
      `SELECT COUNT(*) AS count FROM knowledge_observations WHERE owner_id = ? AND active = 1 AND project_code = ?
       AND COALESCE(activity_task_code, '') = ? AND COALESCE(client_task_code, '') = ?`,
    ).bind(ownerId, row.project_code, row.activity_task_code, row.client_task_code).first();
    return mappingOutput(row, observation?.count ?? 0);
  }));
}

async function favoriteSuggestions(db, ownerId, codes) {
  const suggestions = [];
  if (codes.project_code) {
    const projectRows = await db.prepare(
      "SELECT project_code, comment FROM tms_favorite_projects WHERE owner_id = ? AND project_code = ? LIMIT 20",
    ).bind(ownerId, codes.project_code).all();
    suggestions.push(...(projectRows.results ?? []).map((row) => ({
      source: "legacy_favorite", project_code: row.project_code, task_code: null, comment: row.comment, confirmed: false,
    })));
  }
  const terms = [codes.activity_task_code, codes.client_task_code].filter(Boolean);
  if (terms.length) {
    const placeholders = terms.map(() => "?").join(",");
    const result = await db.prepare(
      `SELECT task_number, project_code, comment FROM tms_favorite_tasks
       WHERE owner_id = ? AND task_number IN (${placeholders}) ORDER BY task_number, project_code LIMIT 50`,
    ).bind(ownerId, ...terms).all();
    suggestions.push(...(result.results ?? []).map((row) => ({
    source: "legacy_favorite",
    project_code: row.project_code || null,
    task_code: row.task_number,
    comment: row.comment,
    confirmed: false,
    })));
  }
  return suggestions;
}

async function favoriteCount(db, ownerId, codes) {
  return (await favoriteSuggestions(db, ownerId, codes)).length;
}

export async function confirmCodeMapping(db, ownerId, input) {
  const projectCode = cleanCode(input.project_code, "project_code");
  const activityTaskCode = cleanCode(input.activity_task_code, "activity_task_code") ?? "";
  const clientTaskCode = cleanCode(input.client_task_code, "client_task_code") ?? "";
  if (!projectCode || (!activityTaskCode && !clientTaskCode)) {
    throw new TmsError("mapping_invalid", "A project and at least one exact GT or INC code are required");
  }
  const checks = [
    ["projects", "project_code", projectCode],
    ...(activityTaskCode ? [["activity_tasks", "task_code", activityTaskCode]] : []),
    ...(clientTaskCode ? [["client_tasks", "task_code", clientTaskCode]] : []),
  ];
  const registryInserts = [];
  for (const [table, column, code] of checks) {
    const exists = await db.prepare(`SELECT 1 AS found FROM ${table} WHERE owner_id = ? AND ${column} = ?`).bind(ownerId, code).first();
    if (exists) continue;
    const observedColumn = column === "project_code" ? "project_code" : column === "task_code" && table === "activity_tasks" ? "activity_task_code" : "client_task_code";
    const observed = await db.prepare(
      `SELECT 1 AS found FROM knowledge_observations WHERE owner_id = ? AND active = 1 AND ${observedColumn} = ? LIMIT 1`,
    ).bind(ownerId, code).first();
    if (!observed) throw new TmsError("mapping_target_unknown", `The exact ${column} does not exist in this owner's knowledge base`);
    const nameColumn = table === "projects" ? "project_name" : "task_name";
    // Historical records prove this exact code existed. The code itself is the
    // neutral label; this action still requires an explicit Workspace confirmation.
    registryInserts.push(db.prepare(`INSERT INTO ${table}(owner_id, ${column}, ${nameColumn}, synthetic) VALUES (?, ?, ?, 0) ON CONFLICT DO NOTHING`)
      .bind(ownerId, code, code));
  }
  const existingRows = clientTaskCode ? await activeIncMappings(db, ownerId, clientTaskCode) : [];
  const conflicting = existingRows.filter((row) =>
    row.project_code !== projectCode || row.activity_task_code !== activityTaskCode || row.client_task_code !== clientTaskCode);
  if (conflicting.length && input.replace_existing !== true) {
    throw new TmsError("mapping_conflict", "An active mapping already exists; explicitly review and replace it", {
      mappings: conflicting.map(mappingOutput), mapping_digest: await mappingDigest(existingRows),
    });
  }
  if (conflicting.length && input.replace_existing === true) {
    const currentDigest = await mappingDigest(existingRows);
    if (input.expected_mapping_digest !== currentDigest) throw await mappingConflict(db, ownerId, clientTaskCode);
  }

  const now = new Date().toISOString();
  const mapping = { project_code: projectCode, activity_task_code: activityTaskCode || null, client_task_code: clientTaskCode || null };
  const digest = await sha256(canonicalJson(mapping));
  const audit = {
    id: crypto.randomUUID(), owner_id: ownerId, action: "mapping_confirmed",
    mapping_json: canonicalJson(mapping), payload_digest: digest, created_at: now,
  };
  const statements = [...registryInserts];
  if (conflicting.length && input.replace_existing === true) {
    const exactRows = conflicting.map(() => "(project_code = ? AND activity_task_code = ?)").join(" OR ");
    const rowValues = conflicting.flatMap((row) => [row.project_code, row.activity_task_code]);
    statements.push(db.prepare(
      `UPDATE knowledge_confirmed_mappings SET active = 0, updated_at = ?
       WHERE owner_id = ? AND client_task_code = ? AND active = 1 AND (${exactRows})`,
    ).bind(now, ownerId, clientTaskCode, ...rowValues));
    appendMutationGuard(statements, db, `mapping-${audit.id}`, conflicting.length);
  }
  statements.push(db.prepare(
    `INSERT INTO knowledge_confirmed_mappings(owner_id, project_code, activity_task_code, client_task_code, source, active, created_at, updated_at)
     VALUES (?, ?, ?, ?, 'workspace_correction', 1, ?, ?)
     ON CONFLICT(owner_id, project_code, activity_task_code, client_task_code) DO UPDATE SET source = 'workspace_correction', active = 1, updated_at = excluded.updated_at`,
  ).bind(ownerId, projectCode, activityTaskCode, clientTaskCode, now, now));
  statements.push(db.prepare(
    "INSERT INTO knowledge_mapping_audit(id, owner_id, action, mapping_json, payload_digest, created_at) VALUES (?, ?, ?, ?, ?, ?)",
  ).bind(audit.id, audit.owner_id, audit.action, audit.mapping_json, audit.payload_digest, audit.created_at));
  try {
    await db.batch(statements);
  } catch (error) {
    const message = error instanceof Error ? error.message : "";
    if (clientTaskCode && (isMutationGuardFailure(error) || message.includes("knowledge_confirmed_mappings.owner_id, knowledge_confirmed_mappings.client_task_code"))) {
      throw await mappingConflict(db, ownerId, clientTaskCode);
    }
    throw error;
  }
  return { ...mapping, replaced_count: conflicting.length };
}

export async function confirmProjectAlias(db, ownerId, input) {
  const alias = cleanCode(input.alias, "alias");
  const projectCode = cleanCode(input.project_code, "project_code");
  if (!alias || !projectCode || alias.toUpperCase() === projectCode.toUpperCase()) {
    throw new TmsError("alias_invalid", "A distinct alias and canonical project code are required");
  }
  const project = await db.prepare("SELECT 1 AS found FROM projects WHERE owner_id = ? AND project_code = ?")
    .bind(ownerId, projectCode).first();
  if (!project) throw new TmsError("mapping_target_unknown", "The exact project code does not exist in this owner's knowledge base");
  const normalizedAlias = alias.toUpperCase();
  const now = new Date().toISOString();
  const mapping = { identifier_type: "project", alias: normalizedAlias, project_code: projectCode };
  const digest = await sha256(canonicalJson(mapping));
  const statements = [
    db.prepare(
      `INSERT INTO knowledge_code_aliases(owner_id, identifier_type, alias, canonical_code, source, confirmed, created_at)
       VALUES (?, 'project', ?, ?, 'workspace_correction', 1, ?)
       ON CONFLICT(owner_id, identifier_type, alias, canonical_code) DO UPDATE SET source = 'workspace_correction', confirmed = 1`,
    ).bind(ownerId, normalizedAlias, projectCode, now),
    db.prepare(
      "INSERT INTO knowledge_mapping_audit(id, owner_id, action, mapping_json, payload_digest, created_at) VALUES (?, ?, 'alias_confirmed', ?, ?, ?)",
    ).bind(crypto.randomUUID(), ownerId, canonicalJson(mapping), digest, now),
  ];
  await db.batch(statements);
  const candidates = await db.prepare(
    `SELECT canonical_code FROM knowledge_code_aliases WHERE owner_id = ? AND identifier_type = 'project'
     AND upper(alias) = ? AND confirmed = 1 ORDER BY canonical_code`,
  ).bind(ownerId, normalizedAlias).all();
  return { alias: normalizedAlias, project_code: projectCode, ambiguous: (candidates.results?.length ?? 0) > 1 };
}
