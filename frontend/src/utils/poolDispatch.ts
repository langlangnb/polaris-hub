import type { PoolAccountRow, PoolDispatchWeightRecord, PoolRankingRow, PoolSource } from "../api/pool";
import { normalizePoolDispatchWeights } from "../api/pool";

export type PoolDispatchCandidate = Partial<
  Pick<
    PoolAccountRow,
    | "pool_db_source_id"
    | "schedulable"
    | "status"
    | "capacity_status"
    | "is_priority_degraded"
    | "base_priority"
    | "priority_penalty_level"
    | "priority_penalty_value"
    | "priority_recover_at"
    | "rate_multiplier"
    | "priority"
    | "concurrency"
    | "load_factor"
    | "avg_first_token_ms_10"
    | "latest_first_token_ms"
    | "max_first_token_ms_10"
    | "slow_over_20s_count_10"
    | "usage_count_1d"
    | "expires_at"
    | "rate_limit_reset_at"
    | "overload_until"
    | "error_message"
    | "dispatch_score"
    | "dispatch_weight"
    | "is_dispatch_eligible"
    | "dispatch_block_reason"
  >
> &
  Partial<PoolRankingRow>;

export type PoolDispatchDerivedMeta = {
  dispatch_weights: PoolDispatchWeightRecord;
  speed_score: number;
  stability_score: number;
  capacity_score: number;
  cost_score: number;
  priority_score: number;
  maturity_score: number;
  effective_dispatch_score: number;
  effective_dispatch_weight: number;
  effective_dispatch_eligible: boolean;
  effective_dispatch_block_reason: string | null;
  dispatch_score_origin: "backend" | "fallback";
  dispatch_weight_origin: "backend" | "fallback";
};

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));

const toNumber = (value: unknown): number | null => {
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric : null;
};

const toDate = (value: unknown): Date | null => {
  if (!value) {
    return null;
  }
  const date = value instanceof Date ? value : new Date(String(value));
  return Number.isNaN(date.getTime()) ? null : date;
};

const isFuture = (value: unknown) => {
  const date = toDate(value);
  return date ? date.getTime() > Date.now() : false;
};

const isExpired = (value: unknown) => {
  const date = toDate(value);
  return date ? date.getTime() <= Date.now() : false;
};

const scoreFromAverageToken = (avgMs: number | null) => {
  if (avgMs === null) return 62;
  if (avgMs <= 3000) return 100;
  if (avgMs <= 5000) return 90;
  if (avgMs <= 8000) return 75;
  if (avgMs <= 12000) return 55;
  if (avgMs <= 20000) return 30;
  if (avgMs <= 30000) return 12;
  return 5;
};

const scoreFromLatestToken = (latestMs: number | null) => {
  if (latestMs === null) return 65;
  if (latestMs <= 3000) return 100;
  if (latestMs <= 5000) return 88;
  if (latestMs <= 8000) return 72;
  if (latestMs <= 12000) return 52;
  if (latestMs <= 20000) return 28;
  if (latestMs <= 30000) return 12;
  return 3;
};

const scoreFromMaxToken = (maxMs: number | null) => {
  if (maxMs === null) return 68;
  if (maxMs <= 5000) return 96;
  if (maxMs <= 8000) return 82;
  if (maxMs <= 12000) return 62;
  if (maxMs <= 20000) return 36;
  if (maxMs <= 30000) return 18;
  return 4;
};

const statusFactor = (status?: string | null, schedulable = true) => {
  if (!schedulable) return 0;
  if (!status) return 1;

  switch (status) {
    case "healthy":
      return 1;
    case "tight":
      return 0.85;
    case "warning":
      return 0.6;
    case "circuit_open":
      return 0.35;
    case "overloaded":
      return 0.25;
    case "rate_limited":
      return 0.2;
    case "manual_disabled":
    case "expired":
      return 0;
    default:
      return 0.9;
  }
};

const resolveBlockReason = (candidate: PoolDispatchCandidate) => {
  if (candidate.dispatch_block_reason === "priority_degraded") {
    return candidate.priority_recover_at
      ? `自动降权中，预计 ${String(candidate.priority_recover_at)} 回调`
      : "自动降权中，当前已减少分流";
  }
  if (candidate.dispatch_block_reason && String(candidate.dispatch_block_reason).trim()) {
    return String(candidate.dispatch_block_reason).trim();
  }
  if (candidate.schedulable === false) {
    return "调度已被手动关闭";
  }
  if (isExpired(candidate.expires_at)) {
    return "账号已过期";
  }
  if (candidate.is_priority_degraded || candidate.capacity_status === "circuit_open") {
    return candidate.priority_recover_at
      ? `自动降权中，预计 ${String(candidate.priority_recover_at)} 回调`
      : "自动降权中，当前已减少分流";
  }
  if (candidate.capacity_status === "manual_disabled") {
    return "账号当前被手动关闭";
  }
  if (isFuture(candidate.rate_limit_reset_at)) {
    return "账号处于限流中";
  }
  if (isFuture(candidate.overload_until)) {
    return "账号处于过载保护中";
  }

  const status = String(candidate.status || "").toLowerCase();
  if (["error", "invalid", "disabled"].includes(status)) {
    return candidate.error_message ? String(candidate.error_message) : `远端状态异常：${candidate.status}`;
  }

  return null;
};

const resolveSpeedScore = (candidate: PoolDispatchCandidate) => {
  const avgScore = scoreFromAverageToken(toNumber(candidate.avg_first_token_ms_10));
  const latestScore = scoreFromLatestToken(toNumber(candidate.latest_first_token_ms));
  const maxScore = scoreFromMaxToken(toNumber(candidate.max_first_token_ms_10));
  return clamp(avgScore * 0.6 + latestScore * 0.25 + maxScore * 0.15, 0, 100);
};

const resolveStabilityScore = (candidate: PoolDispatchCandidate) => {
  const slowCount = toNumber(candidate.slow_over_20s_count_10) ?? 0;
  let score = 100;
  score -= slowCount * 18;

  const capacityStatus = String(candidate.capacity_status || "");
  if (capacityStatus === "tight") score -= 12;
  if (capacityStatus === "warning") score -= 28;
  if (capacityStatus === "overloaded" || capacityStatus === "rate_limited") score -= 36;

  const remoteStatus = String(candidate.status || "").toLowerCase();
  if (["error", "invalid"].includes(remoteStatus)) score -= 40;
  if (candidate.error_message) score -= 15;

  return clamp(score, 0, 100);
};

const resolveCapacityScore = (candidate: PoolDispatchCandidate) => {
  const concurrency = clamp(toNumber(candidate.concurrency) ?? 0, 0, 20);
  const loadFactor = clamp(toNumber(candidate.load_factor) ?? 50, 0, 100);
  const capacityStatus = String(candidate.capacity_status || "");

  let score = 35 + concurrency * 3.2 + (100 - loadFactor) * 0.25;

  if (capacityStatus === "tight") score -= 12;
  if (capacityStatus === "warning") score -= 28;
  if (capacityStatus === "overloaded") score -= 40;
  if (capacityStatus === "rate_limited") score -= 45;
  if (capacityStatus === "circuit_open") score = Math.min(score, 32);
  if (capacityStatus === "manual_disabled") score = 0;

  return clamp(score, 0, 100);
};

const resolveCostScore = (candidate: PoolDispatchCandidate) => {
  const rate = toNumber(candidate.rate_multiplier) ?? 1;
  if (rate <= 1) return 100;
  if (rate <= 1.2) return 86;
  if (rate <= 1.5) return 68;
  if (rate <= 2) return 42;
  if (rate <= 3) return 18;
  return 5;
};

const resolvePriorityScore = (candidate: PoolDispatchCandidate) => {
  const priority = clamp(toNumber(candidate.priority) ?? 50, 0, 100);
  return clamp(100 - priority, 0, 100);
};

const resolveMaturityScore = (candidate: PoolDispatchCandidate) => {
  const usageCount = toNumber(candidate.usage_count_1d) ?? 0;
  if (usageCount >= 50) return 100;
  if (usageCount >= 20) return 84;
  if (usageCount >= 10) return 68;
  if (usageCount >= 3) return 52;
  if (usageCount >= 1) return 40;
  return 22;
};

const weightedAverage = (scores: Record<string, number>, weights: PoolDispatchWeightRecord) => {
  const totalWeight =
    weights.speed_weight +
    weights.stability_weight +
    weights.capacity_weight +
    weights.cost_weight +
    weights.priority_weight +
    weights.maturity_weight;

  if (totalWeight <= 0) {
    return 0;
  }

  return (
    scores.speed * weights.speed_weight +
    scores.stability * weights.stability_weight +
    scores.capacity * weights.capacity_weight +
    scores.cost * weights.cost_weight +
    scores.priority * weights.priority_weight +
    scores.maturity * weights.maturity_weight
  ) / totalWeight;
};

export const derivePoolDispatchMeta = (
  candidate: PoolDispatchCandidate,
  source?: PoolSource | null,
): PoolDispatchDerivedMeta => {
  const dispatch_weights = normalizePoolDispatchWeights(source || candidate);
  const isPriorityDegraded =
    candidate.is_priority_degraded === true || String(candidate.capacity_status || "") === "circuit_open";
  const speed_score = resolveSpeedScore(candidate);
  const stability_score = resolveStabilityScore(candidate);
  const capacity_score = resolveCapacityScore(candidate);
  const cost_score = resolveCostScore(candidate);
  const priority_score = resolvePriorityScore(candidate);
  const maturity_score = resolveMaturityScore(candidate);

  const fallbackScore = Number(
    weightedAverage(
      {
        speed: speed_score,
        stability: stability_score,
        capacity: capacity_score,
        cost: cost_score,
        priority: priority_score,
        maturity: maturity_score,
      },
      dispatch_weights,
    ).toFixed(1),
  );

  const fallbackBlockReason = resolveBlockReason(candidate);
  const fallbackEligible = isPriorityDegraded ? true : fallbackBlockReason === null;
  const fallbackWeight = Number(
    (
      (fallbackScore / 100) *
      dispatch_weights.manual_weight_bias *
      statusFactor(candidate.capacity_status, candidate.schedulable !== false)
    ).toFixed(3),
  );

  const backendScore = toNumber(candidate.dispatch_score);
  const backendWeight = toNumber(candidate.dispatch_weight);
  const backendEligible = typeof candidate.is_dispatch_eligible === "boolean" ? candidate.is_dispatch_eligible : null;
  const backendBlockReason =
    candidate.dispatch_block_reason && String(candidate.dispatch_block_reason).trim()
      ? String(candidate.dispatch_block_reason).trim()
      : null;

  const effective_dispatch_eligible = backendEligible ?? fallbackEligible;
  const effective_dispatch_block_reason = backendBlockReason ?? fallbackBlockReason;
  const effective_dispatch_score = backendScore ?? fallbackScore;
  const effective_dispatch_weight = effective_dispatch_eligible ? backendWeight ?? fallbackWeight : 0;

  return {
    dispatch_weights,
    speed_score,
    stability_score,
    capacity_score,
    cost_score,
    priority_score,
    maturity_score,
    effective_dispatch_score,
    effective_dispatch_weight,
    effective_dispatch_eligible,
    effective_dispatch_block_reason,
    dispatch_score_origin: backendScore === null ? "fallback" : "backend",
    dispatch_weight_origin: backendWeight === null ? "fallback" : "backend",
  };
};
