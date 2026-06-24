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

const formatTime = (value: unknown) => {
  return formatDateTimeToShanghai(value);
};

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
  <div>
    <div class="page-header">
      <h2>客户详情</h2>
      <p>{{ customer?.email || "查看客户余额、消费与充值历史" }}</p>
    </div>

    <el-card v-loading="overviewLoading" shadow="never">
      <el-alert
        v-if="overviewError"
        :title="overviewError"
        type="warning"
        :closable="false"
        show-icon
        style="margin-bottom: 16px;"
      >
        <template #default>
          <el-button link type="primary" @click="retryOverview">重新加载概览</el-button>
        </template>
      </el-alert>

      <template v-if="customer">
        <div class="card-grid" style="margin-bottom: 16px;">
          <div class="stat-card">
            <span class="stat-label">健康状态</span>
            <div style="margin-top: 10px;">
              <el-tag :type="balanceHealthType(customer.balance_health)">
                {{ balanceHealthLabel(customer.balance_health) }}
              </el-tag>
            </div>
          </div>
          <div class="stat-card">
            <span class="stat-label">余额</span>
            <div class="stat-value">{{ formatNumber(customer.balance) }}</div>
          </div>
          <div class="stat-card">
            <span class="stat-label">近 3 天均耗</span>
            <div class="stat-value">{{ formatNumber(customer.avg_daily_cost_3d) }}</div>
          </div>
          <div class="stat-card">
            <span class="stat-label">预计剩余天数</span>
            <div class="stat-value">{{ formatNumber(customer.predicted_remain_days, 2) }}</div>
          </div>
        </div>

        <el-descriptions :column="2" border>
          <el-descriptions-item label="总充值">{{ formatNumber(customer.total_recharged) }}</el-descriptions-item>
          <el-descriptions-item label="今日消费">{{ formatNumber(customer.today_actual_cost) }}</el-descriptions-item>
          <el-descriptions-item label="总消费">{{ formatNumber(customer.total_actual_cost) }}</el-descriptions-item>
          <el-descriptions-item label="角色">{{ customer.role || "-" }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ customer.status || "-" }}</el-descriptions-item>
          <el-descriptions-item label="最近使用">{{ formatTime(customer.last_used_at) }}</el-descriptions-item>
          <el-descriptions-item label="最近活跃">{{ formatTime(customer.last_active_at) }}</el-descriptions-item>
          <el-descriptions-item label="允许分组">{{ formatGroups }}</el-descriptions-item>
        </el-descriptions>
      </template>
    </el-card>

    <el-tabs v-model="activeTab" class="detail-tabs">
      <el-tab-pane label="余额快照" name="balances">
        <el-alert
          v-if="tabState.balances.error"
          :title="tabState.balances.error"
          type="warning"
          :closable="false"
          show-icon
          style="margin-bottom: 16px;"
        >
          <template #default>
            <el-button link type="primary" @click="retryTab('balances')">重新加载</el-button>
          </template>
        </el-alert>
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
      </el-tab-pane>

      <el-tab-pane label="消费快照" name="usage">
        <el-alert
          v-if="tabState.usage.error"
          :title="tabState.usage.error"
          type="warning"
          :closable="false"
          show-icon
          style="margin-bottom: 16px;"
        >
          <template #default>
            <el-button link type="primary" @click="retryTab('usage')">重新加载</el-button>
          </template>
        </el-alert>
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
      </el-tab-pane>

      <el-tab-pane label="余额历史" name="history">
        <el-alert
          v-if="tabState.history.error"
          :title="tabState.history.error"
          type="warning"
          :closable="false"
          show-icon
          style="margin-bottom: 16px;"
        >
          <template #default>
            <el-button link type="primary" @click="retryTab('history')">重新加载</el-button>
          </template>
        </el-alert>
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
      </el-tab-pane>
    </el-tabs>
  </div>
</template>
