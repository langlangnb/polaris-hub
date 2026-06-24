<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { ElMessage } from "element-plus";

import http from "../api/http";

type DashboardOverview = {
  total_customers: number;
  active_alerts: number;
  low_balance_customers: number;
  data_sources_total: number;
  data_sources_error: number;
  pool_sources_total: number;
  pool_accounts_total: number;
  pool_accounts_warning: number;
};

const createDefaultOverview = (): DashboardOverview => ({
  total_customers: 0,
  active_alerts: 0,
  low_balance_customers: 0,
  data_sources_total: 0,
  data_sources_error: 0,
  pool_sources_total: 0,
  pool_accounts_total: 0,
  pool_accounts_warning: 0,
});

const overview = ref<DashboardOverview>(createDefaultOverview());
const loading = ref(false);
const refreshing = ref(false);
const errorMessage = ref("");
const lastUpdatedAt = ref("");
let refreshTimer: number | null = null;

const cards = computed(() => [
  { key: "total_customers", label: "客户总数", value: overview.value.total_customers },
  { key: "active_alerts", label: "活跃告警", value: overview.value.active_alerts },
  { key: "low_balance_customers", label: "低余额客户", value: overview.value.low_balance_customers },
  { key: "data_sources_total", label: "数据源总数", value: overview.value.data_sources_total },
  { key: "data_sources_error", label: "异常数据源", value: overview.value.data_sources_error },
  { key: "pool_sources_total", label: "号池源总数", value: overview.value.pool_sources_total },
  { key: "pool_accounts_total", label: "号池账号总数", value: overview.value.pool_accounts_total },
  { key: "pool_accounts_warning", label: "号池风险账号", value: overview.value.pool_accounts_warning },
]);
const allValuesAreZero = computed(() => cards.value.every((card) => Number(card.value || 0) === 0));
const showEmptyStateHint = computed(
  () => !loading.value && !refreshing.value && !errorMessage.value && allValuesAreZero.value,
);

const formatError = (error: any) => {
  if (error?.code === "ECONNABORTED") {
    return "仪表盘请求超时，请稍后重试";
  }
  if (!error?.response) {
    return "仪表盘接口暂时不可达，请确认后端服务已经启动";
  }
  if (error?.response?.status === 401) {
    return "登录状态已失效，请重新登录";
  }
  return error?.response?.data?.detail || error?.message || "仪表盘加载失败";
};

const loadOverview = async (silent = false) => {
  if (silent) {
    if (loading.value || refreshing.value) return;
    refreshing.value = true;
  } else {
    loading.value = true;
  }

  try {
    const data = (await http.get("/dashboard/overview")).data;
    overview.value = {
      ...createDefaultOverview(),
      ...data,
    };
    errorMessage.value = "";
    lastUpdatedAt.value = new Date().toLocaleString("zh-CN", { hour12: false });
  } catch (error: any) {
    errorMessage.value = formatError(error);
    if (!silent) {
      ElMessage.error(errorMessage.value);
    }
  } finally {
    if (silent) {
      refreshing.value = false;
    } else {
      loading.value = false;
    }
  }
};

const startPolling = () => {
  stopPolling();
  refreshTimer = window.setInterval(() => {
    void loadOverview(true);
  }, 15000);
};

const stopPolling = () => {
  if (refreshTimer !== null) {
    window.clearInterval(refreshTimer);
    refreshTimer = null;
  }
};

onMounted(async () => {
  await loadOverview();
  startPolling();
});

onBeforeUnmount(() => {
  stopPolling();
});
</script>

<template>
  <div>
    <div class="page-header with-action">
      <div>
        <h2>仪表盘</h2>
        <p>查看客户、告警与上游站点的整体状态。</p>
      </div>
      <div style="display: flex; align-items: center; gap: 12px;">
        <span style="font-size: 12px; color: #64748b;">最近更新：{{ lastUpdatedAt || "-" }}</span>
        <el-button :loading="loading || refreshing" @click="loadOverview()">重新加载</el-button>
      </div>
    </div>

    <el-alert
      v-if="errorMessage"
      :title="errorMessage"
      type="warning"
      :closable="false"
      show-icon
      style="margin-bottom: 16px;"
    >
      <template #default>系统里的数据还在，这次是仪表盘接口没有及时返回。</template>
    </el-alert>

    <el-alert
      v-else-if="showEmptyStateHint"
      title="仪表盘暂时返回了全 0 数据"
      type="info"
      :closable="false"
      show-icon
      style="margin-bottom: 16px;"
    >
      <template #default>
        如果客户列表、数据源或倍率页明明有数据，通常是后端进程连到了空数据库。现在后端已经固定读取
        <code>backend/local-dev.db</code>，等后端热重载完成或手动重启一次后就会恢复。
      </template>
    </el-alert>

    <div v-loading="loading" class="card-grid">
      <div v-for="card in cards" :key="card.key" class="stat-card">
        <div class="stat-label">{{ card.label }}</div>
        <div class="stat-value">{{ card.value }}</div>
      </div>
    </div>
  </div>
</template>
