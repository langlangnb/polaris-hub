<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import { useRoute } from "vue-router";

import type {
  CustomerBalanceHistory,
  CustomerBalanceSnapshot,
  CustomerRecord,
  CustomerUsageSnapshot,
} from "../api/customers";
import {
  getCustomer,
  getCustomerBalanceHistory,
  getCustomerBalanceSnapshots,
  getCustomerUsageSnapshots,
} from "../api/customers";
import { formatDateTimeToShanghai } from "../utils/datetime";

type TabKey = "balances" | "usage" | "history";

const tabLabelMap: Record<TabKey, string> = {
  balances: "余额快照",
  usage: "消费快照",
  history: "余额历史",
};

const route = useRoute();
const activeTab = ref<TabKey>("balances");
const customer = ref<CustomerRecord | null>(null);
const overviewLoading = ref(false);
const overviewError = ref("");
const currentCustomerId = ref<number>(0);

const tabState = reactive({
  balances: {
    rows: [] as CustomerBalanceSnapshot[],
    loading: false,
    loaded: false,
    error: "",
  },
  usage: {
    rows: [] as CustomerUsageSnapshot[],
    loading: false,
    loaded: false,
    error: "",
  },
  history: {
    rows: [] as CustomerBalanceHistory[],
    loading: false,
    loaded: false,
    error: "",
  },
});

const formatNumber = (value: unknown, digits = 3) => {
  if (value === null || value === undefined || value === "") return "-";
  const numeric = Number(value);
  if (Number.isNaN(numeric)) return "-";
  return numeric.toFixed(digits);
};

const formatTime = (value: unknown) => formatDateTimeToShanghai(value);

const formatGroups = computed(() => {
  const value = customer.value?.allowed_groups_json;
  if (!value) return "-";
  if (Array.isArray(value)) return value.join(", ") || "-";
  return JSON.stringify(value);
});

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

const getTabState = (tab: TabKey) => tabState[tab];

const resetTabState = () => {
  (Object.keys(tabState) as TabKey[]).forEach((tab) => {
    tabState[tab].rows = [];
    tabState[tab].loading = false;
    tabState[tab].loaded = false;
    tabState[tab].error = "";
  });
};

const tabLoaders: Record<TabKey, (id: number) => Promise<unknown[]>> = {
  balances: (id) => getCustomerBalanceSnapshots(id),
  usage: (id) => getCustomerUsageSnapshots(id),
  history: (id) => getCustomerBalanceHistory(id),
};

const loadOverview = async (customerId: number) => {
  overviewLoading.value = true;
  overviewError.value = "";
  try {
    customer.value = await getCustomer(customerId);
  } catch (error: any) {
    customer.value = null;
    overviewError.value = error?.response?.data?.detail || error?.message || "客户概览加载失败";
    ElMessage.error(overviewError.value);
  } finally {
    overviewLoading.value = false;
  }
};

const ensureTabLoaded = async (tab: TabKey, force = false) => {
  const state = getTabState(tab);
  if (state.loading) return;
  if (state.loaded && !force) return;
  state.loading = true;
  state.error = "";
  try {
    const rows = await tabLoaders[tab](currentCustomerId.value);
    state.rows = rows as never[];
    state.loaded = true;
  } catch (error: any) {
    state.rows = [];
    state.loaded = false;
    state.error = error?.response?.data?.detail || error?.message || "数据加载失败";
    ElMessage.error(state.error);
  } finally {
    state.loading = false;
  }
};

const initializePage = async (customerId: number) => {
  currentCustomerId.value = customerId;
  activeTab.value = "balances";
  customer.value = null;
  overviewError.value = "";
  resetTabState();
  await Promise.all([loadOverview(customerId), ensureTabLoaded("balances", true)]);
};

const retryOverview = async () => {
  await loadOverview(currentCustomerId.value);
};

const retryTab = async (tab: TabKey) => {
  await ensureTabLoaded(tab, true);
};

const heroMetrics = computed(() => [
  {
    label: "余额健康",
    value: customer.value ? balanceHealthLabel(customer.value.balance_health) : "-",
    hint: "列表与详情共用统一预测规则",
  },
  {
    label: "当前余额",
    value: customer.value ? formatNumber(customer.value.balance) : "-",
    hint: "实时展示本地最新同步快照",
  },
  {
    label: "近 3 天均耗",
    value: customer.value ? formatNumber(customer.value.avg_daily_cost_3d) : "-",
    hint: "用于预测剩余可用天数",
  },
  {
    label: "预计剩余",
    value: customer.value ? `${formatNumber(customer.value.predicted_remain_days, 2)} 天` : "-",
    hint: "均耗为 0 时不会误判预警",
  },
]);

const detailMetaRows = computed(() => [
  { label: "总充值", value: formatNumber(customer.value?.total_recharged) },
  { label: "今日消费", value: formatNumber(customer.value?.today_actual_cost) },
  { label: "总消费", value: formatNumber(customer.value?.total_actual_cost) },
  { label: "角色", value: customer.value?.role || "-" },
  { label: "状态", value: customer.value?.status || "-" },
  { label: "最近使用", value: formatTime(customer.value?.last_used_at) },
  { label: "最近活跃", value: formatTime(customer.value?.last_active_at) },
  { label: "允许分组", value: formatGroups.value },
]);

const tabQuickStats = computed(() => ({
  balances: `${tabState.balances.rows.length} 条`,
  usage: `${tabState.usage.rows.length} 条`,
  history: `${tabState.history.rows.length} 条`,
}));

watch(
  () => route.params.id,
  (value) => {
    const customerId = Number(value);
    if (!customerId) return;
    void initializePage(customerId);
  },
  { immediate: true },
);

watch(activeTab, (tab) => {
  void ensureTabLoaded(tab);
});
</script>

<template>
  <div class="customer-detail-view">
    <section class="page-header ops-hero detail-hero">
      <div class="ops-hero__main">
        <span class="ops-hero__eyebrow">Customer Deep Dive</span>
        <div>
          <h2>客户详情</h2>
          <p>{{ customer?.email || "查看客户余额、消费、充值历史与健康预测" }}</p>
        </div>
        <div class="ops-inline-pills">
          <span class="ops-mini-pill">客户 ID {{ currentCustomerId || "-" }}</span>
          <span class="ops-mini-pill">默认标签 {{ balanceHealthLabel(customer?.balance_health) }}</span>
          <span class="ops-mini-pill">当前标签页 {{ tabLabelMap[activeTab] }}</span>
        </div>
      </div>

      <div class="ops-hero__aside">
        <div v-for="item in heroMetrics" :key="item.label" class="ops-hero__metric">
          <strong>{{ item.value }}</strong>
          <span>{{ item.label }}</span>
          <small>{{ item.hint }}</small>
        </div>
      </div>
    </section>

    <section class="detail-shell">
      <el-card v-loading="overviewLoading" shadow="never" class="panel-card panel-card--accent detail-overview-card">
        <div class="ops-board__head">
          <div class="ops-board__title">
            <h3>客户概览</h3>
            <p>把余额、风险等级、均耗和使用轨迹收敛到一个面板，方便快速判断是否需要人工干预。</p>
          </div>
          <div class="ops-board__meta">
            <span class="ops-mini-pill">上次活跃 {{ formatTime(customer?.last_active_at) }}</span>
          </div>
        </div>

        <el-alert
          v-if="overviewError"
          class="ops-table-alert"
          :title="overviewError"
          type="warning"
          :closable="false"
          show-icon
        >
          <template #default>
            <el-button link type="primary" @click="retryOverview">重新加载概览</el-button>
          </template>
        </el-alert>

        <template v-if="customer">
          <div class="card-grid ops-kpi-grid detail-kpi-grid">
            <div class="stat-card ops-kpi-card tone-accent">
              <span class="stat-label">健康状态</span>
              <div class="detail-health-wrap">
                <el-tag :type="balanceHealthType(customer.balance_health)">
                  {{ balanceHealthLabel(customer.balance_health) }}
                </el-tag>
              </div>
              <p class="ops-kpi-card__hint">采用近 3 天平均消耗预测剩余可用天数。</p>
            </div>
            <div class="stat-card ops-kpi-card tone-good">
              <span class="stat-label">余额</span>
              <div class="stat-value">{{ formatNumber(customer.balance) }}</div>
              <p class="ops-kpi-card__hint">实时以最近同步快照为准。</p>
            </div>
            <div class="stat-card ops-kpi-card tone-warning">
              <span class="stat-label">近 3 天均耗</span>
              <div class="stat-value">{{ formatNumber(customer.avg_daily_cost_3d) }}</div>
              <p class="ops-kpi-card__hint">近 3 天没有使用记录时不进入预警。</p>
            </div>
            <div class="stat-card ops-kpi-card tone-danger">
              <span class="stat-label">预计剩余天数</span>
              <div class="stat-value">{{ formatNumber(customer.predicted_remain_days, 2) }}</div>
              <p class="ops-kpi-card__hint">越接近 0，越需要及时充值或限流。</p>
            </div>
          </div>

          <div class="detail-meta-grid">
            <div class="panel-card panel-card--subtle detail-meta-panel">
              <div class="section-head">
                <h3>核心字段</h3>
                <p>角色、状态、充值与使用时间的主视图。</p>
              </div>
              <div class="detail-meta-list">
                <div v-for="item in detailMetaRows" :key="item.label" class="detail-meta-item">
                  <span>{{ item.label }}</span>
                  <strong>{{ item.value }}</strong>
                </div>
              </div>
            </div>

            <div class="panel-card panel-card--subtle detail-meta-panel">
              <div class="section-head">
                <h3>风险判断</h3>
                <p>帮助快速决定是观察、提醒还是立即介入。</p>
              </div>
              <div class="detail-risk-grid">
                <div class="detail-risk-item">
                  <span>最近使用</span>
                  <strong>{{ formatTime(customer.last_used_at) }}</strong>
                </div>
                <div class="detail-risk-item">
                  <span>状态</span>
                  <strong>{{ customer.status || "-" }}</strong>
                </div>
                <div class="detail-risk-item">
                  <span>允许分组</span>
                  <strong>{{ formatGroups }}</strong>
                </div>
                <div class="detail-risk-item">
                  <span>客户角色</span>
                  <strong>{{ customer.role || "-" }}</strong>
                </div>
              </div>
            </div>
          </div>
        </template>
      </el-card>

      <section class="panel-card detail-tabs-shell">
        <div class="ops-board__head">
          <div class="ops-board__title">
            <h3>时间序列面板</h3>
            <p>按需懒加载余额快照、消费快照与充值历史，避免首屏阻塞。</p>
          </div>
          <div class="ops-board__meta">
            <span class="ops-mini-pill">余额 {{ tabQuickStats.balances }}</span>
            <span class="ops-mini-pill">消费 {{ tabQuickStats.usage }}</span>
            <span class="ops-mini-pill">历史 {{ tabQuickStats.history }}</span>
          </div>
        </div>

        <el-tabs v-model="activeTab" class="detail-tabs">
          <el-tab-pane label="余额快照" name="balances">
            <div class="detail-tab-panel">
              <el-alert
                v-if="tabState.balances.error"
                class="ops-table-alert"
                :title="tabState.balances.error"
                type="warning"
                :closable="false"
                show-icon
              >
                <template #default>
                  <el-button link type="primary" @click="retryTab('balances')">重新加载</el-button>
                </template>
              </el-alert>
              <div class="table-shell table-shell--flush">
                <el-table v-loading="tabState.balances.loading" :data="tabState.balances.rows" border>
                  <el-table-column label="余额">
                    <template #default="{ row }">{{ formatNumber(row.balance) }}</template>
                  </el-table-column>
                  <el-table-column label="总充值">
                    <template #default="{ row }">{{ formatNumber(row.total_recharged) }}</template>
                  </el-table-column>
                  <el-table-column label="采集时间">
                    <template #default="{ row }">{{ formatTime(row.captured_at) }}</template>
                  </el-table-column>
                  <template #empty>
                    <el-empty :description="tabState.balances.loading ? '正在加载余额快照' : '暂无余额快照'" />
                  </template>
                </el-table>
              </div>
            </div>
          </el-tab-pane>

          <el-tab-pane label="消费快照" name="usage">
            <div class="detail-tab-panel">
              <el-alert
                v-if="tabState.usage.error"
                class="ops-table-alert"
                :title="tabState.usage.error"
                type="warning"
                :closable="false"
                show-icon
              >
                <template #default>
                  <el-button link type="primary" @click="retryTab('usage')">重新加载</el-button>
                </template>
              </el-alert>
              <div class="table-shell table-shell--flush">
                <el-table v-loading="tabState.usage.loading" :data="tabState.usage.rows" border>
                  <el-table-column label="今日消费">
                    <template #default="{ row }">{{ formatNumber(row.today_actual_cost) }}</template>
                  </el-table-column>
                  <el-table-column label="总消费">
                    <template #default="{ row }">{{ formatNumber(row.total_actual_cost) }}</template>
                  </el-table-column>
                  <el-table-column label="采集时间">
                    <template #default="{ row }">{{ formatTime(row.captured_at) }}</template>
                  </el-table-column>
                  <template #empty>
                    <el-empty :description="tabState.usage.loading ? '正在加载消费快照' : '暂无消费快照'" />
                  </template>
                </el-table>
              </div>
            </div>
          </el-tab-pane>

          <el-tab-pane label="余额历史" name="history">
            <div class="detail-tab-panel">
              <el-alert
                v-if="tabState.history.error"
                class="ops-table-alert"
                :title="tabState.history.error"
                type="warning"
                :closable="false"
                show-icon
              >
                <template #default>
                  <el-button link type="primary" @click="retryTab('history')">重新加载</el-button>
                </template>
              </el-alert>
              <div class="table-shell table-shell--flush">
                <el-table v-loading="tabState.history.loading" :data="tabState.history.rows" border>
                  <el-table-column prop="code" label="充值码" min-width="140" />
                  <el-table-column prop="type" label="类型" width="100" />
                  <el-table-column label="金额" width="120">
                    <template #default="{ row }">{{ formatNumber(row.value) }}</template>
                  </el-table-column>
                  <el-table-column prop="status" label="状态" width="100" />
                  <el-table-column label="使用时间" min-width="170">
                    <template #default="{ row }">{{ formatTime(row.used_at) }}</template>
                  </el-table-column>
                  <el-table-column label="同步时间" min-width="170">
                    <template #default="{ row }">{{ formatTime(row.captured_at) }}</template>
                  </el-table-column>
                  <template #empty>
                    <el-empty :description="tabState.history.loading ? '正在加载余额历史' : '暂无余额历史'" />
                  </template>
                </el-table>
              </div>
            </div>
          </el-tab-pane>
        </el-tabs>
      </section>
    </section>
  </div>
</template>

<style scoped>
.customer-detail-view {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.detail-shell {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.detail-overview-card,
.detail-tabs-shell {
  padding: 20px;
}

.detail-kpi-grid {
  margin-top: 14px;
}

.detail-health-wrap {
  margin-top: 10px;
}

.detail-meta-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(0, 0.8fr);
  gap: 16px;
  margin-top: 18px;
}

.detail-meta-panel {
  padding: 18px;
}

.detail-meta-list,
.detail-risk-grid {
  display: grid;
  gap: 10px;
  margin-top: 14px;
}

.detail-meta-item,
.detail-risk-item {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  padding: 12px 14px;
  border: 1px solid rgba(148, 163, 184, 0.1);
  border-radius: 14px;
  background: rgba(8, 15, 28, 0.52);
}

.detail-meta-item span,
.detail-risk-item span {
  color: var(--ops-text-subtle);
  font-size: 13px;
}

.detail-meta-item strong,
.detail-risk-item strong {
  max-width: 70%;
  color: var(--ops-text-hero);
  text-align: right;
  line-height: 1.45;
}

.detail-tab-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

@media (max-width: 960px) {
  .detail-meta-grid {
    grid-template-columns: 1fr;
  }

  .detail-meta-item,
  .detail-risk-item {
    flex-direction: column;
  }

  .detail-meta-item strong,
  .detail-risk-item strong {
    max-width: 100%;
    text-align: left;
  }
}
</style>
