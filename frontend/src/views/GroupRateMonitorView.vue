<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { ElMessage } from "element-plus";

import RateDiffDrawer from "../components/RateDiffDrawer.vue";
import { getGroupRateDiff, listCurrentGroupRates, syncAllGroupRates } from "../api/groupRates";
import { formatDateTimeToShanghai } from "../utils/datetime";

type GroupRateRow = {
  id: number;
  data_source_id: number;
  data_source_name?: string | null;
  group_external_id?: string | null;
  group_name: string;
  group_desc?: string | null;
  platform_name?: string | null;
  rate_multiplier: number;
  status?: string | null;
  captured_at: string;
  previous_rate_multiplier?: number | null;
  rate_change?: number | null;
  rate_change_percent?: number | null;
  rate_change_direction?: string | null;
};

type SyncSummary = {
  total_sources?: number;
  success_count?: number;
  failed_count?: number;
  skipped_count?: number;
  total_groups?: number;
  changed_count?: number;
  removed_count?: number;
  skipped?: boolean;
  reason?: string;
  cooldown_seconds?: number;
  results?: Array<Record<string, unknown>>;
};

type SourceSyncMeta = {
  data_source_id: number;
  data_source_name?: string | null;
  status?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  error_message?: string | null;
  count?: number | null;
  changed?: number | null;
  removed?: number | null;
};

type GroupRateCurrentMeta = {
  source_count?: number;
  success_count?: number;
  failed_count?: number;
  running_count?: number;
  latest_started_at?: string | null;
  latest_finished_at?: string | null;
  latest_error?: string | null;
  latest_error_source_name?: string | null;
  results?: SourceSyncMeta[];
};

type GroupRateCurrentResponse = {
  items?: GroupRateRow[];
  latest_sync?: GroupRateCurrentMeta | null;
};

const rows = ref<GroupRateRow[]>([]);
const diffRows = ref<Array<Record<string, unknown>>>([]);
const drawerVisible = ref(false);
const keyword = ref("");
const sourceFilter = ref("all");
const aiPlatformFilter = ref("all");
const changeFilter = ref("all");
const focusOnly = ref(false);
const sortOrder = ref("change_desc");
const loading = ref(false);
const refreshing = ref(false);
const syncing = ref(false);
const lastUpdatedAt = ref("");
const lastSyncAt = ref("");
const lastSyncError = ref("");
const syncHint = ref("页面优先展示本地缓存，后端会持续异步同步上游倍率，打开后即可看到最近结果。");
const syncSummary = ref<SyncSummary | null>(null);
const latestSyncMeta = ref<GroupRateCurrentMeta | null>(null);

const FOCUS_STORAGE_KEY = "group-rate-focused-groups";
const GROUP_RATE_CACHE_KEY = "group-rate-monitor-cache";
const VIEW_REFRESH_INTERVAL_MS = 10_000;
const STALE_MINUTES = 15;
let refreshTimer: number | null = null;
let requestVersion = 0;

const loadFocusedKeys = () => {
  try {
    const raw = localStorage.getItem(FOCUS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.map((item) => String(item)) : [];
  } catch {
    return [];
  }
};

const focusedGroupKeys = ref<string[]>(loadFocusedKeys());
const focusedKeySet = computed(() => new Set(focusedGroupKeys.value));

const loadCachedRows = () => {
  try {
    const raw = localStorage.getItem(GROUP_RATE_CACHE_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw) as { rows?: GroupRateRow[]; lastUpdatedAt?: string } | null;
    if (!parsed || !Array.isArray(parsed.rows)) return;
    rows.value = parsed.rows;
    lastUpdatedAt.value = parsed.lastUpdatedAt || "缓存";
  } catch {
    // ignore invalid local cache
  }
};

const persistRowsCache = () => {
  localStorage.setItem(
    GROUP_RATE_CACHE_KEY,
    JSON.stringify({
      rows: rows.value,
      lastUpdatedAt: lastUpdatedAt.value,
    }),
  );
};

const load = async (silent = false) => {
  if (silent && refreshing.value) return;
  if (silent) {
    refreshing.value = true;
  } else {
    loading.value = true;
  }
  const version = ++requestVersion;
  try {
    const payload = (await listCurrentGroupRates()) as GroupRateCurrentResponse | GroupRateRow[];
    if (version !== requestVersion) return;
    const response =
      Array.isArray(payload)
        ? { items: payload, latest_sync: null }
        : {
            items: Array.isArray(payload?.items) ? payload.items : [],
            latest_sync: payload?.latest_sync || null,
          };
    rows.value = response.items || [];
    latestSyncMeta.value = response.latest_sync || null;
    lastUpdatedAt.value = formatNow();
    lastSyncAt.value = response.latest_sync?.latest_finished_at
      ? formatTime(response.latest_sync.latest_finished_at)
      : "";
    lastSyncError.value = String(response.latest_sync?.latest_error || "");
    persistRowsCache();
    if (response.latest_sync?.running_count) {
      syncHint.value = `后端正在同步 ${response.latest_sync.running_count} 个上游源，页面显示的是最近一次入库结果。`;
    } else if (!silent && rows.value.length) {
      syncHint.value = "当前显示的是后端已同步入库的最新倍率缓存，页面会继续轮询刷新。";
    }
  } catch (error: any) {
    if (version !== requestVersion) return;
    lastSyncError.value = error?.response?.data?.detail || error?.message || "倍率数据加载失败";
    syncHint.value = rows.value.length
      ? "当前显示的是旧缓存倍率，页面会继续轮询读取后端最新结果。"
      : "暂时还没有倍率数据，请等待后端同步后再看。";
    if (!silent) {
      ElMessage.warning(lastSyncError.value);
    }
  } finally {
    if (silent) {
      refreshing.value = false;
    } else {
      loading.value = false;
    }
  }
};

const syncAndReload = async (silent = false) => {
  if (syncing.value) return;
  syncing.value = true;
  if (!silent) loading.value = true;
  try {
    syncSummary.value = (await syncAllGroupRates(!silent)) as SyncSummary;
    lastSyncError.value = "";
    if (syncSummary.value.skipped) {
      const waitSeconds = syncSummary.value.cooldown_seconds || 0;
      syncHint.value =
        syncSummary.value.reason === "already_running"
          ? "已有同步任务正在执行，请稍后查看轮询结果。"
          : `同步冷却中，约 ${waitSeconds} 秒后可再次手动同步。`;
    } else {
      lastSyncAt.value = formatNow();
      syncHint.value = `本轮同步完成：成功 ${syncSummary.value.success_count || 0} 个源，变化 ${
        syncSummary.value.changed_count || 0
      } 个，下架 ${syncSummary.value.removed_count || 0} 个，失败 ${syncSummary.value.failed_count || 0} 个。`;
    }
    await load(true);
    if (!silent) {
      if (syncSummary.value.skipped) {
        ElMessage.info(syncHint.value);
      } else {
        ElMessage.success(`同步完成：${syncSummary.value?.success_count || 0} 个上游成功`);
      }
    }
  } catch (error: any) {
    lastSyncError.value = error?.response?.data?.detail || error?.message || "倍率同步失败";
    syncHint.value = "同步失败，页面继续显示当前缓存倍率。";
    if (!silent) ElMessage.error(lastSyncError.value);
    await load(true);
  } finally {
    syncing.value = false;
    if (!silent) loading.value = false;
  }
};

const startTimers = () => {
  stopTimers();
  refreshTimer = window.setInterval(() => {
    void load(true);
  }, VIEW_REFRESH_INTERVAL_MS);
};

const stopTimers = () => {
  if (refreshTimer !== null) {
    window.clearInterval(refreshTimer);
    refreshTimer = null;
  }
};

const openDiff = async (sourceId: number) => {
  diffRows.value = await getGroupRateDiff(sourceId);
  drawerVisible.value = true;
};

const formatNow = () => new Date().toLocaleString("zh-CN", { hour12: false });

const formatSource = (row: GroupRateRow) => {
  const id = row.data_source_id ?? "-";
  const name = String(row.data_source_name ?? "").trim();
  return name ? `${id} 路 ${name}` : String(id);
};

const formatTime = (value: unknown) => formatDateTimeToShanghai(value);

const parseDate = (value: unknown) => {
  if (!value || typeof value !== "string") return null;
  const normalized = /(?:Z|[+-]\d{2}:\d{2})$/.test(value) ? value : `${value}Z`;
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? null : date;
};

const minutesSince = (value: unknown) => {
  const date = parseDate(value);
  if (!date) return null;
  return Math.max(0, Math.round((Date.now() - date.getTime()) / 60_000));
};

const buildFocusKey = (row: GroupRateRow) => {
  const sourceId = String(row.data_source_id ?? "").trim();
  const groupKey = String(row.group_external_id ?? row.group_name ?? "")
    .trim()
    .toLowerCase();
  return sourceId && groupKey ? `${sourceId}::${groupKey}` : "";
};

const isFocused = (row: GroupRateRow) => {
  const key = buildFocusKey(row);
  return key ? focusedKeySet.value.has(key) : false;
};

const persistFocusedGroups = () => {
  localStorage.setItem(FOCUS_STORAGE_KEY, JSON.stringify(focusedGroupKeys.value));
};

const toggleFocused = (row: GroupRateRow) => {
  const key = buildFocusKey(row);
  if (!key) return;
  if (focusedKeySet.value.has(key)) {
    focusedGroupKeys.value = focusedGroupKeys.value.filter((item) => item !== key);
  } else {
    focusedGroupKeys.value = [...focusedGroupKeys.value, key];
  }
  persistFocusedGroups();
};

const detectAiPlatform = (row: GroupRateRow) => {
  const text = `${row.group_name ?? ""} ${row.platform_name ?? ""} ${row.group_desc ?? ""}`.toLowerCase();
  if (text.includes("claude") || text.includes("ccmax") || text.includes("kiro") || text.includes("anthropic")) {
    return "claude";
  }
  if (text.includes("gpt") || text.includes("chatgpt") || text.includes("openai") || text.includes("o1") || text.includes("o3") || text.includes("o4")) {
    return "gpt";
  }
  if (text.includes("gemini") || text.includes("google")) return "gemini";
  if (text.includes("deepseek")) return "deepseek";
  return "other";
};

const aiPlatformLabel = (value: string) => {
  const labels: Record<string, string> = {
    claude: "Claude",
    gpt: "GPT",
    gemini: "Gemini",
    deepseek: "DeepSeek",
    other: "其他",
  };
  return labels[value] || value;
};

const aiPlatformClass = (value: string) => `platform-${value}`;

const sourceOptions = computed(() => {
  const seen = new Map<string, string>();
  rows.value.forEach((row) => {
    const id = String(row.data_source_id ?? "");
    const name = String(row.data_source_name ?? id).trim() || id;
    if (!seen.has(id)) seen.set(id, name);
  });
  return Array.from(seen.entries()).map(([value, label]) => ({ value, label }));
});

const sourceCount = computed(() => sourceOptions.value.length);
const focusedCount = computed(() => rows.value.filter((row) => isFocused(row)).length);
const changedRows = computed(() =>
  rows.value.filter((row) =>
    ["up", "down", "relisted", "removed", "status_changed"].includes(String(row.rate_change_direction ?? "")),
  ),
);
const changedCount = computed(() => changedRows.value.length);
const upCount = computed(() => rows.value.filter((row) => row.rate_change_direction === "up").length);
const downCount = computed(() => rows.value.filter((row) => row.rate_change_direction === "down").length);
const delistedCount = computed(() => rows.value.filter((row) => row.rate_change_direction === "removed").length);
const relistedCount = computed(() => rows.value.filter((row) => row.rate_change_direction === "relisted").length);
const statusChangedCount = computed(() =>
  rows.value.filter((row) => row.rate_change_direction === "status_changed").length,
);
const maxRate = computed(() => {
  const values = rows.value.map((row) => Number(row.rate_multiplier)).filter((value) => Number.isFinite(value));
  return values.length ? Math.max(...values) : null;
});
const staleRows = computed(() =>
  rows.value.filter((row) => {
    const minutes = minutesSince(row.captured_at);
    return minutes !== null && minutes >= STALE_MINUTES;
  }),
);
const focusedChangedCount = computed(() => changedRows.value.filter((row) => isFocused(row)).length);
const latestCapturedAt = computed(() => {
  const dates = rows.value
    .map((row) => parseDate(row.captured_at))
    .filter((item): item is Date => item instanceof Date);
  if (!dates.length) return "";
  return formatDateTimeToShanghai(
    dates.reduce((latest, current) => (current.getTime() > latest.getTime() ? current : latest)).toISOString(),
  );
});

const syncResultFailures = computed(() =>
  (syncSummary.value?.results || []).filter((item) => String(item.status || "") === "failed").slice(0, 3),
);
const latestSyncFailures = computed(() =>
  (latestSyncMeta.value?.results || []).filter((item) => String(item.status || "") === "failed").slice(0, 3),
);
const changeLabel = (row: GroupRateRow) => {
  const direction = String(row.rate_change_direction ?? "");
  if (direction === "up") return "上升";
  if (direction === "down") return "下降";
  if (direction === "relisted") return "重新上架";
  if (direction === "removed") return "已下架";
  if (direction === "status_changed") return "状态变化";
  if (direction === "same") return "不变";
  return "首次";
};

const changeClass = (row: GroupRateRow) => {
  const direction = String(row.rate_change_direction ?? "");
  if (direction === "up") return "change-up";
  if (direction === "down") return "change-down";
  if (direction === "relisted") return "change-relisted";
  if (direction === "removed") return "change-removed";
  if (direction === "status_changed") return "change-status";
  if (direction === "same") return "change-same";
  return "change-first";
};

const formatRate = (value: unknown) => {
  if (value === null || value === undefined || value === "") return "-";
  const numeric = Number(value);
  if (Number.isNaN(numeric)) return "-";
  return numeric.toFixed(3);
};

const formatChange = (row: GroupRateRow) => {
  const change = Number(row.rate_change ?? 0);
  if (row.previous_rate_multiplier === null || row.previous_rate_multiplier === undefined) return "-";
  if (Number.isNaN(change)) return "-";
  const prefix = change > 0 ? "+" : "";
  return `${prefix}${change.toFixed(3)}`;
};

const formatChangePercent = (row: GroupRateRow) => {
  const percent = Number(row.rate_change_percent ?? NaN);
  if (!Number.isFinite(percent)) return "-";
  const prefix = percent > 0 ? "+" : "";
  return `${prefix}${percent.toFixed(1)}%`;
};

const changeStrength = (row: GroupRateRow) => {
  const direction = String(row.rate_change_direction ?? "");
  if (["removed", "relisted", "status_changed"].includes(direction)) return "major";
  const magnitude = Math.abs(Number(row.rate_change_percent ?? row.rate_change ?? 0));
  if (magnitude >= 50) return "major";
  if (magnitude >= 10) return "medium";
  if (magnitude > 0) return "minor";
  return "stable";
};

const changeStrengthLabel = (row: GroupRateRow) => {
  const level = changeStrength(row);
  if (level === "major") return "剧烈";
  if (level === "medium") return "中等";
  if (level === "minor") return "轻微";
  return "稳定";
};

const isStale = (row: GroupRateRow) => {
  const minutes = minutesSince(row.captured_at);
  return minutes !== null && minutes >= STALE_MINUTES;
};

const freshnessLabel = (row: GroupRateRow) => {
  const minutes = minutesSince(row.captured_at);
  if (minutes === null) return "时间未知";
  if (minutes < 1) return "刚刚更新";
  if (minutes < STALE_MINUTES) return `${minutes} 分钟前`;
  return `已陈旧 ${minutes} 分钟`;
};

const filteredRows = computed(() => {
  const normalizedKeyword = keyword.value.trim().toLowerCase();
  const list = rows.value.filter((row) => {
    const aiPlatform = detectAiPlatform(row);
    const changeDirection = String(row.rate_change_direction ?? "first");
    const matchesKeyword =
      !normalizedKeyword ||
      `${row.group_name ?? ""} ${row.platform_name ?? ""} ${row.data_source_name ?? ""} ${row.group_desc ?? ""}`
        .toLowerCase()
        .includes(normalizedKeyword);
    const matchesSource = sourceFilter.value === "all" || String(row.data_source_id) === sourceFilter.value;
    const matchesAiPlatform = aiPlatformFilter.value === "all" || aiPlatform === aiPlatformFilter.value;
    const matchesChange = changeFilter.value === "all" || changeDirection === changeFilter.value;
    const matchesFocus = !focusOnly.value || isFocused(row);
    return matchesKeyword && matchesSource && matchesAiPlatform && matchesChange && matchesFocus;
  });

  const sorted = [...list];
  sorted.sort((left, right) => {
    const leftFocused = isFocused(left) ? 1 : 0;
    const rightFocused = isFocused(right) ? 1 : 0;
    if (leftFocused !== rightFocused) return rightFocused - leftFocused;

    const leftRate = Number(left.rate_multiplier ?? 0);
    const rightRate = Number(right.rate_multiplier ?? 0);
    const leftChange = Math.abs(Number(left.rate_change_percent ?? left.rate_change ?? 0));
    const rightChange = Math.abs(Number(right.rate_change_percent ?? right.rate_change ?? 0));
    const leftCaptured = parseDate(left.captured_at)?.getTime() ?? 0;
    const rightCaptured = parseDate(right.captured_at)?.getTime() ?? 0;

    if (sortOrder.value === "rate_desc") return rightRate - leftRate;
    if (sortOrder.value === "rate_asc") return leftRate - rightRate;
    if (sortOrder.value === "source_asc") {
      return formatSource(left).localeCompare(formatSource(right), "zh-CN");
    }
    if (sortOrder.value === "latest_desc") return rightCaptured - leftCaptured;
    return rightChange - leftChange;
  });
  return sorted;
});

onMounted(async () => {
  loadCachedRows();
  await load();
  startTimers();
});

onBeforeUnmount(() => {
  stopTimers();
});
</script>

<template>
  <div class="rate-monitor-page">
    <section class="rate-hero">
      <div>
        <p class="eyebrow">UPSTREAM RATE RADAR</p>
        <h2>倍率监控</h2>
        <p class="hero-copy">
          页面优先展示后端最近写入的倍率缓存，再持续轮询后端结果；重点关注、变化强弱、陈旧源和同步失败会在这里集中提醒。
        </p>
      </div>
      <div class="hero-actions">
        <div class="sync-pill" :class="{ active: syncing }">
          <span class="pulse-dot" />
          {{ syncing ? "正在同步上游" : "后端异步同步已开启" }}
        </div>
        <span class="time-text">页面刷新：{{ lastUpdatedAt || "-" }}</span>
        <span class="time-text">上游同步：{{ lastSyncAt || latestCapturedAt || "等待同步" }}</span>
        <span class="time-text hint">{{ syncHint }}</span>
        <el-button type="primary" :loading="syncing || loading" @click="syncAndReload(false)">立即同步</el-button>
      </div>
    </section>

    <el-alert
      v-if="lastSyncError"
      class="sync-alert"
      :title="lastSyncError"
      type="warning"
      show-icon
      :closable="false"
    />

    <section class="stat-grid">
      <article class="stat-card">
        <span>当前分组</span>
        <strong>{{ rows.length }}</strong>
        <small>{{ latestSyncMeta?.source_count || sourceCount }} 个上游源</small>
      </article>
      <article class="stat-card accent">
        <span>重点关注</span>
        <strong>{{ focusedCount }}</strong>
        <small>其中有变化 {{ focusedChangedCount }}</small>
      </article>
      <article class="stat-card danger">
        <span>最近变化</span>
        <strong>{{ changedCount }}</strong>
        <small>
          上升 {{ upCount }} / 下降 {{ downCount }} / 重上架 {{ relistedCount }} / 状态变化 {{ statusChangedCount }} / 下架
          {{ delistedCount || syncSummary?.removed_count || 0 }}
        </small>
      </article>
      <article class="stat-card amber">
        <span>陈旧数据</span>
        <strong>{{ staleRows.length }}</strong>
        <small>超过 {{ STALE_MINUTES }} 分钟未更新</small>
      </article>
      <article class="stat-card">
        <span>同步状态</span>
        <strong>{{ latestSyncMeta?.success_count || 0 }}/{{ latestSyncMeta?.source_count || sourceCount }}</strong>
        <small>失败 {{ latestSyncMeta?.failed_count || 0 }} / 运行中 {{ latestSyncMeta?.running_count || 0 }}</small>
      </article>
      <article class="stat-card ocean">
        <span>最高倍率</span>
        <strong>{{ maxRate === null ? "-" : formatRate(maxRate) }}</strong>
        <small>保留三位小数</small>
      </article>
    </section>

    <section v-if="syncSummary && !syncSummary.skipped" class="sync-summary-panel">
      <div class="sync-summary-main">
        <strong>本轮同步结果</strong>
        <span>
          成功 {{ syncSummary.success_count || 0 }} / 失败 {{ syncSummary.failed_count || 0 }} / 跳过
          {{ syncSummary.skipped_count || 0 }} / 分组 {{ syncSummary.total_groups || 0 }}
        </span>
      </div>
      <div class="sync-summary-meta">
        <span>变化 {{ syncSummary.changed_count || 0 }}</span>
        <span>下架 {{ syncSummary.removed_count || 0 }}</span>
        <span v-if="syncResultFailures.length">异常源 {{ syncResultFailures.length }}</span>
      </div>
    </section>

    <section class="insight-strip">
      <article class="insight-card danger">
        <span>异常源提醒</span>
        <strong>{{
          latestSyncFailures[0]?.data_source_name ||
          syncResultFailures[0]?.data_source_name ||
          (lastSyncError ? "最近同步存在失败源" : "暂无失败源")
        }}</strong>
        <small>
          {{
            latestSyncFailures[0]?.error_message ||
            syncResultFailures[0]?.error ||
            lastSyncError ||
            "本轮同步没有发现失败源。"
          }}
        </small>
      </article>
      <article class="insight-card amber">
        <span>陈旧源提醒</span>
        <strong>{{ staleRows[0] ? formatSource(staleRows[0]) : "暂无陈旧倍率" }}</strong>
        <small>{{ staleRows[0] ? freshnessLabel(staleRows[0]) : "最近采集时间都在阈值内。" }}</small>
      </article>
      <article class="insight-card ocean">
        <span>最近大变动</span>
        <strong>{{ changedRows[0]?.group_name || "暂无大变动分组" }}</strong>
        <small>
          {{
            changedRows[0]
              ? `${formatSource(changedRows[0])} / ${changeLabel(changedRows[0])} / ${formatChange(changedRows[0])}`
              : "当前倍率波动平稳。"
          }}
        </small>
      </article>
    </section>

    <section class="filter-panel">
      <el-input v-model="keyword" clearable placeholder="搜索分组 / 平台 / 数据源" />
      <el-select v-model="sourceFilter" placeholder="数据源">
        <el-option label="全部数据源" value="all" />
        <el-option
          v-for="option in sourceOptions"
          :key="option.value"
          :label="option.label"
          :value="option.value"
        />
      </el-select>
      <el-select v-model="aiPlatformFilter" placeholder="AI 平台">
        <el-option label="全部 AI 平台" value="all" />
        <el-option label="Claude" value="claude" />
        <el-option label="GPT" value="gpt" />
        <el-option label="Gemini" value="gemini" />
        <el-option label="DeepSeek" value="deepseek" />
        <el-option label="其他" value="other" />
      </el-select>
      <el-select v-model="changeFilter" placeholder="变化">
        <el-option label="全部变化" value="all" />
        <el-option label="仅上升" value="up" />
        <el-option label="仅下降" value="down" />
        <el-option label="仅重新上架" value="relisted" />
        <el-option label="仅状态变化" value="status_changed" />
        <el-option label="仅已下架" value="removed" />
        <el-option label="仅不变" value="same" />
        <el-option label="仅首次" value="first" />
      </el-select>
      <el-select v-model="sortOrder" placeholder="排序">
        <el-option label="变化幅度优先" value="change_desc" />
        <el-option label="倍率从高到低" value="rate_desc" />
        <el-option label="倍率从低到高" value="rate_asc" />
        <el-option label="按数据源排序" value="source_asc" />
        <el-option label="按最新采集排序" value="latest_desc" />
      </el-select>
      <el-switch v-model="focusOnly" inline-prompt active-text="只看重点" inactive-text="全部分组" />
    </section>

    <section v-loading="loading" class="rate-board">
      <div class="rate-board-head">
        <span>关注</span>
        <span>数据源</span>
        <span>AI 平台</span>
        <span>分组</span>
        <span>倍率</span>
        <span>变化</span>
        <span>采集时间</span>
        <span>操作</span>
      </div>

      <TransitionGroup name="rate-row" tag="div" class="rate-list">
        <div
          v-for="row in filteredRows"
          :key="`${row.data_source_id}-${row.group_external_id || row.group_name}`"
          class="rate-row"
          :class="[changeClass(row), { 'focused-rate-row': isFocused(row), 'stale-rate-row': isStale(row) }]"
        >
          <button class="focus-button" :class="{ active: isFocused(row) }" @click="toggleFocused(row)">
            {{ isFocused(row) ? "重点" : "关注" }}
          </button>

          <div class="source-cell">
            <strong>{{ formatSource(row) }}</strong>
            <span>{{ row.status || "active" }}</span>
          </div>

          <div class="platform-cell">
            <span class="platform-badge" :class="aiPlatformClass(detectAiPlatform(row))">
              {{ aiPlatformLabel(detectAiPlatform(row)) }}
            </span>
          </div>

          <div class="group-cell">
            <div class="group-mainline">
              <strong>{{ row.group_name }}</strong>
              <span v-if="isFocused(row)" class="mini-pill focus-pill">重点</span>
              <span v-if="row.rate_change_direction === 'removed'" class="mini-pill removed-pill">下架</span>
              <span v-else-if="row.rate_change_direction === 'relisted'" class="mini-pill relisted-pill">重上架</span>
              <span v-else-if="row.rate_change_direction === 'status_changed'" class="mini-pill status-pill">状态变化</span>
              <span v-if="isStale(row)" class="mini-pill stale-pill">陈旧</span>
            </div>
            <span>{{ row.platform_name || row.group_desc || "-" }}</span>
          </div>

          <div class="rate-cell">
            <strong>{{ formatRate(row.rate_multiplier) }}</strong>
            <span>上一档 {{ formatRate(row.previous_rate_multiplier) }}</span>
          </div>

          <div class="change-cell">
            <strong :class="`strength-${changeStrength(row)}`">{{ formatChange(row) }}</strong>
            <span>{{ changeLabel(row) }}</span>
            <small class="change-meta">{{ formatChangePercent(row) }} / {{ changeStrengthLabel(row) }}</small>
          </div>

          <div class="time-cell">
            <strong>{{ formatTime(row.captured_at) }}</strong>
            <span>{{ freshnessLabel(row) }}</span>
          </div>

          <el-button link type="primary" @click="openDiff(Number(row.data_source_id))">历史</el-button>
        </div>
      </TransitionGroup>

      <el-empty v-if="!loading && filteredRows.length === 0" description="暂无匹配的倍率分组" />
    </section>

    <RateDiffDrawer v-model="drawerVisible" :rows="diffRows" />
  </div>
</template>

<style scoped>
.rate-monitor-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.rate-hero {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  padding: 26px;
  border: 1px solid rgba(15, 118, 110, 0.18);
  border-radius: 24px;
  background:
    radial-gradient(circle at 8% 18%, rgba(20, 184, 166, 0.18), transparent 30%),
    radial-gradient(circle at 92% 0%, rgba(14, 165, 233, 0.16), transparent 32%),
    linear-gradient(135deg, rgba(248, 253, 252, 0.98), rgba(236, 248, 255, 0.94));
  box-shadow: 0 24px 60px rgba(15, 76, 92, 0.1);
}

.eyebrow {
  margin: 0 0 8px;
  color: var(--accent-cyan);
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.18em;
}

.rate-hero h2 {
  margin: 0;
  color: var(--pool-text-hero);
  font-size: 34px;
  letter-spacing: -0.04em;
}

.hero-copy {
  max-width: 720px;
  margin: 10px 0 0;
  color: var(--pool-text-body);
  line-height: 1.7;
}

.hero-actions {
  display: flex;
  min-width: 320px;
  flex-direction: column;
  align-items: flex-end;
  justify-content: center;
  gap: 9px;
}

.sync-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 999px;
  border: 1px solid rgba(34, 211, 238, 0.16);
  background: linear-gradient(135deg, rgba(20, 184, 166, 0.12), rgba(8, 15, 28, 0.9));
  color: var(--pool-text-title);
  font-weight: 700;
}

.pulse-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #22d3ee;
  box-shadow: 0 0 0 6px rgba(34, 211, 238, 0.08);
}

.sync-pill.active .pulse-dot {
  animation: pulse 1s infinite;
}

.time-text {
  color: var(--pool-text-body);
  font-size: 12px;
  text-align: right;
}

.time-text.hint {
  max-width: 420px;
  line-height: 1.6;
}

.sync-alert {
  border-radius: 14px;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 14px;
}

.stat-card {
  padding: 18px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  border-radius: 20px;
  background: linear-gradient(180deg, rgba(10, 18, 33, 0.96), rgba(8, 15, 28, 0.94));
  box-shadow: 0 14px 34px rgba(2, 8, 23, 0.24);
}

.stat-card span,
.stat-card small {
  display: block;
  color: var(--pool-text-body);
}

.stat-card strong {
  display: block;
  margin: 8px 0 5px;
  color: var(--pool-text-hero);
  font-size: 28px;
  letter-spacing: -0.03em;
}

.stat-card.accent strong {
  color: #0f766e;
}

.stat-card.danger strong {
  color: #dc2626;
}

.stat-card.amber strong {
  color: #b45309;
}

.stat-card.ocean strong {
  color: #0369a1;
}

.sync-summary-panel,
.insight-strip {
  display: grid;
  gap: 14px;
}

.sync-summary-panel {
  grid-template-columns: minmax(0, 1.2fr) minmax(0, 0.8fr);
  padding: 16px 18px;
  border: 1px solid rgba(14, 165, 233, 0.18);
  border-radius: 18px;
  background: linear-gradient(135deg, rgba(240, 249, 255, 0.96), rgba(255, 255, 255, 0.92));
}

.sync-summary-main strong,
.insight-card strong {
  display: block;
  color: #0f172a;
}

.sync-summary-main span,
.sync-summary-meta span,
.insight-card span,
.insight-card small {
  color: #64748b;
}

.sync-summary-main span,
.insight-card small {
  display: block;
  margin-top: 6px;
  line-height: 1.6;
}

.sync-summary-meta {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
  flex-wrap: wrap;
}

.insight-strip {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.insight-card {
  padding: 16px 18px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  border-radius: 18px;
  background: rgba(255, 255, 255, 0.9);
  box-shadow: 0 12px 30px rgba(15, 76, 92, 0.05);
}

.insight-card span {
  display: block;
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.08em;
}

.insight-card strong {
  margin-top: 10px;
  font-size: 18px;
  line-height: 1.45;
}

.insight-card small {
  display: block;
  margin-top: 8px;
}

.insight-card.danger {
  background: linear-gradient(135deg, rgba(254, 242, 242, 0.98), rgba(255, 255, 255, 0.94));
}

.insight-card.amber {
  background: linear-gradient(135deg, rgba(255, 251, 235, 0.98), rgba(255, 255, 255, 0.94));
}

.insight-card.ocean {
  background: linear-gradient(135deg, rgba(240, 249, 255, 0.98), rgba(255, 255, 255, 0.94));
}

.filter-panel {
  display: grid;
  grid-template-columns: minmax(220px, 1.6fr) repeat(4, minmax(140px, 1fr)) auto;
  gap: 12px;
  align-items: center;
  padding: 14px;
  border: 1px solid #dbe8f3;
  border-radius: 18px;
  background: rgba(255, 255, 255, 0.8);
}

.rate-board {
  overflow: hidden;
  border: 1px solid #d4e3f0;
  border-radius: 22px;
  background: rgba(255, 255, 255, 0.78);
  box-shadow: 0 18px 42px rgba(15, 76, 92, 0.08);
}

.rate-board-head,
.rate-row {
  display: grid;
  grid-template-columns: 82px minmax(160px, 1fr) 110px minmax(260px, 1.45fr) 120px 140px minmax(170px, 1fr) 70px;
  gap: 14px;
  align-items: center;
}

.rate-board-head {
  padding: 14px 18px;
  color: #64748b;
  font-size: 12px;
  background: #eef6fb;
}

.rate-list {
  position: relative;
  padding: 2px 0;
}

.rate-row {
  margin: 10px;
  padding: 14px;
  border: 1px solid #d8e6f0;
  border-left: 4px solid transparent;
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.94);
  color: #0f172a;
  box-shadow: 0 8px 22px rgba(15, 76, 92, 0.05);
  transition:
    transform 0.35s ease,
    border-color 0.35s ease,
    background 0.35s ease,
    box-shadow 0.35s ease;
}

.rate-row:hover {
  transform: translateY(-1px);
  box-shadow: 0 14px 32px rgba(15, 76, 92, 0.09);
}

.rate-row.focused-rate-row {
  background: linear-gradient(135deg, rgba(255, 251, 235, 0.96), rgba(255, 255, 255, 0.92));
  border-color: rgba(245, 158, 11, 0.42);
}

.rate-row.stale-rate-row {
  box-shadow: 0 0 0 1px rgba(245, 158, 11, 0.12), 0 10px 28px rgba(245, 158, 11, 0.08);
}

.rate-row.change-up {
  border-left-color: #ef4444;
}

.rate-row.change-down {
  border-left-color: #10b981;
}

.rate-row.change-first {
  border-left-color: #f59e0b;
}

.rate-row.change-relisted {
  border-left-color: #06b6d4;
}

.rate-row.change-removed {
  border-left-color: #7c3aed;
  background: linear-gradient(135deg, rgba(245, 243, 255, 0.96), rgba(255, 255, 255, 0.92));
}

.rate-row.change-status {
  border-left-color: #f97316;
}

.focus-button {
  width: 58px;
  height: 30px;
  border: 1px solid rgba(148, 163, 184, 0.18);
  border-radius: 999px;
  background: linear-gradient(180deg, rgba(10, 18, 33, 0.96), rgba(8, 15, 28, 0.92));
  color: var(--pool-text-subtle);
  cursor: pointer;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.02);
}

.focus-button.active {
  border-color: rgba(245, 158, 11, 0.28);
  background: linear-gradient(135deg, rgba(245, 158, 11, 0.16), rgba(8, 15, 28, 0.92));
  color: #ffd47e;
  font-weight: 800;
  box-shadow:
    0 10px 22px rgba(245, 158, 11, 0.1),
    inset 0 0 0 1px rgba(245, 158, 11, 0.08);
}

.source-cell strong,
.group-cell strong,
.rate-cell strong,
.change-cell strong,
.time-cell strong {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.source-cell span,
.group-cell span,
.rate-cell span,
.change-cell span,
.change-cell small,
.time-cell span {
  display: block;
  overflow: hidden;
  margin-top: 4px;
  color: #64748b;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.platform-cell {
  display: flex;
  align-items: center;
}

.platform-badge {
  display: inline-flex;
  align-items: center;
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid rgba(148, 163, 184, 0.18);
  background: rgba(8, 15, 28, 0.88);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.02);
  color: var(--pool-text-body);
  font-size: 12px;
  font-weight: 800;
}

.platform-claude {
  border-color: rgba(245, 158, 11, 0.16);
  background: linear-gradient(135deg, rgba(245, 158, 11, 0.14), rgba(8, 15, 28, 0.9));
  color: #ffd47e;
}

.platform-gpt {
  border-color: rgba(20, 184, 166, 0.16);
  background: linear-gradient(135deg, rgba(20, 184, 166, 0.12), rgba(8, 15, 28, 0.9));
  color: #92ecff;
}

.platform-gemini {
  border-color: rgba(59, 130, 246, 0.16);
  background: linear-gradient(135deg, rgba(59, 130, 246, 0.12), rgba(8, 15, 28, 0.9));
  color: #9fc1ff;
}

.platform-deepseek {
  border-color: rgba(239, 68, 68, 0.16);
  background: linear-gradient(135deg, rgba(239, 68, 68, 0.12), rgba(8, 15, 28, 0.9));
  color: #ffb0bd;
}

.platform-other {
  background: linear-gradient(135deg, rgba(100, 116, 139, 0.12), rgba(8, 15, 28, 0.9));
  color: var(--pool-text-subtle);
}

.group-mainline {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.mini-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  background: rgba(8, 15, 28, 0.84);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.02);
  color: var(--pool-text-body);
  font-size: 11px;
  font-weight: 800;
  white-space: nowrap;
}

.focus-pill {
  border-color: rgba(245, 158, 11, 0.16);
  background: linear-gradient(135deg, rgba(245, 158, 11, 0.14), rgba(8, 15, 28, 0.9));
  color: #ffd47e;
}

.removed-pill {
  border-color: rgba(124, 58, 237, 0.16);
  background: linear-gradient(135deg, rgba(124, 58, 237, 0.12), rgba(8, 15, 28, 0.9));
  color: #c4b5fd;
}

.relisted-pill {
  border-color: rgba(14, 165, 233, 0.16);
  background: linear-gradient(135deg, rgba(14, 165, 233, 0.12), rgba(8, 15, 28, 0.9));
  color: #9edcff;
}

.status-pill {
  border-color: rgba(249, 115, 22, 0.16);
  background: linear-gradient(135deg, rgba(249, 115, 22, 0.12), rgba(8, 15, 28, 0.9));
  color: #ffd1a3;
}

.stale-pill {
  border-color: rgba(245, 158, 11, 0.16);
  background: linear-gradient(135deg, rgba(245, 158, 11, 0.12), rgba(8, 15, 28, 0.9));
  color: #ffd47e;
}

.rate-cell strong {
  color: #0f766e;
  font-size: 20px;
}

.change-cell strong {
  font-size: 16px;
}

.change-cell .strength-major {
  color: #b91c1c;
}

.change-cell .strength-medium {
  color: #d97706;
}

.change-cell .strength-minor {
  color: #0f766e;
}

.change-cell .strength-stable {
  color: #475569;
}

.change-meta {
  font-weight: 700;
}

.rate-row-move,
.rate-row-enter-active,
.rate-row-leave-active {
  transition: all 0.42s cubic-bezier(0.22, 1, 0.36, 1);
}

.rate-row-enter-from,
.rate-row-leave-to {
  opacity: 0;
  transform: translateY(12px) scale(0.98);
}

.rate-row-leave-active {
  position: absolute;
  width: calc(100% - 20px);
}

@keyframes pulse {
  0% {
    box-shadow: 0 0 0 0 rgba(20, 184, 166, 0.3);
  }
  100% {
    box-shadow: 0 0 0 10px rgba(20, 184, 166, 0);
  }
}

@media (max-width: 1280px) {
  .rate-hero {
    flex-direction: column;
  }

  .hero-actions {
    align-items: flex-start;
  }

  .stat-grid,
  .insight-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .sync-summary-panel {
    grid-template-columns: 1fr;
  }

  .sync-summary-meta {
    justify-content: flex-start;
  }

  .filter-panel {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .rate-board {
    overflow-x: auto;
  }

  .rate-board-head,
  .rate-row {
    min-width: 1180px;
  }
}

@media (max-width: 760px) {
  .stat-grid,
  .insight-strip,
  .filter-panel {
    grid-template-columns: 1fr;
  }
}
</style>

<style>
.rate-monitor-page {
  --pool-text-hero: #f4fbff;
  --pool-text-title: #e5f1ff;
  --pool-text-body: #c7d9eb;
  --pool-text-subtle: #a5bed7;
  --pool-text-muted-2: #7e98b5;
  --pool-text-accent: #92ecff;
  --pool-text-success: #7cefcf;
  --pool-text-warning: #ffd47e;
  --pool-text-danger: #ff9daf;
}

.rate-monitor-page .eyebrow {
  color: var(--pool-text-accent) !important;
  text-shadow: 0 0 18px rgba(34, 211, 238, 0.24);
}

.rate-monitor-page .rate-hero h2,
.rate-monitor-page .stat-card strong,
.rate-monitor-page .insight-card strong,
.rate-monitor-page .rate-row strong,
.rate-monitor-page .change-cell strong,
.rate-monitor-page .source-cell strong,
.rate-monitor-page .group-cell strong,
.rate-monitor-page .rate-cell strong,
.rate-monitor-page .time-cell strong {
  color: var(--pool-text-hero) !important;
}

.rate-monitor-page .hero-copy,
.rate-monitor-page .time-text,
.rate-monitor-page .sync-summary-main span,
.rate-monitor-page .sync-summary-meta span,
.rate-monitor-page .change-cell span,
.rate-monitor-page .change-cell small,
.rate-monitor-page .source-cell span,
.rate-monitor-page .group-cell span,
.rate-monitor-page .rate-cell span,
.rate-monitor-page .time-cell span {
  color: var(--pool-text-body) !important;
}

.rate-monitor-page .stat-card span,
.rate-monitor-page .stat-card small,
.rate-monitor-page .insight-card span,
.rate-monitor-page .insight-card small,
.rate-monitor-page .platform-badge,
.rate-monitor-page .mini-pill,
.rate-monitor-page .focus-button {
  color: var(--pool-text-title) !important;
}

.rate-monitor-page .stat-card.accent strong,
.rate-monitor-page .change-cell .strength-minor {
  color: var(--pool-text-success) !important;
}

.rate-monitor-page .stat-card.amber strong,
.rate-monitor-page .change-cell .strength-medium {
  color: var(--pool-text-warning) !important;
}

.rate-monitor-page .stat-card.danger strong,
.rate-monitor-page .change-cell .strength-major {
  color: var(--pool-text-danger) !important;
}

.rate-monitor-page .stat-card.ocean strong,
.rate-monitor-page .platform-badge.platform-gpt,
.rate-monitor-page .platform-badge.platform-gemini {
  color: var(--pool-text-accent) !important;
}

.rate-monitor-page .sync-summary-panel,
.rate-monitor-page .insight-card,
.rate-monitor-page .filter-panel,
.rate-monitor-page .rate-board {
  border-color: rgba(148, 163, 184, 0.14) !important;
  background: linear-gradient(180deg, rgba(10, 18, 33, 0.96), rgba(8, 15, 28, 0.94)) !important;
}

.rate-monitor-page .sync-summary-main strong,
.rate-monitor-page .insight-card strong {
  color: var(--pool-text-hero) !important;
}

.rate-monitor-page .insight-card.danger small,
.rate-monitor-page .insight-card.amber small,
.rate-monitor-page .insight-card.ocean small {
  color: var(--pool-text-body) !important;
}

.rate-monitor-page .rate-board-head {
  color: var(--pool-text-muted-2) !important;
}

.rate-monitor-page .rate-row {
  color: var(--pool-text-title) !important;
}

.rate-monitor-page .source-cell span,
.rate-monitor-page .group-cell span,
.rate-monitor-page .rate-cell span,
.rate-monitor-page .change-cell span,
.rate-monitor-page .change-cell small,
.rate-monitor-page .time-cell span {
  color: var(--pool-text-subtle) !important;
}

.rate-monitor-page .platform-badge,
.rate-monitor-page .mini-pill,
.rate-monitor-page .focus-button {
  border-color: rgba(148, 163, 184, 0.16) !important;
}

.rate-monitor-page .focus-button {
  color: var(--pool-text-body) !important;
}

.rate-monitor-page .focus-button.active {
  color: #ffd47e !important;
}

.rate-monitor-page .el-empty__description {
  color: var(--pool-text-body) !important;
}

.rate-monitor-page .el-button.is-link {
  color: var(--pool-text-accent) !important;
}

.rate-monitor-page .el-button.is-link:hover {
  color: #dff9ff !important;
}
</style>
