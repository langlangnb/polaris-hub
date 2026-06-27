import http from "./http";

export type PoolDispatchWeights = {
  speed_weight?: number | null;
  stability_weight?: number | null;
  capacity_weight?: number | null;
  cost_weight?: number | null;
  priority_weight?: number | null;
  maturity_weight?: number | null;
  manual_weight_bias?: number | null;
};

export type PoolDispatchPolicy = PoolDispatchWeights & {
  auto_circuit_enabled?: boolean | null;
  recover_after_minutes?: number | null;
  slow_alert_threshold_ms?: number | null;
  slow_alert_count_threshold?: number | null;
  circuit_threshold_ms?: number | null;
  is_weight_override_enabled?: boolean | null;
};

export type PoolDispatchWeightRecord = Required<{
  [Key in keyof PoolDispatchWeights]: number;
}>;

export type PoolSource = {
  id: number;
  name: string;
  platform: string;
  host: string;
  port: number;
  dbname: string;
  username: string;
  sslmode: string;
  connect_timeout_seconds: number;
  is_enabled: boolean;
  health_status: string;
  last_connected_at?: string | null;
  last_sync_at?: string | null;
  last_error?: string | null;
  default_policy?: PoolDispatchPolicy | null;
  dispatch_policy?: PoolDispatchPolicy | null;
};

export type PoolSourcePayload = {
  name: string;
  platform?: string;
  host: string;
  port: number;
  dbname: string;
  username: string;
  password?: string;
  sslmode: string;
  connect_timeout_seconds: number;
  is_enabled: boolean;
  default_policy?: PoolDispatchPolicy | null;
};

export type PoolSourceTestResult = {
  success: boolean;
  message: string;
  checked_tables: string[];
  checked_columns: Record<string, string[]>;
};

export type PoolDashboardSummary = {
  total_sources: number;
  healthy_sources: number;
  total_accounts: number;
  schedulable_accounts: number;
  warning_accounts: number;
  circuit_open_accounts: number;
  manual_disabled_accounts: number;
};

export type PoolAccountRow = {
  id: number;
  pool_db_source_id: number;
  remote_account_id: number;
  source_name?: string | null;
  name: string;
  platform: string;
  type: string;
  status: string;
  schedulable: boolean;
  rate_multiplier: number;
  priority: number;
  base_priority?: number | null;
  priority_penalty_level?: number | null;
  priority_penalty_value?: number | null;
  priority_recover_at?: string | null;
  is_priority_degraded?: boolean | null;
  concurrency: number;
  load_factor?: number | null;
  group_names_json?: string[] | null;
  last_used_at?: string | null;
  expires_at?: string | null;
  rate_limited_at?: string | null;
  rate_limit_reset_at?: string | null;
  overload_until?: string | null;
  temp_unschedulable_until?: string | null;
  temp_unschedulable_reason?: string | null;
  error_message?: string | null;
  synced_at?: string | null;
  avg_first_token_ms_10?: number | null;
  max_first_token_ms_10?: number | null;
  slow_over_20s_count_10?: number | null;
  latest_first_token_ms?: number | null;
  usage_count_1d?: number | null;
  actual_cost_1d?: number | null;
  actual_cost_7d?: number | null;
  capacity_status?: string | null;
  circuit_status?: string | null;
  speed_score?: number | null;
  stability_score?: number | null;
  capacity_score?: number | null;
  cost_score?: number | null;
  priority_score?: number | null;
  maturity_score?: number | null;
  dispatch_score?: number | null;
  dispatch_weight?: number | null;
  is_dispatch_eligible?: boolean | null;
  dispatch_block_reason?: string | null;
};

export type PoolAccountSummary = {
  total: number;
  schedulable: number;
  warning: number;
  circuit_open: number;
  manual_disabled: number;
  avg_first_token_ms?: number | null;
  slow_accounts: number;
};

export type PoolAccountListResponse = {
  items: PoolAccountRow[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  summary?: PoolAccountSummary;
};

export type PoolRankingRow = {
  account_id: number;
  snapshot_id?: number | null;
  source_name?: string | null;
  account_name: string;
  platform: string;
  priority?: number | null;
  base_priority?: number | null;
  priority_penalty_level?: number | null;
  priority_penalty_value?: number | null;
  priority_recover_at?: string | null;
  is_priority_degraded?: boolean | null;
  groups?: string[];
  avg_first_token_ms_10?: number | null;
  max_first_token_ms_10?: number | null;
  slow_over_20s_count_10?: number | null;
  latest_first_token_ms?: number | null;
  latest_used_at?: string | null;
  actual_cost_1d?: number | null;
  actual_cost_7d?: number | null;
  recent_first_token_values?: number[];
  speed_score?: number | null;
  stability_score?: number | null;
  capacity_score?: number | null;
  cost_score?: number | null;
  priority_score?: number | null;
  maturity_score?: number | null;
  dispatch_score?: number | null;
  dispatch_weight?: number | null;
  is_dispatch_eligible?: boolean | null;
  dispatch_block_reason?: string | null;
};

export type PoolRankingListResponse = {
  items: PoolRankingRow[];
  snapshot_at?: string | null;
  updated_at?: string | null;
};

type PoolRankingApiResponse =
  | PoolRankingRow[]
  | {
      items?: PoolRankingRow[];
      rows?: PoolRankingRow[];
      data?: PoolRankingRow[];
      snapshot_at?: string | null;
      snapshotAt?: string | null;
      updated_at?: string | null;
      updatedAt?: string | null;
      last_updated_at?: string | null;
      lastUpdatedAt?: string | null;
      cache_updated_at?: string | null;
      cacheUpdatedAt?: string | null;
      generated_at?: string | null;
      generatedAt?: string | null;
    };

export type PoolDispatchEvent = {
  id: number;
  pool_db_source_id: number;
  pool_account_snapshot_id?: number | null;
  event_type: string;
  status: string;
  actor?: string | null;
  reason?: string | null;
  before_value_json?: Record<string, unknown> | null;
  after_value_json?: Record<string, unknown> | null;
  payload_json?: Record<string, unknown> | null;
  happened_at: string;
  source_name?: string | null;
  account_name?: string | null;
};

export type PoolRateBinding = {
  id: number;
  upstream_data_source_id: number;
  upstream_source_name?: string | null;
  upstream_group_key: string;
  upstream_group_external_id?: string | null;
  upstream_group_name: string;
  upstream_group_desc?: string | null;
  upstream_platform_name?: string | null;
  pool_db_source_id: number;
  pool_source_name?: string | null;
  pool_account_snapshot_id: number;
  pool_account_name?: string | null;
  multiplier_factor: number;
  is_enabled: boolean;
  current_group_rate?: number | null;
  target_rate?: number | null;
  last_applied_rate?: number | null;
  last_applied_at?: string | null;
  last_error?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
};

export type PoolRateBindingPayload = {
  upstream_data_source_id: number;
  upstream_group_key: string;
  upstream_group_external_id?: string | null;
  upstream_group_name: string;
  upstream_group_desc?: string | null;
  upstream_platform_name?: string | null;
  pool_db_source_id: number;
  pool_account_snapshot_id: number;
  multiplier_factor?: number;
  is_enabled?: boolean;
};

const DISPATCH_WEIGHT_KEYS: Array<keyof PoolDispatchWeights> = [
  "speed_weight",
  "stability_weight",
  "capacity_weight",
  "cost_weight",
  "priority_weight",
  "maturity_weight",
  "manual_weight_bias",
];

const DEFAULT_POOL_DISPATCH_WEIGHTS: PoolDispatchWeightRecord = {
  speed_weight: 30,
  stability_weight: 25,
  capacity_weight: 20,
  cost_weight: 10,
  priority_weight: 10,
  maturity_weight: 5,
  manual_weight_bias: 1,
};

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const readWeightNumber = (value: unknown): number | undefined => {
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric : undefined;
};

const readOptionalString = (...values: unknown[]): string | null => {
  for (const value of values) {
    if (typeof value === "string" && value.trim()) {
      return value;
    }
  }
  return null;
};

const formatCompactNumber = (value: number, digits = 0) => {
  if (Number.isInteger(value)) {
    return String(value);
  }
  return value.toFixed(digits);
};

const extractWeightSources = (value: unknown): Array<Record<string, unknown>> => {
  if (!isRecord(value)) {
    return [];
  }

  const nestedCandidates = [
    value.default_policy,
    value.dispatch_policy,
    value.default_dispatch_policy,
    value.default_weights,
  ].filter(isRecord);

  return [value, ...nestedCandidates];
};

export const createDefaultPoolDispatchWeights = (): PoolDispatchWeightRecord => ({
  ...DEFAULT_POOL_DISPATCH_WEIGHTS,
});

export const normalizePoolDispatchWeights = (value?: unknown): PoolDispatchWeightRecord => {
  const resolved = createDefaultPoolDispatchWeights();

  for (const candidate of extractWeightSources(value)) {
    for (const key of DISPATCH_WEIGHT_KEYS) {
      const numeric = readWeightNumber(candidate[key]);
      if (numeric !== undefined) {
        resolved[key] = numeric;
      }
    }
  }

  return resolved;
};

export const formatPoolDispatchWeightSummary = (value?: unknown) => {
  const weights = normalizePoolDispatchWeights(value);
  return [
    `速${formatCompactNumber(weights.speed_weight)}`,
    `稳${formatCompactNumber(weights.stability_weight)}`,
    `容${formatCompactNumber(weights.capacity_weight)}`,
    `成${formatCompactNumber(weights.cost_weight)}`,
    `优${formatCompactNumber(weights.priority_weight)}`,
    `熟${formatCompactNumber(weights.maturity_weight)}`,
    `偏${formatCompactNumber(weights.manual_weight_bias, 2)}`,
  ].join(" / ");
};

export const listPoolSources = async (): Promise<PoolSource[]> => (await http.get("/pool/sources")).data;

export const createPoolSource = async (payload: PoolSourcePayload): Promise<PoolSource> =>
  (await http.post("/pool/sources", payload)).data;

export const updatePoolSource = async (id: number, payload: Partial<PoolSourcePayload>): Promise<PoolSource> =>
  (await http.put(`/pool/sources/${id}`, payload)).data;

export const testPoolSourceConnection = async (id: number): Promise<PoolSourceTestResult> =>
  (await http.post(`/pool/sources/${id}/test-connection`)).data;

export const syncPoolSourceNow = async (id: number): Promise<Record<string, unknown>> =>
  (await http.post(`/pool/sources/${id}/sync-now`)).data;

export const refreshPoolMetricsNow = async (id: number): Promise<Record<string, unknown>> =>
  (await http.post(`/pool/sources/${id}/refresh-metrics`)).data;

export const runPoolRecoverNow = async (id: number): Promise<Record<string, unknown>> =>
  (await http.post(`/pool/sources/${id}/recover-now`)).data;

export const getPoolDashboardSummary = async (): Promise<PoolDashboardSummary> =>
  (await http.get("/pool/dashboard/summary")).data;

export const listPoolAccounts = async (params: Record<string, unknown>): Promise<PoolAccountListResponse> =>
  (await http.get("/pool/accounts", { params })).data;

export const listPoolRankings = async (params?: Record<string, unknown>): Promise<PoolRankingListResponse> => {
  const payload = (await http.get<PoolRankingApiResponse>("/pool/rankings/first-token", { params })).data;

  if (Array.isArray(payload)) {
    return {
      items: payload,
      snapshot_at: null,
      updated_at: null,
    };
  }

  if (!isRecord(payload)) {
    return {
      items: [],
      snapshot_at: null,
      updated_at: null,
    };
  }

  return {
    items: Array.isArray(payload.items)
      ? payload.items
      : Array.isArray(payload.rows)
        ? payload.rows
        : Array.isArray(payload.data)
          ? payload.data
          : [],
    snapshot_at: readOptionalString(payload.snapshot_at, payload.snapshotAt),
    updated_at: readOptionalString(
      payload.updated_at,
      payload.updatedAt,
      payload.last_updated_at,
      payload.lastUpdatedAt,
      payload.cache_updated_at,
      payload.cacheUpdatedAt,
      payload.generated_at,
      payload.generatedAt,
    ),
  };
};

export const listPoolEvents = async (params?: Record<string, unknown>): Promise<PoolDispatchEvent[]> =>
  (await http.get("/pool/events", { params })).data;

export const togglePoolAccountDispatch = async (
  id: number,
  payload: Record<string, unknown>,
): Promise<PoolAccountRow> => (await http.post(`/pool/accounts/${id}/dispatch`, payload)).data;

export const updatePoolAccountRateMultiplier = async (
  id: number,
  payload: Record<string, unknown>,
): Promise<PoolAccountRow> => (await http.post(`/pool/accounts/${id}/rate-multiplier`, payload)).data;

export const recoverPoolAccount = async (id: number, payload: Record<string, unknown>): Promise<PoolAccountRow> =>
  (await http.post(`/pool/accounts/${id}/recover`, payload)).data;

export const listPoolRateBindings = async (): Promise<PoolRateBinding[]> =>
  (await http.get("/pool/rate-bindings")).data;

export const createPoolRateBinding = async (payload: PoolRateBindingPayload): Promise<PoolRateBinding> =>
  (await http.post("/pool/rate-bindings", payload)).data;

export const updatePoolRateBinding = async (
  id: number,
  payload: Partial<PoolRateBindingPayload>,
): Promise<PoolRateBinding> => (await http.put(`/pool/rate-bindings/${id}`, payload)).data;

export const deletePoolRateBinding = async (id: number): Promise<Record<string, unknown>> =>
  (await http.delete(`/pool/rate-bindings/${id}`)).data;

export const applyPoolRateBinding = async (id: number): Promise<PoolRateBinding> =>
  (await http.post(`/pool/rate-bindings/${id}/apply`)).data;
