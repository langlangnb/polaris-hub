<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { ElMessage } from "element-plus";

import {
  listPoolRankings,
  listPoolSources,
  type PoolRankingListResponse,
  type PoolRankingRow,
  type PoolSource,
} from "../api/pool";
import { formatDateTimeToShanghai } from "../utils/datetime";
import { derivePoolDispatchMeta } from "../utils/poolDispatch";

type SortMode = "speed" | "dispatch_weight" | "dispatch_score";
type RefreshReason = "initial" | "manual" | "filter" | "poll";
type RowActivityType = "metric-improve" | "metric-regress" | "rank-refresh";
type DisplayRankingRow = PoolRankingRow & ReturnType<typeof derivePoolDispatchMeta>;
type MetricFieldKey = "avg" | "latest" | "weight" | "score" | "slow";
type MetricChangeDirection = "up" | "down";
type MetricChange = {
  direction: MetricChangeDirection;
  label: string;
};

const RANKING_POLL_INTERVAL_MS = 1000;
const RANKING_FEEDBACK_RESET_MS = 1800;
const RANKING_STALE_THRESHOLD_SECONDS = 12;

const rows = ref<PoolRankingRow[]>([]);
const sources = ref<PoolSource[]>([]);
const loading = ref(false);
const refreshing = ref(false);
const manualRefreshing = ref(false);
const lastUpdatedAt = ref("");
const rankingSnapshotRaw = ref<string | null>(null);
const rankingUpdatedRaw = ref<string | null>(null);
const snapshotFreshnessSeconds = ref<number | null>(null);
const lastError = ref("");
const refreshTimer = ref<number | null>(null);
const feedbackResetTimer = ref<number | null>(null);
const rankingRequestInFlight = ref(false);
const sourcesRequestInFlight = ref(false);
const rankMovement = ref<Record<number, number>>({});
const rowActivity = ref<Record<number, RowActivityType>>({});
const metricChanges = ref<Record<string, MetricChange>>({});
const refreshPulse = ref(false);
const windowHours = ref(1);
const sortMode = ref<SortMode>("speed");

const windowOptions = [
  { label: "最近 1 小时", value: 1 },
  { label: "最近 3 小时", value: 3 },
  { label: "最近 6 小时", value: 6 },
  { label: "最近 24 小时", value: 24 },
];

const sortModeOptions = [
  { label: "速度排行", value: "speed" as const },
  { label: "综合权重", value: "dispatch_weight" as const },
  { label: "综合评分", value: "dispatch_score" as const },
];

const sourceByName = computed(() => new Map(sources.value.map((source) => [source.name, source])));

const displayRows = computed<DisplayRankingRow[]>(() =>
  rows.value.map((row) => ({
    ...row,
    ...derivePoolDispatchMeta(row, sourceByName.value.get(String(row.source_name || "")) || null),
  })),
);

const sortedRows = computed(() => sortRows(displayRows.value));

const activeRows = computed(() =>
  sortedRows.value.filter((row) => {
    if (sortMode.value === "speed") return hasWindowData(row);
    return row.effective_dispatch_eligible;
  }),
);

const topFastest = computed(() => sortedRows.value.find((row) => hasWindowData(row)));
const topDispatch = computed(() => sortedRows.value.find((row) => row.effective_dispatch_eligible));

const averageMs = computed(() => {
  const values = displayRows.value
    .map((row) => Number(row.avg_first_token_ms_10))
    .filter((value) => Number.isFinite(value));
  if (!values.length) return null;
  return values.reduce((sum, value) => sum + value, 0) / values.length;
});

const averageWeight = computed(() => {
  const values = displayRows.value
    .filter((row) => row.effective_dispatch_eligible)
    .map((row) => Number(row.effective_dispatch_weight))
    .filter((value) => Number.isFinite(value));
  if (!values.length) return null;
  return values.reduce((sum, value) => sum + value, 0) / values.length;
});

const sortModeLabel = computed(
  () => sortModeOptions.find((option) => option.value === sortMode.value)?.label || "速度排行",
);

const rankingSnapshotAt = computed(() =>
  rankingSnapshotRaw.value ? formatTime(rankingSnapshotRaw.value) : "",
);

const rankingUpdatedAt = computed(() =>
  rankingUpdatedRaw.value ? formatTime(rankingUpdatedRaw.value) : "",
);

const isSnapshotStale = computed(
  () =>
    snapshotFreshnessSeconds.value !== null &&
    snapshotFreshnessSeconds.value > RANKING_STALE_THRESHOLD_SECONDS,
);

const snapshotFreshnessText = computed(() => {
  if (snapshotFreshnessSeconds.value === null) return "";
  if (snapshotFreshnessSeconds.value <= 1) return "刚刚更新";
  return `${snapshotFreshnessSeconds.value}s 前`;
});

const refreshStateText = computed(() => {
  if (refreshing.value) return "后台排行刷新中";

  const timeParts = [
    rankingSnapshotAt.value ? `快照 ${rankingSnapshotAt.value}` : "",
    rankingUpdatedAt.value ? `缓存 ${rankingUpdatedAt.value}` : "",
    lastUpdatedAt.value ? `显示 ${lastUpdatedAt.value}` : "",
    snapshotFreshnessText.value ? `实时 ${snapshotFreshnessText.value}` : "",
  ].filter(Boolean);

  if (!timeParts.length) return "等待首次同步";
  return timeParts.join(" · ");
});

const rankingParams = computed(() => ({
  sort_order: "asc",
  sort_mode: sortMode.value === "speed" ? "speed" : "weight",
  window_hours: windowHours.value,
}));

const metricChangeKey = (accountId: number, field: MetricFieldKey) => `${accountId}:${field}`;

const clearFeedbackTimer = () => {
  if (feedbackResetTimer.value !== null) {
    window.clearTimeout(feedbackResetTimer.value);
    feedbackResetTimer.value = null;
  }
};

const scheduleFeedbackReset = () => {
  clearFeedbackTimer();
  feedbackResetTimer.value = window.setTimeout(() => {
    rankMovement.value = {};
    rowActivity.value = {};
    metricChanges.value = {};
    refreshPulse.value = false;
  }, RANKING_FEEDBACK_RESET_MS);
};

const parseApiDate = (value: unknown) => {
  if (!value || typeof value !== "string") return null;
  const normalizedValue = /(?:Z|[+-]\d{2}:\d{2})$/.test(value) ? value : `${value}Z`;
  const date = new Date(normalizedValue);
  return Number.isNaN(date.getTime()) ? null : date;
};

const updateSnapshotFreshness = (value: string | null) => {
  const date = parseApiDate(value);
  if (!date) {
    snapshotFreshnessSeconds.value = null;
    return;
  }
  snapshotFreshnessSeconds.value = Math.max(0, Math.round((Date.now() - date.getTime()) / 1000));
};

const hasWindowData = (row: PoolRankingRow) =>
  row.avg_first_token_ms_10 !== null && row.avg_first_token_ms_10 !== undefined;

const normalizeRankValue = (value: unknown, emptyAsInfinity = true) => {
  const numeric = Number(value);
  if (Number.isFinite(numeric)) return numeric;
  return emptyAsInfinity ? Number.POSITIVE_INFINITY : Number.NEGATIVE_INFINITY;
};

const toNumeric = (value: unknown) => {
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric : null;
};

const formatNumber = (value: unknown, digits = 0) => {
  if (value === null || value === undefined || value === "") return "-";
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "-";
  return numeric.toFixed(digits);
};

const formatTime = (value: unknown) => formatDateTimeToShanghai(value);

const formatDeltaLabel = (diff: number, digits: number, suffix = "") => {
  const absValue = Math.abs(diff);
  const text = digits > 0 ? absValue.toFixed(digits) : Math.round(absValue).toString();
  return `${text}${suffix}`;
};

const compareLowerIsBetter = (
  previousValue: number | null,
  nextValue: number | null,
  digits: number,
  suffix: string,
  betterText: string,
  worseText: string,
): MetricChange | null => {
  if (previousValue === null || nextValue === null || previousValue === nextValue) return null;
  const diff = nextValue - previousValue;
  return diff < 0
    ? { direction: "up", label: `${betterText} ${formatDeltaLabel(diff, digits, suffix)}` }
    : { direction: "down", label: `${worseText} ${formatDeltaLabel(diff, digits, suffix)}` };
};

const compareHigherIsBetter = (
  previousValue: number | null,
  nextValue: number | null,
  digits: number,
  suffix: string,
): MetricChange | null => {
  if (previousValue === null || nextValue === null || previousValue === nextValue) return null;
  const diff = nextValue - previousValue;
  const sign = diff > 0 ? "+" : "-";
  return {
    direction: diff > 0 ? "up" : "down",
    label: `${sign}${formatDeltaLabel(diff, digits, suffix)}`,
  };
};

const compareCounter = (
  previousValue: number | null,
  nextValue: number | null,
  label: string,
): MetricChange | null => {
  if (previousValue === null || nextValue === null || previousValue === nextValue) return null;
  const diff = nextValue - previousValue;
  return {
    direction: diff < 0 ? "up" : "down",
    label: `${label} ${diff > 0 ? "+" : ""}${diff}`,
  };
};

const rowMetricSignature = (row: PoolRankingRow) =>
  [
    row.avg_first_token_ms_10 ?? "",
    row.max_first_token_ms_10 ?? "",
    row.latest_first_token_ms ?? "",
    row.slow_over_20s_count_10 ?? "",
    row.dispatch_weight ?? "",
    row.dispatch_score ?? "",
    (row.recent_first_token_values || []).join(","),
  ].join("|");

const classifyMetricChange = (previous: PoolRankingRow, next: PoolRankingRow): RowActivityType => {
  const previousAvg = toNumeric(previous.avg_first_token_ms_10);
  const nextAvg = toNumeric(next.avg_first_token_ms_10);
  const previousLatest = toNumeric(previous.latest_first_token_ms);
  const nextLatest = toNumeric(next.latest_first_token_ms);
  const previousSlow = toNumeric(previous.slow_over_20s_count_10);
  const nextSlow = toNumeric(next.slow_over_20s_count_10);
  const previousWeight = toNumeric(previous.dispatch_weight);
  const nextWeight = toNumeric(next.dispatch_weight);

  if (
    (previousAvg !== null && nextAvg !== null && nextAvg < previousAvg) ||
    (previousLatest !== null && nextLatest !== null && nextLatest < previousLatest) ||
    (previousSlow !== null && nextSlow !== null && nextSlow < previousSlow) ||
    (previousWeight !== null && nextWeight !== null && nextWeight > previousWeight)
  ) {
    return "metric-improve";
  }

  if (
    (previousAvg !== null && nextAvg !== null && nextAvg > previousAvg) ||
    (previousLatest !== null && nextLatest !== null && nextLatest > previousLatest) ||
    (previousSlow !== null && nextSlow !== null && nextSlow > previousSlow) ||
    (previousWeight !== null && nextWeight !== null && nextWeight < previousWeight)
  ) {
    return "metric-regress";
  }

  return "rank-refresh";
};

const sortRows = (items: DisplayRankingRow[]) => {
  const nextRows = [...items];

  if (sortMode.value === "dispatch_weight") {
    return nextRows.sort((left, right) => {
      if (left.effective_dispatch_eligible !== right.effective_dispatch_eligible) {
        return left.effective_dispatch_eligible ? -1 : 1;
      }

      const leftWeight = normalizeRankValue(left.effective_dispatch_weight, false);
      const rightWeight = normalizeRankValue(right.effective_dispatch_weight, false);
      if (leftWeight !== rightWeight) return rightWeight - leftWeight;

      const leftScore = normalizeRankValue(left.effective_dispatch_score, false);
      const rightScore = normalizeRankValue(right.effective_dispatch_score, false);
      if (leftScore !== rightScore) return rightScore - leftScore;

      return left.account_id - right.account_id;
    });
  }

  if (sortMode.value === "dispatch_score") {
    return nextRows.sort((left, right) => {
      if (left.effective_dispatch_eligible !== right.effective_dispatch_eligible) {
        return left.effective_dispatch_eligible ? -1 : 1;
      }

      const leftScore = normalizeRankValue(left.effective_dispatch_score, false);
      const rightScore = normalizeRankValue(right.effective_dispatch_score, false);
      if (leftScore !== rightScore) return rightScore - leftScore;

      const leftWeight = normalizeRankValue(left.effective_dispatch_weight, false);
      const rightWeight = normalizeRankValue(right.effective_dispatch_weight, false);
      if (leftWeight !== rightWeight) return rightWeight - leftWeight;

      return left.account_id - right.account_id;
    });
  }

  return nextRows.sort((left, right) => {
    const leftHasData = hasWindowData(left);
    const rightHasData = hasWindowData(right);
    if (leftHasData !== rightHasData) return leftHasData ? -1 : 1;

    const leftAvg = normalizeRankValue(left.avg_first_token_ms_10);
    const rightAvg = normalizeRankValue(right.avg_first_token_ms_10);
    if (leftAvg !== rightAvg) return leftAvg - rightAvg;

    const leftMax = normalizeRankValue(left.max_first_token_ms_10);
    const rightMax = normalizeRankValue(right.max_first_token_ms_10);
    if (leftMax !== rightMax) return leftMax - rightMax;

    return left.account_id - right.account_id;
  });
};

const updateMetricChanges = (
  previousRows: Map<number, PoolRankingRow>,
  nextRows: PoolRankingRow[],
) => {
  const nextMetricChanges: Record<string, MetricChange> = {};

  nextRows.forEach((row) => {
    const previousRow = previousRows.get(row.account_id);
    if (!previousRow) return;

    const avgChange = compareLowerIsBetter(
      toNumeric(previousRow.avg_first_token_ms_10),
      toNumeric(row.avg_first_token_ms_10),
      0,
      "ms",
      "快",
      "慢",
    );
    if (avgChange) {
      nextMetricChanges[metricChangeKey(row.account_id, "avg")] = avgChange;
    }

    const latestChange = compareLowerIsBetter(
      toNumeric(previousRow.latest_first_token_ms),
      toNumeric(row.latest_first_token_ms),
      0,
      "ms",
      "快",
      "慢",
    );
    if (latestChange) {
      nextMetricChanges[metricChangeKey(row.account_id, "latest")] = latestChange;
    }

    const weightChange = compareHigherIsBetter(
      toNumeric(previousRow.dispatch_weight),
      toNumeric(row.dispatch_weight),
      3,
      "",
    );
    if (weightChange) {
      nextMetricChanges[metricChangeKey(row.account_id, "weight")] = weightChange;
    }

    const scoreChange = compareHigherIsBetter(
      toNumeric(previousRow.dispatch_score),
      toNumeric(row.dispatch_score),
      1,
      "",
    );
    if (scoreChange) {
      nextMetricChanges[metricChangeKey(row.account_id, "score")] = scoreChange;
    }

    const slowChange = compareCounter(
      toNumeric(previousRow.slow_over_20s_count_10),
      toNumeric(row.slow_over_20s_count_10),
      "慢请求",
    );
    if (slowChange) {
      nextMetricChanges[metricChangeKey(row.account_id, "slow")] = slowChange;
    }
  });

  metricChanges.value = nextMetricChanges;
};

const updateRowVisualFeedback = (
  previousRanks: Map<number, number>,
  previousRows: Map<number, PoolRankingRow>,
  nextRows: PoolRankingRow[],
  nextSources: PoolSource[],
) => {
  const sourceMap = new Map(nextSources.map((source) => [source.name, source]));
  const nextRanks = new Map(
    sortRows(
      nextRows.map((row) => ({
        ...row,
        ...derivePoolDispatchMeta(row, sourceMap.get(String(row.source_name || "")) || null),
      })),
    ).map((row, index) => [row.account_id, index]),
  );

  const nextMovement: Record<number, number> = {};
  const nextActivity: Record<number, RowActivityType> = {};

  nextRows.forEach((row) => {
    const previousRank = previousRanks.get(row.account_id);
    const nextRank = nextRanks.get(row.account_id);
    if (previousRank !== undefined && nextRank !== undefined && previousRank !== nextRank) {
      nextMovement[row.account_id] = previousRank - nextRank;
      return;
    }

    const previousRow = previousRows.get(row.account_id);
    if (!previousRow) return;
    if (rowMetricSignature(previousRow) === rowMetricSignature(row)) return;
    nextActivity[row.account_id] = classifyMetricChange(previousRow, row);
  });

  updateMetricChanges(previousRows, nextRows);
  rankMovement.value = nextMovement;
  rowActivity.value = nextActivity;
  refreshPulse.value = true;
  scheduleFeedbackReset();
};

const applyRankingResponse = (
  response: PoolRankingListResponse,
  previousRanks: Map<number, number>,
  previousRows: Map<number, PoolRankingRow>,
) => {
  rows.value = response.items;
  lastUpdatedAt.value = new Date().toLocaleTimeString("zh-CN", { hour12: false });
  rankingSnapshotRaw.value = response.snapshot_at || null;
  rankingUpdatedRaw.value = response.updated_at || response.snapshot_at || null;
  updateSnapshotFreshness(response.snapshot_at || response.updated_at || null);
  lastError.value = "";
  updateRowVisualFeedback(previousRanks, previousRows, response.items, sources.value);
};

const loadSources = async (silent = false) => {
  if (sourcesRequestInFlight.value) return;
  sourcesRequestInFlight.value = true;

  try {
    sources.value = await listPoolSources();
  } catch (error: any) {
    lastError.value = error?.response?.data?.detail || "号池数据源列表加载失败";
    if (!silent) {
      ElMessage.error(lastError.value);
    }
  } finally {
    sourcesRequestInFlight.value = false;
  }
};

const loadRankings = async (reason: RefreshReason) => {
  if (rankingRequestInFlight.value) return;
  rankingRequestInFlight.value = true;

  const silent = reason === "poll";
  loading.value = reason !== "poll" && rows.value.length === 0;
  refreshing.value = reason === "poll" || reason === "manual";
  manualRefreshing.value = reason === "manual";

  const previousRanks = new Map(sortedRows.value.map((row, index) => [row.account_id, index]));
  const previousRows = new Map(rows.value.map((row) => [row.account_id, row]));

  try {
    const response = await listPoolRankings(rankingParams.value);
    applyRankingResponse(response, previousRanks, previousRows);
  } catch (error: any) {
    lastError.value = error?.response?.data?.detail || "号池排行刷新失败";
    if (!silent) {
      ElMessage.error(lastError.value);
    }
  } finally {
    loading.value = false;
    refreshing.value = false;
    manualRefreshing.value = false;
    rankingRequestInFlight.value = false;
  }
};

const load = async (reason: RefreshReason = "manual") => {
  const shouldRefreshSources = reason === "initial" || reason === "manual";
  if (shouldRefreshSources) {
    await loadSources(reason === "poll");
  }
  await loadRankings(reason);
};

const movementText = (accountId: number) => {
  const movement = rankMovement.value[accountId] || 0;
  if (movement > 0) return `上升 ${movement}`;
  if (movement < 0) return `下降 ${Math.abs(movement)}`;
  return "";
};

const movementClass = (accountId: number) => {
  const movement = rankMovement.value[accountId] || 0;
  if (movement > 0) return "rank-up";
  if (movement < 0) return "rank-down";
  return "";
};

const activityClass = (accountId: number) => rowActivity.value[accountId] || "";

const metricChange = (accountId: number, field: MetricFieldKey) =>
  metricChanges.value[metricChangeKey(accountId, field)] || null;

const metricValueClass = (accountId: number, field: MetricFieldKey) => {
  const change = metricChange(accountId, field);
  if (!change) return "";
  return change.direction === "up" ? "value-up" : "value-down";
};

const metricDeltaClass = (accountId: number, field: MetricFieldKey) => {
  const change = metricChange(accountId, field);
  if (!change) return "";
  return change.direction === "up" ? "delta-up" : "delta-down";
};

const metricDeltaText = (accountId: number, field: MetricFieldKey) =>
  metricChange(accountId, field)?.label || "";

const rowDataClass = (row: DisplayRankingRow) => {
  if (sortMode.value === "speed") return hasWindowData(row) ? "" : "no-window-data";
  return row.effective_dispatch_eligible || row.is_priority_degraded ? "" : "no-window-data";
};

const rankingTagType = (row: DisplayRankingRow): "success" | "warning" | "danger" | "info" => {
  if (row.is_priority_degraded) return "warning";
  if (!row.effective_dispatch_eligible) return "danger";
  if (row.effective_dispatch_weight >= 0.8) return "success";
  if (row.effective_dispatch_weight >= 0.45) return "warning";
  return "info";
};

const rankingTagLabel = (row: DisplayRankingRow) => {
  if (row.is_priority_degraded) return "降权中";
  if (!row.effective_dispatch_eligible) return "暂不可入池";
  if (row.effective_dispatch_weight >= 0.8) return "高优";
  if (row.effective_dispatch_weight >= 0.45) return "平衡";
  return "观察";
};

const handleWindowChange = () => {
  rankMovement.value = {};
  rowActivity.value = {};
  metricChanges.value = {};
  rows.value = [];
  void load("filter");
};

const handleSortModeChange = () => {
  rankMovement.value = {};
  rowActivity.value = {};
  metricChanges.value = {};
  rows.value = [];
  void load("filter");
};

const handleManualRefresh = () => {
  void load("manual");
};

onMounted(() => {
  void load("initial");
  refreshTimer.value = window.setInterval(() => {
    void loadRankings("poll");
  }, RANKING_POLL_INTERVAL_MS);
});

onBeforeUnmount(() => {
  if (refreshTimer.value !== null) {
    window.clearInterval(refreshTimer.value);
  }
  clearFeedbackTimer();
});
</script>

<template>
  <div class="pool-rankings-page">
    <section class="rank-hero">
      <div>
        <p class="eyebrow">LIVE POOL RANKINGS</p>
        <h2>首 Token 实时排行</h2>
        <p class="hero-copy">
          后端持续同步号池缓存，页面每秒静默轮询最新排行。现在不仅名次变化会动画，速度、权重、慢请求这些关键指标变化也会即时给出反馈。
        </p>
      </div>
      <div class="rank-actions">
        <el-select v-model="sortMode" class="mode-select" @change="handleSortModeChange">
          <el-option
            v-for="option in sortModeOptions"
            :key="option.value"
            :label="option.label"
            :value="option.value"
          />
        </el-select>
        <el-select v-model="windowHours" class="window-select" @change="handleWindowChange">
          <el-option
            v-for="option in windowOptions"
            :key="option.value"
            :label="option.label"
            :value="option.value"
          />
        </el-select>
        <span class="refresh-state" :class="{ active: refreshing, stale: isSnapshotStale, pulse: refreshPulse }">
          {{ refreshStateText }}
        </span>
        <span class="refresh-hint">1s 自动轮询</span>
        <el-button :loading="loading || manualRefreshing" @click="handleManualRefresh">立即刷新</el-button>
      </div>
    </section>

    <section class="rank-summary">
      <article class="summary-item">
        <span>总账号</span>
        <strong>{{ rows.length }}</strong>
      </article>
      <article class="summary-item">
        <span>{{ sortMode === "speed" ? "窗口活跃" : "可入池账号" }}</span>
        <strong>{{ activeRows.length }}</strong>
      </article>
      <article class="summary-item">
        <span>{{ sortMode === "speed" ? "当前最快账号" : "当前最优账号" }}</span>
        <strong>{{ sortMode === "speed" ? topFastest?.account_name || "-" : topDispatch?.account_name || "-" }}</strong>
      </article>
      <article class="summary-item warning">
        <span>{{ sortMode === "speed" ? "平均首 Token" : "平均综合权重" }}</span>
        <strong>
          {{
            sortMode === "speed"
              ? averageMs === null
                ? "-"
                : `${formatNumber(averageMs, 0)}ms`
              : averageWeight === null
                ? "-"
                : formatNumber(averageWeight, 3)
          }}
        </strong>
      </article>
    </section>

    <el-alert
      type="info"
      class="rank-note"
      show-icon
      :closable="false"
      :title="
        sortMode === 'speed'
          ? '当前按速度排行，首 Token 越快越靠前。'
          : `当前按${sortModeLabel}排行，更适合观察谁更值得优先进入调度池。`
      "
    />

    <el-alert
      v-if="isSnapshotStale"
      class="rank-alert stale-alert"
      title="当前显示的是旧排行快照，后端同步可能暂时落后。"
      type="warning"
      show-icon
      :closable="false"
    />

    <el-alert
      v-if="lastError"
      class="rank-alert"
      :title="lastError"
      type="warning"
      show-icon
      :closable="false"
    />

    <section v-loading="loading" class="ranking-board" :class="{ refreshing }">
      <div class="ranking-head">
        <span>#</span>
        <span>账号</span>
        <span>平台 / 分组</span>
        <span>综合权重</span>
        <span>平均首 Token</span>
        <span>最近一次</span>
        <span>调度状态</span>
        <span>最近使用</span>
      </div>

      <TransitionGroup name="rank-row" tag="div" class="ranking-list">
        <article
          v-for="(row, index) in sortedRows"
          :key="row.account_id"
          class="ranking-row"
          :class="[movementClass(row.account_id), activityClass(row.account_id), rowDataClass(row), { podium: index < 3 }]"
        >
          <div class="rank-index">
            <strong>{{ index + 1 }}</strong>
            <span v-if="movementText(row.account_id)" class="rank-movement">{{ movementText(row.account_id) }}</span>
          </div>

          <div class="account-cell">
            <strong>{{ row.account_name }}</strong>
            <span>{{ row.source_name || "-" }}</span>
          </div>

          <div class="muted-cell">
            <strong>{{ row.platform || "-" }}</strong>
            <span>{{ (row.groups || []).join(", ") || "-" }}</span>
          </div>

          <div class="dispatch-cell">
            <div class="dispatch-topline">
              <el-tag :type="rankingTagType(row)">{{ rankingTagLabel(row) }}</el-tag>
              <span
                class="dispatch-origin"
                :class="{ backend: row.dispatch_weight_origin === 'backend' && row.dispatch_score_origin === 'backend' }"
              >
                {{ row.dispatch_weight_origin === "backend" && row.dispatch_score_origin === "backend" ? "后端" : "估算" }}
              </span>
            </div>
            <div class="value-shell">
              <strong class="metric-main" :class="metricValueClass(row.account_id, 'weight')">
                {{ formatNumber(row.effective_dispatch_weight, 3) }}
              </strong>
              <span v-if="metricDeltaText(row.account_id, 'weight')" class="value-delta" :class="metricDeltaClass(row.account_id, 'weight')">
                {{ metricDeltaText(row.account_id, 'weight') }}
              </span>
            </div>
            <span class="metric-subline" :class="metricValueClass(row.account_id, 'score')">
              综合评分 {{ formatNumber(row.effective_dispatch_score, 1) }}
            </span>
            <small v-if="row.priority !== null && row.priority !== undefined">
              优先级 {{ row.priority ?? "-" }} / 基准 {{ row.base_priority ?? row.priority ?? "-" }}
              <template v-if="row.is_priority_degraded">
                / 降权 +{{ row.priority_penalty_value ?? 0 }}
              </template>
            </small>
            <small v-if="metricDeltaText(row.account_id, 'score')" class="inline-delta" :class="metricDeltaClass(row.account_id, 'score')">
              {{ metricDeltaText(row.account_id, 'score') }}
            </small>
            <small v-if="row.effective_dispatch_block_reason" class="danger-text">{{ row.effective_dispatch_block_reason }}</small>
          </div>

          <div class="metric-cell fast">
            <div class="value-shell">
              <strong class="metric-main" :class="metricValueClass(row.account_id, 'avg')">
                {{ hasWindowData(row) ? `${formatNumber(row.avg_first_token_ms_10, 0)}ms` : "-" }}
              </strong>
              <span v-if="metricDeltaText(row.account_id, 'avg')" class="value-delta" :class="metricDeltaClass(row.account_id, 'avg')">
                {{ metricDeltaText(row.account_id, 'avg') }}
              </span>
            </div>
            <span>{{ hasWindowData(row) ? "窗口平均" : "当前窗口无记录" }}</span>
          </div>

          <div class="metric-cell">
            <div class="value-shell">
              <strong class="metric-main" :class="metricValueClass(row.account_id, 'latest')">
                {{
                  row.latest_first_token_ms !== null && row.latest_first_token_ms !== undefined
                    ? `${formatNumber(row.latest_first_token_ms, 0)}ms`
                    : "-"
                }}
              </strong>
              <span v-if="metricDeltaText(row.account_id, 'latest')" class="value-delta" :class="metricDeltaClass(row.account_id, 'latest')">
                {{ metricDeltaText(row.account_id, 'latest') }}
              </span>
            </div>
            <span>{{ hasWindowData(row) ? "最近一次" : "当前窗口无记录" }}</span>
          </div>

          <div class="metric-cell" :class="{ danger: Number(row.slow_over_20s_count_10 || 0) >= 4 }">
            <strong>{{ row.is_priority_degraded ? "自动降权中" : row.effective_dispatch_eligible ? "可入池" : "暂不可入池" }}</strong>
            <span>慢请求 {{ row.slow_over_20s_count_10 ?? 0 }} 次</span>
            <small v-if="metricDeltaText(row.account_id, 'slow')" class="inline-delta" :class="metricDeltaClass(row.account_id, 'slow')">
              {{ metricDeltaText(row.account_id, 'slow') }}
            </small>
            <small>1d {{ formatNumber(row.actual_cost_1d, 3) }} / 7d {{ formatNumber(row.actual_cost_7d, 3) }}</small>
            <small v-if="row.priority_recover_at">回调 {{ formatTime(row.priority_recover_at) }}</small>
          </div>

          <div class="muted-cell">
            <strong>{{ formatTime(row.latest_used_at) }}</strong>
            <span>{{ (row.recent_first_token_values || []).join(", ") || "当前窗口无记录" }}</span>
          </div>
        </article>
      </TransitionGroup>

      <el-empty v-if="!loading && sortedRows.length === 0" description="暂无号池排行数据" />
    </section>
  </div>
</template>

<style scoped>
.pool-rankings-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.rank-hero {
  display: flex;
  justify-content: space-between;
  gap: 22px;
  padding: 26px;
  border: 1px solid rgba(8, 145, 178, 0.18);
  border-radius: 26px;
  background:
    radial-gradient(circle at 0% 0%, rgba(34, 211, 238, 0.16), transparent 30%),
    radial-gradient(circle at 100% 0%, rgba(20, 184, 166, 0.18), transparent 32%),
    linear-gradient(135deg, #f8fcff 0%, #ecfeff 48%, #f0fdfa 100%);
  box-shadow: 0 22px 56px rgba(15, 76, 92, 0.09);
}

.eyebrow {
  margin: 0 0 8px;
  color: var(--accent-cyan);
  font-size: 12px;
  font-weight: 900;
  letter-spacing: 0.18em;
}

.rank-hero h2 {
  margin: 0;
  color: var(--text-primary);
  font-size: 34px;
  letter-spacing: -0.04em;
}

.hero-copy {
  max-width: 760px;
  margin: 10px 0 0;
  color: var(--pool-text-body);
  line-height: 1.7;
}

.rank-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.mode-select,
.window-select {
  width: 148px;
}

.refresh-state {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--pool-text-body);
  font-size: 13px;
}

.refresh-state::before {
  content: "";
  width: 8px;
  height: 8px;
  border-radius: 999px;
  background: #94a3b8;
  box-shadow: 0 0 0 0 rgba(20, 184, 166, 0);
}

.refresh-state.active {
  color: var(--accent-cyan);
}

.refresh-state.active::before,
.refresh-state.pulse::before {
  background: #14b8a6;
  animation: refresh-ping 0.95s ease;
}

.refresh-state.stale {
  color: var(--pool-text-warning);
}

.refresh-state.stale::before {
  background: #f59e0b;
}

.refresh-hint {
  color: var(--pool-text-body);
  font-size: 12px;
  white-space: nowrap;
}

.rank-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

.summary-item {
  padding: 16px 18px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  border-radius: 16px;
  background: linear-gradient(180deg, rgba(10, 18, 33, 0.96), rgba(8, 15, 28, 0.94));
  box-shadow: 0 8px 24px rgba(2, 8, 23, 0.22);
}

.summary-item span {
  display: block;
  color: var(--pool-text-body);
  font-size: 13px;
}

.summary-item strong {
  display: block;
  margin-top: 8px;
  color: var(--pool-text-hero);
  font-size: 22px;
  line-height: 1.15;
}

.summary-item.warning strong {
  color: var(--accent-cyan);
}

.rank-note,
.rank-alert {
  margin-bottom: 0;
}

.stale-alert :deep(.el-alert__title) {
  color: var(--accent-amber);
}

.ranking-board {
  position: relative;
  overflow: hidden;
  border: 1px solid rgba(148, 163, 184, 0.16);
  border-radius: 20px;
  background: linear-gradient(180deg, rgba(10, 18, 33, 0.96), rgba(8, 15, 28, 0.94));
  box-shadow: 0 14px 38px rgba(2, 8, 23, 0.24);
}

.ranking-board.refreshing::before {
  content: "";
  position: absolute;
  inset: 0;
  background: linear-gradient(110deg, transparent 0%, rgba(20, 184, 166, 0.08) 45%, transparent 90%);
  animation: board-scan 0.8s ease;
  pointer-events: none;
  z-index: 0;
}

.ranking-head,
.ranking-row {
  display: grid;
  grid-template-columns:
    74px
    minmax(170px, 1.25fr)
    minmax(150px, 1fr)
    minmax(220px, 1.15fr)
    130px
    130px
    140px
    minmax(200px, 1fr);
  gap: 14px;
  align-items: center;
}

.ranking-head {
  position: relative;
  z-index: 1;
  padding: 14px 18px;
  color: var(--text-muted);
  font-size: 12px;
  background: rgba(236, 244, 252, 0.88);
}

.ranking-list {
  position: relative;
  z-index: 1;
  padding: 2px 0;
}

.ranking-row {
  margin: 10px;
  padding: 16px 14px;
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 16px;
  color: var(--pool-text-title);
  background: rgba(8, 15, 28, 0.92);
  box-shadow: 0 6px 18px rgba(2, 8, 23, 0.16);
  transition:
    transform 0.45s ease,
    border-color 0.45s ease,
    background 0.45s ease,
    box-shadow 0.45s ease,
    opacity 0.45s ease;
}

.ranking-row.podium {
  border-color: rgba(34, 211, 238, 0.2);
  background: linear-gradient(135deg, rgba(10, 18, 33, 0.98), rgba(8, 15, 28, 0.94));
}

.ranking-row.no-window-data {
  opacity: 0.72;
  background: rgba(8, 15, 28, 0.88);
}

.ranking-row.rank-up {
  border-color: rgba(34, 197, 94, 0.56);
  box-shadow: 0 0 0 1px rgba(34, 197, 94, 0.16), 0 14px 30px rgba(34, 197, 94, 0.1);
}

.ranking-row.rank-down {
  border-color: rgba(248, 113, 113, 0.52);
  box-shadow: 0 0 0 1px rgba(248, 113, 113, 0.14), 0 14px 30px rgba(248, 113, 113, 0.08);
}

.ranking-row.rank-refresh {
  border-color: rgba(59, 130, 246, 0.4);
  box-shadow: 0 0 0 1px rgba(59, 130, 246, 0.12), 0 14px 30px rgba(59, 130, 246, 0.08);
  animation: row-refresh-flash 1s ease;
}

.ranking-row.metric-improve {
  border-color: rgba(20, 184, 166, 0.4);
  background: linear-gradient(135deg, rgba(236, 253, 245, 0.95), rgba(255, 255, 255, 0.95));
  animation: row-improve-flash 1.05s ease;
}

.ranking-row.metric-regress {
  border-color: rgba(249, 115, 22, 0.42);
  background: linear-gradient(135deg, rgba(255, 247, 237, 0.95), rgba(255, 255, 255, 0.95));
  animation: row-regress-flash 1.05s ease;
}

.rank-index strong {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border-radius: 8px;
  background: rgba(15, 23, 42, 0.92);
  color: var(--pool-text-title);
  font-size: 17px;
  transition: transform 0.35s ease, background 0.35s ease, color 0.35s ease;
}

.ranking-row.rank-up .rank-index strong,
.ranking-row.metric-improve .rank-index strong {
  background: rgba(16, 185, 129, 0.14);
  color: var(--accent-emerald);
  transform: translateY(-2px) scale(1.06);
}

.ranking-row.rank-down .rank-index strong,
.ranking-row.metric-regress .rank-index strong {
  background: rgba(249, 115, 22, 0.12);
  color: var(--accent-amber);
  transform: translateY(2px) scale(1.03);
}

.rank-movement {
  display: inline-flex;
  margin-top: 6px;
  padding: 2px 7px;
  border-radius: 999px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  background: rgba(8, 15, 28, 0.86);
  color: var(--pool-text-subtle);
  font-size: 12px;
}

.account-cell strong,
.muted-cell strong,
.dispatch-cell strong,
.metric-cell strong {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.account-cell span,
.muted-cell span,
.dispatch-cell span,
.dispatch-cell small,
.metric-cell span,
.metric-cell small {
  display: block;
  overflow: hidden;
  margin-top: 4px;
  color: var(--pool-text-body);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dispatch-topline {
  display: flex;
  align-items: center;
  gap: 8px;
}

.dispatch-origin {
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  background: rgba(8, 15, 28, 0.86);
  color: var(--text-secondary);
  font-size: 11px;
  white-space: nowrap;
}

.dispatch-origin.backend {
  border-color: rgba(34, 211, 238, 0.16);
  background: linear-gradient(135deg, rgba(20, 184, 166, 0.12), rgba(8, 15, 28, 0.9));
  color: var(--accent-cyan);
}

.value-shell {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 28px;
}

.metric-main {
  transition: color 0.25s ease, transform 0.35s ease, text-shadow 0.35s ease;
}

.value-up {
  color: var(--accent-emerald);
  text-shadow: 0 0 14px rgba(16, 185, 129, 0.18);
  animation: value-up-pop 0.8s ease;
}

.value-down {
  color: var(--accent-amber);
  text-shadow: 0 0 14px rgba(249, 115, 22, 0.16);
  animation: value-down-pop 0.8s ease;
}

.value-delta,
.inline-delta {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.01em;
}

.value-delta {
  padding: 3px 8px;
  border-radius: 999px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  background: rgba(8, 15, 28, 0.84);
  animation: delta-float 0.85s ease;
}

.inline-delta {
  margin-top: 4px;
}

.delta-up {
  color: var(--accent-emerald);
}

.delta-down {
  color: var(--accent-amber);
}

.metric-subline {
  transition: color 0.25s ease, transform 0.3s ease;
}

.dispatch-cell strong {
  color: var(--accent-cyan);
  font-size: 21px;
}

.metric-cell strong {
  color: var(--pool-text-title);
  font-size: 18px;
}

.metric-cell.fast strong {
  color: var(--accent-cyan);
  font-size: 20px;
}

.metric-cell.danger strong,
.danger-text {
  color: var(--accent-red);
}

.rank-row-move,
.rank-row-enter-active,
.rank-row-leave-active {
  transition: all 0.42s cubic-bezier(0.22, 1, 0.36, 1);
}

.rank-row-enter-from,
.rank-row-leave-to {
  opacity: 0;
  transform: translateY(16px) scale(0.98);
}

.rank-row-leave-active {
  position: absolute;
  width: calc(100% - 20px);
}

@keyframes refresh-ping {
  0% {
    box-shadow: 0 0 0 0 rgba(20, 184, 166, 0.36);
    transform: scale(1);
  }

  70% {
    box-shadow: 0 0 0 10px rgba(20, 184, 166, 0);
    transform: scale(1.08);
  }

  100% {
    box-shadow: 0 0 0 0 rgba(20, 184, 166, 0);
    transform: scale(1);
  }
}

@keyframes board-scan {
  0% {
    transform: translateX(-100%);
    opacity: 0;
  }

  15% {
    opacity: 1;
  }

  100% {
    transform: translateX(100%);
    opacity: 0;
  }
}

@keyframes row-refresh-flash {
  0%,
  100% {
    transform: translateY(0);
  }

  40% {
    transform: translateY(-2px);
  }
}

@keyframes row-improve-flash {
  0%,
  100% {
    transform: translateY(0);
  }

  35% {
    transform: translateY(-3px);
    box-shadow: 0 18px 34px rgba(20, 184, 166, 0.16);
  }
}

@keyframes row-regress-flash {
  0%,
  100% {
    transform: translateY(0);
  }

  35% {
    transform: translateY(2px);
    box-shadow: 0 18px 34px rgba(249, 115, 22, 0.15);
  }
}

@keyframes value-up-pop {
  0% {
    transform: translateY(0) scale(1);
  }

  35% {
    transform: translateY(-2px) scale(1.04);
  }

  100% {
    transform: translateY(0) scale(1);
  }
}

@keyframes value-down-pop {
  0% {
    transform: translateY(0) scale(1);
  }

  35% {
    transform: translateY(2px) scale(1.03);
  }

  100% {
    transform: translateY(0) scale(1);
  }
}

@keyframes delta-float {
  0% {
    opacity: 0;
    transform: translateY(8px);
  }

  30% {
    opacity: 1;
    transform: translateY(0);
  }

  100% {
    opacity: 1;
    transform: translateY(0);
  }
}

@media (max-width: 1320px) {
  .rank-summary {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .ranking-board {
    overflow-x: auto;
  }

  .ranking-head,
  .ranking-row {
    min-width: 1380px;
  }
}

@media (max-width: 760px) {
  .rank-hero {
    flex-direction: column;
  }

  .rank-summary {
    grid-template-columns: 1fr;
  }

  .rank-actions {
    width: 100%;
  }
}
</style>
