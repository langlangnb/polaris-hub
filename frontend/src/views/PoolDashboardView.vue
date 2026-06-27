<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElMessage } from "element-plus";

import PoolSourceFormDrawer from "../components/PoolSourceFormDrawer.vue";
import {
  createPoolSource,
  formatPoolDispatchWeightSummary,
  getPoolDashboardSummary,
  listPoolSources,
  syncPoolSourceNow,
  testPoolSourceConnection,
  updatePoolSource,
  type PoolDashboardSummary,
  type PoolSource,
  type PoolSourcePayload,
} from "../api/pool";
import { formatDateTimeToShanghai } from "../utils/datetime";

const summary = ref<PoolDashboardSummary>({
  total_sources: 0,
  healthy_sources: 0,
  total_accounts: 0,
  schedulable_accounts: 0,
  warning_accounts: 0,
  circuit_open_accounts: 0,
  manual_disabled_accounts: 0,
});
const sources = ref<PoolSource[]>([]);
const loading = ref(false);
const syncLoadingId = ref<number | null>(null);
const testingId = ref<number | null>(null);
const drawerVisible = ref(false);
const editingRow = ref<PoolSource | null>(null);

const cards = computed(() => [
  { key: "total_sources", label: "号池源总数", value: summary.value.total_sources, tone: "neutral" },
  { key: "healthy_sources", label: "健康号池源", value: summary.value.healthy_sources, tone: "good" },
  { key: "total_accounts", label: "账号总数", value: summary.value.total_accounts, tone: "neutral" },
  { key: "schedulable_accounts", label: "可调度账号", value: summary.value.schedulable_accounts, tone: "good" },
  { key: "warning_accounts", label: "紧张/告警账号", value: summary.value.warning_accounts, tone: "warning" },
  { key: "circuit_open_accounts", label: "自动降权中账号", value: summary.value.circuit_open_accounts, tone: "danger" },
  { key: "manual_disabled_accounts", label: "手动关闭账号", value: summary.value.manual_disabled_accounts, tone: "muted" },
]);

const load = async () => {
  loading.value = true;
  try {
    const [nextSummary, nextSources] = await Promise.all([getPoolDashboardSummary(), listPoolSources()]);
    summary.value = nextSummary;
    sources.value = nextSources;
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "号池总览加载失败");
  } finally {
    loading.value = false;
  }
};

const openCreate = () => {
  editingRow.value = null;
  drawerVisible.value = true;
};

const openEdit = (row: PoolSource) => {
  editingRow.value = { ...row };
  drawerVisible.value = true;
};

const onSubmit = async (payload: PoolSourcePayload) => {
  try {
    if (editingRow.value?.id) {
      await updatePoolSource(Number(editingRow.value.id), payload);
      ElMessage.success("号池源已更新");
    } else {
      await createPoolSource(payload);
      ElMessage.success("号池源已创建");
    }
    drawerVisible.value = false;
    editingRow.value = null;
    await load();
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "保存号池源失败");
  }
};

const onSyncNow = async (id: number) => {
  syncLoadingId.value = id;
  try {
    await syncPoolSourceNow(id);
    ElMessage.success("号池同步已完成");
    await load();
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "号池同步失败");
  } finally {
    syncLoadingId.value = null;
  }
};

const onTestConnection = async (id: number) => {
  testingId.value = id;
  try {
    await testPoolSourceConnection(id);
    ElMessage.success("远端 PostgreSQL 校验通过");
    await load();
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "连接校验失败");
    await load();
  } finally {
    testingId.value = null;
  }
};

const closeDrawer = (value: boolean) => {
  drawerVisible.value = value;
  if (!value) {
    editingRow.value = null;
  }
};

const formatTime = (value: unknown) => formatDateTimeToShanghai(value);
const formatWeightSummary = (row: PoolSource) => formatPoolDispatchWeightSummary(row);

onMounted(load);
</script>

<template>
  <div class="pool-dashboard-page">
    <section class="dashboard-hero">
      <div>
        <p class="eyebrow">POOL CONTROL CENTER</p>
        <h2>号池总览</h2>
        <p class="hero-copy">统一查看号池源健康度、账号规模、自动降权保护状态，以及每个源默认的多维度权重策略。</p>
      </div>
      <div class="hero-actions">
        <el-button :loading="loading" @click="load">刷新</el-button>
        <el-button type="primary" @click="openCreate">新增号池源</el-button>
      </div>
    </section>

    <section class="card-grid">
      <article v-for="card in cards" :key="card.key" class="stat-card" :class="`tone-${card.tone}`">
        <span class="stat-label">{{ card.label }}</span>
        <strong class="stat-value">{{ card.value }}</strong>
      </article>
    </section>

    <section class="source-table-wrap">
      <el-table v-loading="loading" :data="sources" border class="source-table">
        <el-table-column prop="name" label="号池源名称" min-width="180" />
        <el-table-column prop="host" label="Host" min-width="180" />
        <el-table-column prop="dbname" label="数据库" min-width="120" />
        <el-table-column prop="username" label="账号" min-width="120" />
        <el-table-column prop="sslmode" label="SSL" width="90" />
        <el-table-column label="默认权重" min-width="280">
          <template #default="{ row }">
            <div class="weight-overview">
              <strong>{{ formatWeightSummary(row) }}</strong>
              <span>源级默认综合调度策略</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="row.health_status === 'healthy' ? 'success' : 'danger'">
              {{ row.health_status === "healthy" ? "健康" : row.health_status || "异常" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="最近连接" min-width="170">
          <template #default="{ row }">{{ formatTime(row.last_connected_at) }}</template>
        </el-table-column>
        <el-table-column label="最近同步" min-width="170">
          <template #default="{ row }">{{ formatTime(row.last_sync_at) }}</template>
        </el-table-column>
        <el-table-column prop="last_error" label="最近错误" min-width="240" show-overflow-tooltip />
        <el-table-column label="操作" min-width="220" fixed="right">
          <template #default="{ row }">
            <el-button link type="info" @click="openEdit(row)">编辑</el-button>
            <el-button link type="primary" :loading="testingId === Number(row.id)" @click="onTestConnection(Number(row.id))">
              测试连接
            </el-button>
            <el-button link type="success" :loading="syncLoadingId === Number(row.id)" @click="onSyncNow(Number(row.id))">
              立即同步
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <PoolSourceFormDrawer
      :model-value="drawerVisible"
      :initial-value="editingRow"
      @update:model-value="closeDrawer"
      @submit="onSubmit"
    />
  </div>
</template>

<style scoped>
.pool-dashboard-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.dashboard-hero {
  display: flex;
  justify-content: space-between;
  gap: 22px;
  padding: 26px;
  border: 1px solid rgba(8, 145, 178, 0.18);
  border-radius: 26px;
  background:
    radial-gradient(circle at 0% 0%, rgba(34, 211, 238, 0.18), transparent 32%),
    radial-gradient(circle at 100% 0%, rgba(245, 158, 11, 0.16), transparent 30%),
    linear-gradient(135deg, #f8fcff 0%, #eefcf9 50%, #fff7ed 100%);
  box-shadow: 0 22px 56px rgba(15, 76, 92, 0.09);
}

.eyebrow {
  margin: 0 0 8px;
  color: var(--accent-cyan);
  font-size: 12px;
  font-weight: 900;
  letter-spacing: 0.18em;
}

.dashboard-hero h2 {
  margin: 0;
  color: var(--text-primary);
  font-size: 34px;
  letter-spacing: -0.04em;
}

.hero-copy {
  max-width: 720px;
  margin: 10px 0 0;
  color: var(--text-secondary);
  line-height: 1.7;
}

.hero-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.card-grid {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 12px;
}

.stat-card {
  padding: 16px;
  border: 1px solid #dbe8f3;
  border-radius: 20px;
  background: rgba(255, 255, 255, 0.88);
  box-shadow: 0 14px 34px rgba(15, 76, 92, 0.07);
}

.stat-label {
  display: block;
  color: var(--text-secondary);
  font-size: 13px;
}

.stat-value {
  display: block;
  margin-top: 8px;
  color: var(--text-primary);
  font-size: 25px;
  letter-spacing: -0.03em;
}

.tone-good .stat-value {
  color: var(--pool-text-success);
}

.tone-warning .stat-value {
  color: var(--pool-text-warning);
}

.tone-danger .stat-value {
  color: var(--pool-text-danger);
}

.tone-muted .stat-value {
  color: var(--pool-text-subtle);
}

.source-table-wrap {
  overflow: hidden;
  border: 1px solid #d8e6f0;
  border-radius: 24px;
  background: rgba(255, 255, 255, 0.82);
  box-shadow: 0 16px 40px rgba(15, 76, 92, 0.08);
}

.source-table {
  border-radius: 24px;
}

.weight-overview strong,
.weight-overview span {
  display: block;
}

.weight-overview strong {
  color: var(--text-primary);
  font-size: 13px;
}

.weight-overview span {
  margin-top: 4px;
  color: var(--text-secondary);
  font-size: 12px;
}

@media (max-width: 1440px) {
  .card-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

@media (max-width: 920px) {
  .dashboard-hero {
    flex-direction: column;
  }

  .hero-actions {
    justify-content: flex-start;
  }

  .card-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .card-grid {
    grid-template-columns: 1fr;
  }
}
</style>
