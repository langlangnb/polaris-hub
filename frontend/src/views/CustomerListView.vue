<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import { useRoute, useRouter } from "vue-router";

import type { CustomerListResponse, CustomerListSummary, CustomerRecord } from "../api/customers";
import { listCustomers, syncCustomersNow } from "../api/customers";
import { formatDateTimeToShanghai } from "../utils/datetime";

const DEFAULT_PAGE = 1;
const DEFAULT_PAGE_SIZE = 100;
const PAGE_SIZE_OPTIONS = [50, 100, 200];

const statusLabelMap: Record<string, string> = {
  active: "active",
  disabled: "disabled",
};

const sortLabelMap: Record<string, string> = {
  balance: "按余额",
  total_recharged: "按总充值",
  today_actual_cost: "按今日消费",
  total_actual_cost: "按总消费",
  avg_daily_cost_3d: "按近 3 天均耗",
  predicted_remain_days: "按预计剩余天数",
  last_used_at: "按最近使用",
};

const router = useRouter();
const route = useRoute();

const filters = reactive({
  keyword: "",
  status: "",
  balanceHealth: "",
  minBalance: undefined as number | undefined,
  minRecharged: undefined as number | undefined,
  sortBy: "balance",
  sortOrder: "desc",
  page: DEFAULT_PAGE,
  pageSize: DEFAULT_PAGE_SIZE,
});

const createEmptySummary = (): CustomerListSummary => ({
  healthy: 0,
  low: 0,
  warning: 0,
  empty: 0,
  active_today: 0,
});

const rows = ref<CustomerRecord[]>([]);
const loading = ref(false);
const syncingCustomers = ref(false);
const errorMessage = ref("");
const pagination = reactive({
  total: 0,
  page: DEFAULT_PAGE,
  pageSize: DEFAULT_PAGE_SIZE,
  totalPages: 0,
});
const summary = ref<CustomerListSummary>(createEmptySummary());
let syncingFromRoute = false;

const parseNumberQuery = (value: unknown) => {
  const numeric = Number(value);
  return Number.isFinite(numeric) && numeric > 0 ? numeric : undefined;
};

const applyRouteQuery = (query: Record<string, unknown>) => {
  syncingFromRoute = true;
  filters.keyword = String(query.keyword ?? "");
  filters.status = String(query.status ?? "");
  filters.balanceHealth = String(query.balance_health ?? "");
  filters.minBalance = parseNumberQuery(query.min_balance);
  filters.minRecharged = parseNumberQuery(query.min_recharged);
  filters.sortBy = String(query.sort_by ?? "balance");
  filters.sortOrder = String(query.sort_order ?? "desc");
  filters.page = parseNumberQuery(query.page) ?? DEFAULT_PAGE;
  filters.pageSize = parseNumberQuery(query.page_size) ?? DEFAULT_PAGE_SIZE;
  syncingFromRoute = false;
};

const buildQuery = () => ({
  keyword: filters.keyword || undefined,
  status: filters.status || undefined,
  balance_health: filters.balanceHealth || undefined,
  min_balance: filters.minBalance,
  min_recharged: filters.minRecharged,
  sort_by: filters.sortBy !== "balance" ? filters.sortBy : undefined,
  sort_order: filters.sortOrder !== "desc" ? filters.sortOrder : undefined,
  page: filters.page !== DEFAULT_PAGE ? String(filters.page) : undefined,
  page_size: filters.pageSize !== DEFAULT_PAGE_SIZE ? String(filters.pageSize) : undefined,
});

const syncQuery = async () => {
  const nextQuery = buildQuery();
  const currentQuery = JSON.stringify(route.query);
  const targetQuery = JSON.stringify(nextQuery);
  if (currentQuery === targetQuery) {
    await load();
    return;
  }
  await router.replace({ path: route.path, query: nextQuery });
};

const load = async () => {
  loading.value = true;
  try {
    const response = await listCustomers({
      keyword: filters.keyword || undefined,
      status: filters.status || undefined,
      balance_health: filters.balanceHealth || undefined,
      min_balance: filters.minBalance,
      min_recharged: filters.minRecharged,
      sort_by: filters.sortBy,
      sort_order: filters.sortOrder,
      page: filters.page,
      page_size: filters.pageSize,
    });
    const data = response as CustomerListResponse;
    rows.value = data.items;
    pagination.total = data.total;
    pagination.page = data.page;
    pagination.pageSize = data.page_size;
    pagination.totalPages = data.total_pages;
    summary.value = data.summary;
    errorMessage.value = "";
  } catch (error: any) {
    rows.value = [];
    pagination.total = 0;
    pagination.totalPages = 0;
    summary.value = createEmptySummary();
    errorMessage.value = error?.response?.data?.detail || error?.message || "客户列表加载失败";
    ElMessage.error(errorMessage.value);
  } finally {
    loading.value = false;
  }
};

const formatNumber = (value: unknown, digits = 3) => {
  if (value === null || value === undefined || value === "") return "-";
  const numeric = Number(value);
  if (Number.isNaN(numeric)) return "-";
  return numeric.toFixed(digits);
};

const formatTime = (value: unknown) => formatDateTimeToShanghai(value);

const balanceHealthLabel = (value: unknown) => {
  const labels: Record<string, string> = {
    healthy: "健康",
    low: "偏低",
    warning: "危险",
    empty: "已空",
  };
  return labels[String(value)] || "-";
};

const balanceHealthType = (value: unknown) => {
  const types: Record<string, string> = {
    healthy: "success",
    low: "warning",
    warning: "danger",
    empty: "danger",
  };
  return types[String(value)] || "info";
};

const statCards = computed(() => [
  {
    key: "healthy",
    label: "健康客户",
    value: summary.value.healthy,
    hint: "近 3 天消耗稳定，余额覆盖安全。",
    tone: "good",
  },
  {
    key: "low",
    label: "余额偏低",
    value: summary.value.low,
    hint: "建议提前检查高消耗客户余额。",
    tone: "warning",
  },
  {
    key: "warning",
    label: "预测不足",
    value: summary.value.warning,
    hint: "按近 3 天平均消耗推测即将耗尽。",
    tone: "danger",
  },
  {
    key: "empty",
    label: "余额归零",
    value: summary.value.empty,
    hint: "当前已经无可用余额，需要立即处理。",
    tone: "critical",
  },
  {
    key: "active_today",
    label: "今日活跃",
    value: summary.value.active_today,
    hint: "今天产生过使用记录的客户数量。",
    tone: "accent",
  },
]);

const activeFilters = computed(() => {
  const entries: string[] = [];
  if (filters.keyword) entries.push(`关键词 ${filters.keyword}`);
  if (filters.status) entries.push(`状态 ${statusLabelMap[filters.status] || filters.status}`);
  if (filters.balanceHealth) entries.push(`健康 ${balanceHealthLabel(filters.balanceHealth)}`);
  if (filters.minBalance !== undefined) entries.push(`余额 ≥ ${filters.minBalance}`);
  if (filters.minRecharged !== undefined) entries.push(`充值 ≥ ${filters.minRecharged}`);
  if (filters.sortBy !== "balance") entries.push(`${sortLabelMap[filters.sortBy] || filters.sortBy}`);
  if (filters.sortOrder !== "desc") entries.push("升序");
  if (filters.pageSize !== DEFAULT_PAGE_SIZE) entries.push(`每页 ${filters.pageSize}`);
  return entries;
});

const activeFilterCount = computed(() => activeFilters.value.length);

const currentPageRange = computed(() => {
  if (!pagination.total) return "0 / 0";
  if (!rows.value.length) return `0 / ${pagination.total}`;
  const start = (pagination.page - 1) * pagination.pageSize + 1;
  const end = Math.min(pagination.total, start + rows.value.length - 1);
  return `${start}-${end} / ${pagination.total}`;
});

const heroMetrics = computed(() => [
  {
    label: "当前命中",
    value: `${pagination.total}`,
    hint: "筛选后客户总数",
  },
  {
    label: "本页记录",
    value: `${rows.value.length}`,
    hint: `分页 ${pagination.page} / ${pagination.totalPages || 1}`,
  },
  {
    label: "筛选激活",
    value: activeFilterCount.value ? `${activeFilterCount.value}` : "无",
    hint: activeFilterCount.value ? "当前存在条件约束" : "当前为默认全量视角",
  },
  {
    label: "排序维度",
    value: sortLabelMap[filters.sortBy] || filters.sortBy,
    hint: filters.sortOrder === "desc" ? "高值优先显示" : "低值优先显示",
  },
]);

const resetToFirstPageAndSync = async () => {
  filters.page = DEFAULT_PAGE;
  await syncQuery();
};

const onSearch = async () => {
  await resetToFirstPageAndSync();
};

const onReset = async () => {
  filters.keyword = "";
  filters.status = "";
  filters.balanceHealth = "";
  filters.minBalance = undefined;
  filters.minRecharged = undefined;
  filters.sortBy = "balance";
  filters.sortOrder = "desc";
  filters.page = DEFAULT_PAGE;
  filters.pageSize = DEFAULT_PAGE_SIZE;
  await syncQuery();
};

const onSyncCustomersNow = async () => {
  syncingCustomers.value = true;
  try {
    const result = await syncCustomersNow();
    ElMessage.success(`客户同步完成：${result.total_customers || 0} 个客户，失败 ${result.failed_count || 0} 个源`);
    await load();
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || error?.message || "客户同步失败");
  } finally {
    syncingCustomers.value = false;
  }
};

const onPageChange = async (page: number) => {
  filters.page = page;
  await syncQuery();
};

const onPageSizeChange = async (pageSize: number) => {
  filters.pageSize = pageSize;
  filters.page = DEFAULT_PAGE;
  await syncQuery();
};

watch(
  () => route.query,
  (query) => {
    if (syncingFromRoute) return;
    applyRouteQuery(query as Record<string, unknown>);
    void load();
  },
  { immediate: true },
);
</script>

<template>
  <div class="customer-list-view">
    <section class="page-header ops-hero customer-hero">
      <div class="ops-hero__main">
        <span class="ops-hero__eyebrow">Customer Ops Matrix</span>
        <div>
          <h2>客户列表</h2>
          <p>用统一控制台视角查看客户余额、消耗、预计可用天数与活跃度，优先锁定高风险客户。</p>
        </div>
        <div class="ops-inline-pills">
          <span class="ops-mini-pill">总客户 {{ pagination.total }}</span>
          <span class="ops-mini-pill">本页 {{ rows.length }}</span>
          <span class="ops-mini-pill">筛选 {{ activeFilterCount || 0 }}</span>
          <span class="ops-mini-pill">区间 {{ currentPageRange }}</span>
        </div>
      </div>

      <div class="ops-hero__aside">
        <div v-for="item in heroMetrics" :key="item.label" class="ops-hero__metric">
          <strong>{{ item.value }}</strong>
          <span>{{ item.label }}</span>
          <small>{{ item.hint }}</small>
        </div>
        <div class="ops-hero__aside-action">
          <span class="topbar-pill">分页 {{ pagination.page }} / {{ pagination.totalPages || 1 }}</span>
          <el-button type="success" :loading="syncingCustomers" @click="onSyncCustomersNow">同步客户</el-button>
        </div>
      </div>
    </section>

    <el-alert
      v-if="errorMessage"
      class="ops-table-alert"
      :title="errorMessage"
      type="warning"
      :closable="false"
      show-icon
    />

    <section class="card-grid ops-kpi-grid customer-summary-grid">
      <div
        v-for="card in statCards"
        :key="card.key"
        :class="['stat-card', 'ops-kpi-card', `tone-${card.tone}`]"
      >
        <span class="stat-label">{{ card.label }}</span>
        <div class="stat-value">{{ card.value }}</div>
        <p class="ops-kpi-card__hint">{{ card.hint }}</p>
      </div>
    </section>

    <section class="panel-card filter-shell">
      <div class="ops-board__head">
        <div class="ops-board__title">
          <h3>客户筛选矩阵</h3>
          <p>支持按余额健康、充值水平、消耗趋势和排序维度快速切换观察窗口。</p>
        </div>
        <div class="ops-board__meta">
          <span class="ops-mini-pill">默认排序 {{ sortLabelMap[filters.sortBy] || filters.sortBy }}</span>
          <span class="ops-mini-pill">{{ filters.sortOrder === "desc" ? "降序" : "升序" }}</span>
        </div>
      </div>

      <div class="toolbar toolbar--embedded">
        <el-input
          v-model="filters.keyword"
          placeholder="搜索邮箱 / 用户名 / 用户 ID"
          clearable
          @keyup.enter="onSearch"
        />
        <el-select v-model="filters.status" clearable placeholder="状态" @change="onSearch">
          <el-option label="active" value="active" />
          <el-option label="disabled" value="disabled" />
        </el-select>
        <el-select v-model="filters.balanceHealth" clearable placeholder="健康状态" @change="onSearch">
          <el-option label="健康" value="healthy" />
          <el-option label="偏低" value="low" />
          <el-option label="危险" value="warning" />
          <el-option label="已空" value="empty" />
        </el-select>
        <el-input-number v-model="filters.minBalance" :min="0" placeholder="最低余额" @change="onSearch" />
        <el-input-number v-model="filters.minRecharged" :min="0" placeholder="最低充值" @change="onSearch" />
        <el-select v-model="filters.sortBy" @change="onSearch">
          <el-option label="按余额" value="balance" />
          <el-option label="按总充值" value="total_recharged" />
          <el-option label="按今日消费" value="today_actual_cost" />
          <el-option label="按总消费" value="total_actual_cost" />
          <el-option label="按近 3 天均耗" value="avg_daily_cost_3d" />
          <el-option label="按预计剩余天数" value="predicted_remain_days" />
          <el-option label="按最近使用" value="last_used_at" />
        </el-select>
        <el-select v-model="filters.sortOrder" @change="onSearch">
          <el-option label="降序" value="desc" />
          <el-option label="升序" value="asc" />
        </el-select>
        <el-button type="primary" :loading="loading" @click="onSearch">筛选</el-button>
        <el-button @click="onReset">重置</el-button>
      </div>

      <div class="filter-chip-row">
        <span v-if="!activeFilters.length" class="filter-chip-row__empty">当前未启用额外筛选，显示默认全量客户池。</span>
        <span v-for="item in activeFilters" :key="item" class="ops-mini-pill">{{ item }}</span>
      </div>
    </section>

    <section class="table-shell ops-board customer-board">
      <div class="ops-board__head">
        <div class="ops-board__title">
          <h3>客户态势视图</h3>
          <p>重点关注“预测不足”和“已空”客户，结合近 3 天均耗与最近使用时间快速判断风险级别。</p>
        </div>
        <div class="ops-board__meta">
          <span class="ops-mini-pill">命中 {{ pagination.total }}</span>
          <span class="ops-mini-pill">页内 {{ rows.length }}</span>
          <span class="ops-mini-pill">区间 {{ currentPageRange }}</span>
        </div>
      </div>

      <div class="table-shell table-shell--flush customer-table-shell">
        <el-table v-loading="loading" :data="rows" border class="customer-table">
          <el-table-column prop="external_user_id" label="用户 ID" width="110" />
          <el-table-column prop="email" label="邮箱" min-width="220" show-overflow-tooltip />
          <el-table-column prop="username" label="用户名" min-width="140" show-overflow-tooltip />
          <el-table-column label="健康状态" width="110">
            <template #default="{ row }">
              <el-tag :type="balanceHealthType(row.balance_health)">
                {{ balanceHealthLabel(row.balance_health) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="余额" width="120">
            <template #default="{ row }">{{ formatNumber(row.balance) }}</template>
          </el-table-column>
          <el-table-column label="总充值" width="120">
            <template #default="{ row }">{{ formatNumber(row.total_recharged) }}</template>
          </el-table-column>
          <el-table-column label="今日消费" width="120">
            <template #default="{ row }">{{ formatNumber(row.today_actual_cost) }}</template>
          </el-table-column>
          <el-table-column label="总消费" width="120">
            <template #default="{ row }">{{ formatNumber(row.total_actual_cost) }}</template>
          </el-table-column>
          <el-table-column label="近 3 天均耗" width="130">
            <template #default="{ row }">{{ formatNumber(row.avg_daily_cost_3d) }}</template>
          </el-table-column>
          <el-table-column label="预计剩余天数" width="130">
            <template #default="{ row }">{{ formatNumber(row.predicted_remain_days, 2) }}</template>
          </el-table-column>
          <el-table-column prop="current_concurrency" label="当前并发" width="100" />
          <el-table-column label="最近使用" min-width="170">
            <template #default="{ row }">{{ formatTime(row.last_used_at) }}</template>
          </el-table-column>
          <el-table-column prop="status" label="状态" width="100" />
          <el-table-column label="操作" width="120" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="router.push(`/customers/${row.id}`)">详情</el-button>
            </template>
          </el-table-column>
          <template #empty>
            <el-empty :description="errorMessage ? '客户列表加载失败' : '暂无匹配客户'" />
          </template>
        </el-table>
      </div>

      <div class="ops-pagination-shell customer-pagination-shell">
        <span class="ops-pagination-shell__meta">当前显示 {{ currentPageRange }}，页大小 {{ pagination.pageSize }}。</span>
        <el-pagination
          background
          layout="total, sizes, prev, pager, next"
          :total="pagination.total"
          :current-page="pagination.page"
          :page-size="pagination.pageSize"
          :page-sizes="PAGE_SIZE_OPTIONS"
          @current-change="onPageChange"
          @size-change="onPageSizeChange"
        />
      </div>
    </section>
  </div>
</template>

<style scoped>
.customer-list-view {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.customer-hero,
.customer-summary-grid,
.customer-board {
  margin: 0;
}

.customer-table-shell {
  border-color: rgba(125, 211, 252, 0.12);
  background: rgba(6, 12, 24, 0.76);
}

.customer-pagination-shell {
  border-top: 1px solid rgba(148, 163, 184, 0.12);
}

.customer-table :deep(.el-table__body td.el-table__cell) {
  vertical-align: top;
}

.customer-table :deep(.el-button.is-link) {
  font-weight: 700;
}
</style>
