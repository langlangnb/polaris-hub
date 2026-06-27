<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { ElMessage } from "element-plus";

import DataSourceFormDrawer from "../components/DataSourceFormDrawer.vue";
import {
  createDataSource,
  listDataSources,
  refreshDataSourceBalance,
  syncDataSourceNow,
  testDataSourceLogin,
  updateDataSource,
} from "../api/dataSources";
import { formatDateTimeToShanghai } from "../utils/datetime";

const BALANCE_POLL_INTERVAL_MS = 5000;

const drawerVisible = ref(false);
const rows = ref<Array<Record<string, unknown>>>([]);
const editingRow = ref<Record<string, unknown> | null>(null);
const loading = ref(false);
const balanceLoading = ref(false);
const balanceRefreshing = ref(false);
const balanceLastSuccessAt = ref<string | null>(null);
const balanceLastFailure = ref("");
const testingId = ref<number | null>(null);
const syncingId = ref<number | null>(null);
const refreshingBalanceId = ref<number | null>(null);
const submitting = ref(false);
let balancePollingTimer: number | null = null;
const refreshingBalanceIds = ref<Set<number>>(new Set());

const enabledRowsCount = computed(() => rows.value.filter((row) => Boolean(row.is_enabled)).length);

const cachedRowsCount = computed(
  () => rows.value.filter((row) => row.realtime_balance !== null && row.realtime_balance !== undefined).length,
);

const activeRefreshingCount = computed(() => refreshingBalanceIds.value.size);

const dashboardStateLabel = computed(() => {
  if (loading.value) return "正在读取数据源";
  if (balanceLoading.value) return "正在刷新当前页缓存";
  if (balanceRefreshing.value) return "正在轮询最新缓存";
  if (balanceLastFailure.value) return "最近一次缓存读取失败，已保留当前显示";
  return "仅读取后端缓存，轻量轮询已开启";
});

const dashboardStateType = computed(() => {
  if (balanceRefreshing.value || balanceLoading.value) return "warning";
  if (balanceLastFailure.value) return "danger";
  return "success";
});

const nowText = () => new Date().toLocaleTimeString("zh-CN", { hour12: false });

const errorDetail = (error: any, fallback: string) => error?.response?.data?.detail || error?.message || fallback;

const noteBalanceRefreshSuccess = () => {
  balanceLastSuccessAt.value = nowText();
  balanceLastFailure.value = "";
};

const noteBalanceRefreshFailure = (message: string) => {
  balanceLastFailure.value = compactText(message, 42);
};

const mergeBalances = (balances: Array<Record<string, unknown>>) => {
  const balanceMap = new Map<number, Record<string, unknown>>(
    balances.map((item) => [Number(item.data_source_id), item]),
  );
  rows.value = rows.value.map((row) =>
    balanceMap.has(Number(row.id))
      ? {
          ...row,
          ...balanceMap.get(Number(row.id)),
        }
      : row,
  );
};

const markRowsRefreshing = (ids: number[], refreshing: boolean) => {
  const next = new Set(refreshingBalanceIds.value);
  ids.forEach((id) => {
    if (refreshing) {
      next.add(id);
    } else {
      next.delete(id);
    }
  });
  refreshingBalanceIds.value = next;
};

const hasBalanceValue = (row: Record<string, unknown>) => {
  const value = row.realtime_balance;
  return value !== null && value !== undefined && value !== "";
};

const isBalanceResultOk = (balance: Record<string, unknown>) => balance.status === "ok";

const markBalanceRequestFailed = (ids: number[], message: string) => {
  const idSet = new Set(ids);
  rows.value = rows.value.map((row) => {
    if (!idSet.has(Number(row.id))) return row;
    if (!hasBalanceValue(row)) {
      return {
        ...row,
        balance_sync_status: "failed",
        balance_sync_error: message,
        cached: false,
        stale: false,
        status: "error",
        message,
      };
    }
    return {
      ...row,
      balance_sync_status: "failed",
      balance_sync_error: message,
      cached: true,
      stale: true,
      status: "stale",
      message: `${message}，已保留当前显示余额`,
    };
  });
};

const normalizeRows = (items: Array<Record<string, unknown>>) =>
  items.map((item) => ({
    ...item,
    realtime_balance: item.realtime_balance ?? null,
    realtime_balance_unit: item.realtime_balance_unit ?? null,
    realtime_balance_raw: item.realtime_balance_raw ?? null,
    balance_updated_at: item.balance_updated_at ?? null,
    balance_sync_status: item.balance_sync_status ?? "idle",
    balance_sync_started_at: item.balance_sync_started_at ?? null,
    balance_sync_finished_at: item.balance_sync_finished_at ?? null,
    balance_sync_error: item.balance_sync_error ?? null,
    cached: Boolean(item.cached ?? (item.realtime_balance !== null && item.realtime_balance !== undefined)),
    stale: Boolean(item.stale ?? false),
    status:
      typeof item.status === "string"
        ? item.status
        : item.realtime_balance !== null && item.realtime_balance !== undefined
          ? "ok"
          : "idle",
    message: item.message ?? null,
  }));

const fetchRows = async () => normalizeRows(await listDataSources());

const load = async (silent = false) => {
  if (silent && (loading.value || balanceLoading.value || balanceRefreshing.value)) return false;
  if (silent) {
    balanceRefreshing.value = true;
  } else {
    loading.value = true;
  }
  try {
    rows.value = await fetchRows();
    noteBalanceRefreshSuccess();
    return true;
  } catch (error: any) {
    if (!silent) {
      rows.value = [];
    }
    const message = errorDetail(error, silent ? "读取数据源缓存失败" : "加载数据源列表失败");
    noteBalanceRefreshFailure(message);
    if (!silent) {
      ElMessage.error(message);
    }
    return false;
  } finally {
    if (silent) {
      balanceRefreshing.value = false;
    } else {
      loading.value = false;
    }
  }
};

const startBalancePolling = () => {
  stopBalancePolling();
  balancePollingTimer = window.setInterval(() => {
    void load(true);
  }, BALANCE_POLL_INTERVAL_MS);
};

const stopBalancePolling = () => {
  if (balancePollingTimer !== null) {
    window.clearInterval(balancePollingTimer);
    balancePollingTimer = null;
  }
};

const onRefreshCurrentPageBalances = async () => {
  if (balanceLoading.value || loading.value) return;
  balanceLoading.value = true;
  try {
    rows.value = await fetchRows();
    noteBalanceRefreshSuccess();
    ElMessage.success("当前页缓存已刷新");
  } catch (error: any) {
    const message = errorDetail(error, "刷新当前页缓存失败");
    noteBalanceRefreshFailure(message);
    ElMessage.error(message);
  } finally {
    balanceLoading.value = false;
  }
};

const onSubmit = async (payload: Record<string, unknown>) => {
  submitting.value = true;
  try {
    if (editingRow.value?.id) {
      await updateDataSource(Number(editingRow.value.id), payload);
      ElMessage.success("数据源已更新");
    } else {
      await createDataSource(payload);
      ElMessage.success("数据源已创建");
    }
    drawerVisible.value = false;
    editingRow.value = null;
    await load();
  } finally {
    submitting.value = false;
  }
};

const onTestLogin = async (id: number) => {
  testingId.value = id;
  try {
    const result = await testDataSourceLogin(id);
    ElMessage.success(`测试登录成功，认证方式：${result.auth_mode || "unknown"}`);
    await load();
  } catch (error: any) {
    ElMessage.error(errorDetail(error, "测试登录失败"));
    await load();
  } finally {
    testingId.value = null;
  }
};

const onSyncNow = async (id: number) => {
  syncingId.value = id;
  try {
    const result = await syncDataSourceNow(id);
    ElMessage.success(`同步完成：${JSON.stringify(result)}`);
    await load();
  } catch (error: any) {
    ElMessage.error(errorDetail(error, "立即同步失败"));
    await load();
  } finally {
    syncingId.value = null;
  }
};

const onRefreshBalance = async (id: number) => {
  refreshingBalanceId.value = id;
  markRowsRefreshing([id], true);
  try {
    const result = await refreshDataSourceBalance(id);
    mergeBalances([result]);
    if (isBalanceResultOk(result)) {
      noteBalanceRefreshSuccess();
      ElMessage.success("余额已刷新");
    } else {
      const message = String(result.message || result.last_error || "余额刷新失败，已保留缓存");
      noteBalanceRefreshFailure(message);
      ElMessage.warning(compactText(message, 48));
    }
  } catch (error: any) {
    const message = errorDetail(error, "刷新余额失败");
    markBalanceRequestFailed([id], message);
    noteBalanceRefreshFailure(message);
    ElMessage.error(message);
  } finally {
    markRowsRefreshing([id], false);
    refreshingBalanceId.value = null;
  }
};

const openCreate = () => {
  editingRow.value = null;
  drawerVisible.value = true;
};

const openEdit = (row: Record<string, unknown>) => {
  editingRow.value = { ...row };
  drawerVisible.value = true;
};

const closeDrawer = (value: boolean) => {
  drawerVisible.value = value;
  if (!value) {
    editingRow.value = null;
  }
};

const formatTime = (value: unknown) => {
  return formatDateTimeToShanghai(value);
};

const formatBalanceUpdatedAt = (row: Record<string, unknown>) => {
  const value = row.balance_updated_at;
  if (!value || typeof value !== "string") return "未更新";
  return formatTime(value);
};

const formatBalanceSyncAt = (row: Record<string, unknown>) => {
  const value = row.balance_sync_finished_at || row.balance_sync_started_at;
  if (!value || typeof value !== "string") return "-";
  return formatTime(value);
};

const textValue = (value: unknown) => (typeof value === "string" ? value.trim() : "");

const compactText = (value: unknown, limit = 42) => {
  const text = textValue(value);
  if (!text) return "-";
  return text.length > limit ? `${text.slice(0, limit)}...` : text;
};

const fullText = (value: unknown) => textValue(value) || "-";

const kindLabel = (value: unknown) => {
  return value === "own_customer" ? "自有客户源" : "上游倍率源";
};

const statusType = (value: unknown) => {
  if (value === "healthy") return "success";
  if (value === "error") return "danger";
  return "info";
};

const isBalanceRefreshing = (row: Record<string, unknown>) => refreshingBalanceIds.value.has(Number(row.id));

const isFailureFallback = (row: Record<string, unknown>) => {
  return row.status === "stale" && Boolean(row.cached);
};

const balanceStatusType = (row: Record<string, unknown>) => {
  if (isBalanceRefreshing(row)) return "warning";
  if (isFailureFallback(row)) return "danger";
  if (row.cached && row.stale) return "warning";
  if (row.cached) return "info";
  if (row.status === "ok") return "success";
  if (row.status === "timeout" || row.status === "error") return "danger";
  return "info";
};

const balanceStatusLabel = (row: Record<string, unknown>) => {
  if (isBalanceRefreshing(row)) return "刷新中";
  if (isFailureFallback(row)) return "失败回退";
  if (row.cached && row.stale) return "旧缓存";
  if (row.cached) return "缓存";
  if (row.status === "ok") return "实时";
  if (row.status === "timeout") return "超时";
  if (row.status === "error") return "失败";
  if (row.status === "needs_refresh") return "需登录";
  if (row.status === "needs_login") return "待登录";
  if (row.status === "disabled") return "停用";
  if (row.status === "missing_credential") return "缺凭证";
  if (row.status === "not_found") return "不存在";
  return row.status === "idle" ? "待加载" : String(row.status || "未知");
};

const balanceToneClass = (row: Record<string, unknown>) => {
  if (isBalanceRefreshing(row)) return "balance--refreshing";
  if (isFailureFallback(row)) return "balance--fallback";
  if (row.cached && row.stale) return "balance--stale";
  if (row.cached) return "balance--cached";
  if (row.status === "ok") return "balance--realtime";
  if (row.status === "timeout" || row.status === "error") return "balance--error";
  return "balance--idle";
};

const platformTagType = (value: unknown) => {
  return value === "sub2api" ? "primary" : "warning";
};

const formatRealtimeBalance = (row: Record<string, unknown>) => {
  const value = row.realtime_balance;
  if (value === null || value === undefined || value === "") return "-";
  const amount = Number(value);
  if (Number.isNaN(amount)) return "-";
  if (row.realtime_balance_unit === "quota_balance") {
    return amount.toFixed(6);
  }
  return amount.toFixed(6);
};

const balanceHint = (row: Record<string, unknown>) => {
  if (isBalanceRefreshing(row)) return row.cached ? "正在手动刷新，当前先显示缓存" : "正在手动拉取余额";
  if (isFailureFallback(row)) return compactText(row.message || row.last_error || "拉取失败，已回退到缓存", 34);
  if (row.cached && row.stale) return "缓存可能较旧，可按需手动刷新余额";
  if (row.status === "timeout") return "请求超时";
  if (row.status === "error") return "请求失败";
  if (row.status === "needs_refresh") return "需要重新登录";
  if (row.status === "needs_login") return "请先测试登录";
  if (row.status === "disabled") return "数据源已停用";
  if (row.status === "missing_credential") return "未配置账号凭证";
  if (row.status === "not_found") return "数据源不存在";
  if (row.realtime_balance_unit === "quota_balance") {
    return row.cached ? "newapi quota 换算，来自缓存" : "newapi quota 换算，当前显示值";
  }
  if (row.cached) return "后端缓存余额";
  if (row.status === "idle") return "等待加载";
  return "余额数据可用";
};

const balanceTooltip = (row: Record<string, unknown>) => {
  const details = [fullText(row.message), fullText(row.last_error)]
    .filter((item) => item !== "-")
    .filter((item, index, all) => all.indexOf(item) === index);
  const updatedAt = formatBalanceUpdatedAt(row);
  const suffix = updatedAt === "未更新" ? "" : `；更新：${updatedAt}`;
  return details.length ? `${details.join("；")}${suffix}` : `${balanceHint(row)}${suffix}`;
};

const balanceSyncStatusType = (row: Record<string, unknown>) => {
  if (row.balance_sync_status === "success") return "success";
  if (row.balance_sync_status === "failed") return "danger";
  if (row.balance_sync_status === "running") return "warning";
  return "info";
};

const balanceSyncStatusLabel = (row: Record<string, unknown>) => {
  if (row.balance_sync_status === "success") return "后端成功";
  if (row.balance_sync_status === "failed") return "后端失败";
  if (row.balance_sync_status === "running") return "后端同步中";
  return "未运行";
};

const balanceSyncHint = (row: Record<string, unknown>) => {
  const syncError = textValue(row.balance_sync_error);
  if (syncError) return compactText(syncError, 36);
  if (row.balance_sync_status === "success") return "后台余额任务最近一次已成功完成";
  if (row.balance_sync_status === "running") return "后台正在静默拉取最新余额";
  if (row.balance_sync_status === "failed") return "后台最近一次余额同步失败";
  return "等待后台首次余额同步";
};

onMounted(async () => {
  await load();
  startBalancePolling();
});

onBeforeUnmount(() => {
  stopBalancePolling();
});
</script>

<template>
  <div class="data-source-page">
    <section class="source-hero">
      <div>
        <p class="eyebrow">LIVE BALANCE WATCH</p>
        <h2>数据源管理</h2>
        <p>打开页面只读取后端缓存余额，并通过轻量列表轮询展示后台已更新的数据；如需远端更新，请使用行内手动操作。</p>
      </div>
      <div class="source-actions">
        <span class="live-pill" :class="{ active: balanceRefreshing || balanceLoading }">
          <span class="live-dot" />
          {{ balanceRefreshing ? "正在轮询最新缓存" : balanceLoading ? "正在刷新当前页缓存" : "缓存列表轮询已开启" }}
        </span>
        <el-button :loading="balanceLoading" @click="onRefreshCurrentPageBalances">刷新当前页缓存</el-button>
        <el-button type="primary" @click="openCreate">新增数据源</el-button>
      </div>
    </section>

    <section class="balance-dashboard">
      <div class="dashboard-card dashboard-card--primary">
        <span class="dashboard-label">刷新状态</span>
        <div class="dashboard-value">
          <span class="status-orb" :class="{ active: balanceRefreshing || balanceLoading }" />
          <el-tag effect="dark" :type="dashboardStateType">{{ dashboardStateLabel }}</el-tag>
        </div>
        <p>页面仅读取后端缓存，不再自动强刷远端余额。</p>
      </div>
      <div class="dashboard-card">
        <span class="dashboard-label">行级刷新</span>
        <strong>{{ activeRefreshingCount }}/{{ enabledRowsCount }}</strong>
        <p>{{ activeRefreshingCount ? "当前批次正在刷新，余额卡片会高亮闪烁。" : "当前没有行在刷新。" }}</p>
      </div>
      <div class="dashboard-card">
        <span class="dashboard-label">最后成功</span>
        <strong>{{ balanceLastSuccessAt || "等待首次成功" }}</strong>
        <p>已展示缓存 {{ cachedRowsCount }} 条，列表会轻量轮询缓存更新。</p>
      </div>
      <div class="dashboard-card dashboard-card--error">
        <span class="dashboard-label">失败提示</span>
        <el-tooltip :content="balanceLastFailure" placement="top" :disabled="!balanceLastFailure">
          <strong>{{ balanceLastFailure || "暂无失败" }}</strong>
        </el-tooltip>
        <p>失败时只显示短提示，不撑开表格。</p>
      </div>
    </section>

    <el-table v-loading="loading" :data="rows" border class="source-table">
      <el-table-column prop="name" label="名称" min-width="150" />
      <el-table-column label="类型" width="120">
        <template #default="{ row }">
          <el-tag>{{ kindLabel(row.source_kind) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="平台" width="100">
        <template #default="{ row }">
          <el-tag :type="platformTagType(row.platform)">{{ row.platform }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="base_url" label="Base URL" min-width="180" />
      <el-table-column prop="username" label="账号" min-width="140" />
      <el-table-column label="实时余额" min-width="260">
        <template #default="{ row }">
          <el-tooltip :content="balanceTooltip(row)" placement="top" :show-after="300">
            <div class="balance-card" :class="balanceToneClass(row)">
              <div class="balance-cell">
                <span class="balance-dot" />
                <strong>{{ formatRealtimeBalance(row) }}</strong>
                <el-tag size="small" :type="balanceStatusType(row)">
                  {{ balanceStatusLabel(row) }}
                </el-tag>
              </div>
              <div class="balance-hint">{{ balanceHint(row) }}</div>
            </div>
          </el-tooltip>
          <div class="balance-time">更新：{{ formatBalanceUpdatedAt(row) }}</div>
        </template>
      </el-table-column>
      <el-table-column label="后台余额同步" min-width="220">
        <template #default="{ row }">
          <div class="sync-state-card">
            <el-tag size="small" :type="balanceSyncStatusType(row)">
              {{ balanceSyncStatusLabel(row) }}
            </el-tag>
            <div class="sync-state-time">{{ formatBalanceSyncAt(row) }}</div>
            <div class="sync-state-hint">{{ balanceSyncHint(row) }}</div>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="110">
        <template #default="{ row }">
          <el-tag :type="statusType(row.health_status)">{{ row.health_status }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="最近登录" width="170">
        <template #default="{ row }">{{ formatTime(row.last_login_at) }}</template>
      </el-table-column>
      <el-table-column label="最近同步" width="170">
        <template #default="{ row }">{{ formatTime(row.last_sync_at) }}</template>
      </el-table-column>
      <el-table-column label="最近错误" min-width="180">
        <template #default="{ row }">
          <el-tooltip :content="fullText(row.last_error)" placement="top" :disabled="!textValue(row.last_error)">
            <span class="error-snippet" :class="{ empty: !textValue(row.last_error) }">
              {{ compactText(row.last_error, 28) }}
            </span>
          </el-tooltip>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="360" fixed="right">
        <template #default="{ row }">
          <el-button link type="info" @click="openEdit(row)">编辑</el-button>
          <el-button
            link
            type="warning"
            :loading="refreshingBalanceId === Number(row.id)"
            @click="onRefreshBalance(Number(row.id))"
          >
            刷新余额
          </el-button>
          <el-button
            link
            type="primary"
            :loading="testingId === Number(row.id)"
            @click="onTestLogin(Number(row.id))"
          >
            测试登录
          </el-button>
          <el-button
            link
            type="success"
            :loading="syncingId === Number(row.id)"
            @click="onSyncNow(Number(row.id))"
          >
            立即同步
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <DataSourceFormDrawer
      :model-value="drawerVisible"
      :initial-value="editingRow"
      @update:model-value="closeDrawer"
      @submit="onSubmit"
    />
  </div>
</template>

<style scoped>
.data-source-page {
  --balance-ink: #0f172a;
  --balance-muted: #64748b;
  --balance-line: rgba(15, 118, 110, 0.14);
  --balance-green: #0f766e;
  --balance-cyan: #0891b2;
  --balance-amber: #d97706;
  --balance-red: #dc2626;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.source-hero {
  display: flex;
  justify-content: space-between;
  gap: 22px;
  padding: 24px;
  border: 1px solid rgba(14, 165, 233, 0.18);
  border-radius: 24px;
  background:
    radial-gradient(circle at 6% 8%, rgba(56, 189, 248, 0.2), transparent 28%),
    radial-gradient(circle at 90% 0%, rgba(20, 184, 166, 0.18), transparent 30%),
    linear-gradient(135deg, #f8fcff, #effcf9);
  box-shadow: 0 22px 56px rgba(15, 76, 92, 0.09);
}

.eyebrow {
  margin: 0 0 8px;
  color: #0284c7;
  font-size: 12px;
  font-weight: 900;
  letter-spacing: 0.18em;
}

.source-hero h2 {
  margin: 0;
  color: var(--balance-ink);
  font-size: 32px;
  letter-spacing: -0.04em;
}

.source-hero p {
  max-width: 780px;
  margin: 10px 0 0;
  color: #486178;
  line-height: 1.7;
}

.balance-dashboard {
  display: grid;
  grid-template-columns: minmax(260px, 1.35fr) repeat(3, minmax(180px, 1fr));
  gap: 12px;
}

.dashboard-card {
  position: relative;
  overflow: hidden;
  min-height: 104px;
  padding: 16px;
  border: 1px solid rgba(148, 163, 184, 0.22);
  border-radius: 18px;
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.9), rgba(248, 250, 252, 0.92)),
    radial-gradient(circle at 100% 0%, rgba(14, 165, 233, 0.12), transparent 36%);
  box-shadow: 0 14px 34px rgba(15, 23, 42, 0.06);
}

.dashboard-card::after {
  position: absolute;
  right: -28px;
  bottom: -30px;
  width: 92px;
  height: 92px;
  border: 1px solid rgba(14, 165, 233, 0.14);
  border-radius: 999px;
  content: "";
}

.dashboard-card--primary {
  border-color: var(--balance-line);
  background:
    radial-gradient(circle at 12% 0%, rgba(20, 184, 166, 0.18), transparent 35%),
    linear-gradient(135deg, #ecfeff, #f8fffb);
}

.dashboard-card--error {
  border-color: rgba(248, 113, 113, 0.18);
}

.dashboard-label {
  display: block;
  margin-bottom: 10px;
  color: var(--balance-muted);
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.08em;
}

.dashboard-card strong {
  display: block;
  overflow: hidden;
  color: var(--balance-ink);
  font-size: 18px;
  line-height: 1.25;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dashboard-card p {
  overflow: hidden;
  margin: 9px 0 0;
  color: var(--balance-muted);
  font-size: 12px;
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dashboard-value {
  display: flex;
  align-items: center;
  gap: 9px;
}

.status-orb {
  width: 10px;
  height: 10px;
  flex: 0 0 auto;
  border-radius: 999px;
  background: #22d3ee;
  box-shadow: 0 0 0 7px rgba(34, 211, 238, 0.08);
}

.status-orb.active {
  background: #f59e0b;
  animation: balance-pulse 1s infinite;
}

.source-actions {
  display: flex;
  min-width: 280px;
  flex-wrap: wrap;
  justify-content: flex-end;
  align-content: center;
  gap: 10px;
}

.live-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  justify-content: flex-end;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 800;
}

.live-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  background: #22d3ee;
  box-shadow: 0 0 0 6px rgba(34, 211, 238, 0.08);
}

.live-pill.active .live-dot,
.balance--refreshing .balance-dot {
  animation: balance-pulse 1s infinite;
}

.source-table {
  overflow: hidden;
  border-radius: 18px;
  box-shadow: 0 18px 44px rgba(2, 8, 23, 0.18);
}

.balance-card {
  position: relative;
  overflow: hidden;
  padding: 10px 12px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  border-radius: 14px;
  background: linear-gradient(180deg, rgba(10, 18, 33, 0.96), rgba(8, 15, 28, 0.94));
}

.balance-card::before {
  position: absolute;
  inset: 0;
  pointer-events: none;
  content: "";
}

.balance--refreshing {
  border-color: rgba(245, 158, 11, 0.28);
  background:
    linear-gradient(90deg, rgba(245, 158, 11, 0), rgba(245, 158, 11, 0.14), rgba(245, 158, 11, 0)) -140px 0 /
      120px 100% no-repeat,
    linear-gradient(180deg, rgba(10, 18, 33, 0.98), rgba(8, 15, 28, 0.95));
  animation: balance-sweep 1.25s linear infinite;
}

.balance--fallback,
.balance--error {
  border-color: rgba(248, 113, 113, 0.22);
  background: linear-gradient(180deg, rgba(10, 18, 33, 0.98), rgba(8, 15, 28, 0.95));
}

.balance--stale {
  border-color: rgba(245, 158, 11, 0.2);
  background: linear-gradient(180deg, rgba(10, 18, 33, 0.98), rgba(8, 15, 28, 0.95));
}

.balance--cached {
  border-color: rgba(14, 165, 233, 0.2);
  background: linear-gradient(180deg, rgba(10, 18, 33, 0.98), rgba(8, 15, 28, 0.95));
}

.balance--realtime {
  border-color: var(--balance-line);
  background: linear-gradient(180deg, rgba(10, 18, 33, 0.98), rgba(8, 15, 28, 0.95));
}

.balance-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}

.balance-cell strong {
  color: var(--balance-green);
  font-size: 18px;
  letter-spacing: -0.02em;
}

.balance-dot {
  width: 8px;
  height: 8px;
  flex: 0 0 auto;
  border-radius: 999px;
  background: #22d3ee;
}

.balance--refreshing .balance-dot {
  background: #f59e0b;
}

.balance--fallback .balance-dot,
.balance--error .balance-dot {
  background: #fb7185;
}

.balance--stale .balance-dot {
  background: #fbbf24;
}

.balance--cached .balance-dot {
  background: #38d8ff;
}

.balance-hint,
.balance-time {
  overflow: hidden;
  margin-top: 3px;
  color: var(--text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.balance-time {
  color: var(--text-secondary);
}

.sync-state-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.sync-state-time,
.sync-state-hint {
  overflow: hidden;
  color: var(--text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sync-state-time {
  color: var(--text-secondary);
}

.error-snippet {
  display: inline-block;
  overflow: hidden;
  max-width: 220px;
  vertical-align: middle;
  color: var(--balance-red);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.error-snippet.empty {
  color: var(--text-secondary);
}

@keyframes balance-pulse {
  0% {
    box-shadow: 0 0 0 0 rgba(245, 158, 11, 0.32);
  }
  100% {
    box-shadow: 0 0 0 10px rgba(245, 158, 11, 0);
  }
}

@keyframes balance-sweep {
  0% {
    background-position: -140px 0, 0 0;
  }
  100% {
    background-position: calc(100% + 140px) 0, 0 0;
  }
}

@media (max-width: 900px) {
  .source-hero {
    flex-direction: column;
  }

  .balance-dashboard {
    grid-template-columns: 1fr;
  }

  .source-actions,
  .live-pill {
    justify-content: flex-start;
  }
}
</style>
