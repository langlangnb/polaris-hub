<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";

import { listSyncLogs } from "../api/syncLogs";
import { formatDateTimeToShanghai } from "../utils/datetime";

const filters = reactive({
  keyword: "",
  status: "",
  syncType: "",
});
const rows = ref<Array<Record<string, unknown>>>([]);
const loading = ref(false);

const load = async () => {
  loading.value = true;
  try {
    rows.value = await listSyncLogs({
      keyword: filters.keyword || undefined,
      status: filters.status || undefined,
      sync_type: filters.syncType || undefined,
    });
  } finally {
    loading.value = false;
  }
};

const formatTime = (value: unknown) => formatDateTimeToShanghai(value);

const formatDuration = (value: unknown) => {
  const numeric = Number(value ?? 0);
  if (!Number.isFinite(numeric) || numeric <= 0) return "-";
  return `${numeric.toFixed(2)}s`;
};

const statusType = (value: unknown) => {
  const mapping: Record<string, string> = {
    running: "warning",
    success: "success",
    failed: "danger",
  };
  return mapping[String(value)] || "info";
};

const summaryCards = computed(() => {
  const running = rows.value.filter((row) => row.status === "running").length;
  const success = rows.value.filter((row) => row.status === "success").length;
  const failed = rows.value.filter((row) => row.status === "failed").length;
  const groupRates = rows.value.filter((row) => row.sync_type === "group_rates").length;
  const customers = rows.value.filter((row) => row.sync_type === "customers").length;

  return [
    {
      key: "all",
      label: "总记录",
      value: rows.value.length,
      hint: "当前筛选结果中的全部同步日志",
      tone: "accent",
    },
    {
      key: "running",
      label: "运行中",
      value: running,
      hint: "仍在执行或未写入结束时间",
      tone: "warning",
    },
    {
      key: "success",
      label: "成功",
      value: success,
      hint: "最近同步链路正常结束",
      tone: "good",
    },
    {
      key: "failed",
      label: "失败",
      value: failed,
      hint: "建议优先检查最近错误摘要",
      tone: "danger",
    },
    {
      key: "customers",
      label: "客户同步",
      value: customers,
      hint: "客户、余额、消费相关同步条目",
      tone: "subtle",
    },
    {
      key: "group_rates",
      label: "倍率同步",
      value: groupRates,
      hint: "上游分组倍率相关同步条目",
      tone: "accent",
    },
  ];
});

const activeFilters = computed(() => {
  const entries: string[] = [];
  if (filters.keyword) entries.push(`关键词 ${filters.keyword}`);
  if (filters.status) entries.push(`状态 ${filters.status}`);
  if (filters.syncType) entries.push(`类型 ${filters.syncType}`);
  return entries;
});

onMounted(load);
</script>

<template>
  <div class="sync-log-page">
    <section class="page-header ops-hero sync-hero">
      <div class="ops-hero__main">
        <span class="ops-hero__eyebrow">Sync Telemetry Console</span>
        <div>
          <h2>同步日志</h2>
          <p>统一回看客户同步、倍率同步与失败记录，快速定位超时、鉴权失效和接口异常。</p>
        </div>
        <div class="ops-inline-pills">
          <span class="ops-mini-pill">当前结果 {{ rows.length }}</span>
          <span class="ops-mini-pill">筛选 {{ activeFilters.length || 0 }}</span>
          <span class="ops-mini-pill">含失败 {{ summaryCards[3]?.value || 0 }}</span>
        </div>
      </div>
      <div class="ops-hero__aside">
        <div class="ops-hero__metric">
          <strong>{{ rows.length }}</strong>
          <span>当前命中</span>
          <small>筛选后的同步日志总数</small>
        </div>
        <div class="ops-hero__metric">
          <strong>{{ summaryCards[3]?.value || 0 }}</strong>
          <span>失败数</span>
          <small>建议优先复查近一轮失败链路</small>
        </div>
      </div>
    </section>

    <section class="card-grid ops-kpi-grid sync-summary-grid">
      <div
        v-for="card in summaryCards"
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
          <h3>筛选与检索</h3>
          <p>按状态、同步类型和错误关键词快速切换排障视角。</p>
        </div>
        <div class="ops-board__meta">
          <span class="ops-mini-pill" v-if="activeFilters.length">已启用 {{ activeFilters.length }} 个条件</span>
          <span class="ops-mini-pill" v-else>当前为默认全量视角</span>
        </div>
      </div>

      <div class="toolbar toolbar--embedded">
        <el-input v-model="filters.keyword" placeholder="搜索数据源 / 错误信息 / 类型" clearable />
        <el-select v-model="filters.status" placeholder="状态" clearable>
          <el-option label="running" value="running" />
          <el-option label="success" value="success" />
          <el-option label="failed" value="failed" />
        </el-select>
        <el-select v-model="filters.syncType" placeholder="同步类型" clearable>
          <el-option label="customers" value="customers" />
          <el-option label="group_rates" value="group_rates" />
        </el-select>
        <el-button type="primary" :loading="loading" @click="load">筛选</el-button>
      </div>

      <div class="filter-chip-row">
        <span v-if="!activeFilters.length" class="filter-chip-row__empty">暂无附加条件，展示全部同步日志。</span>
        <span v-for="item in activeFilters" :key="item" class="ops-mini-pill">{{ item }}</span>
      </div>
    </section>

    <section class="table-shell ops-board sync-log-board">
      <div class="ops-board__head">
        <div class="ops-board__title">
          <h3>同步事件流</h3>
          <p>集中查看每次同步的开始、结束、耗时与错误摘要，便于判断是网络问题、站点异常还是登录态失效。</p>
        </div>
        <div class="ops-board__meta">
          <span class="ops-mini-pill">总计 {{ rows.length }}</span>
          <span class="ops-mini-pill">执行中 {{ summaryCards[1]?.value || 0 }}</span>
          <span class="ops-mini-pill">成功 {{ summaryCards[2]?.value || 0 }}</span>
        </div>
      </div>

      <div class="table-shell table-shell--flush">
        <el-table v-loading="loading" :data="rows" border>
          <el-table-column prop="data_source_id" label="数据源 ID" width="110" />
          <el-table-column prop="data_source_name" label="数据源名称" min-width="180" show-overflow-tooltip />
          <el-table-column prop="sync_type" label="类型" width="120" />
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag :type="statusType(row.status)">{{ row.status }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="耗时" width="100">
            <template #default="{ row }">{{ formatDuration(row.duration_seconds) }}</template>
          </el-table-column>
          <el-table-column label="开始时间" min-width="180">
            <template #default="{ row }">{{ formatTime(row.started_at) }}</template>
          </el-table-column>
          <el-table-column label="结束时间" min-width="180">
            <template #default="{ row }">{{ formatTime(row.finished_at) }}</template>
          </el-table-column>
          <el-table-column prop="error_message" label="错误信息" min-width="260" show-overflow-tooltip />
          <el-table-column label="返回摘要" min-width="220" show-overflow-tooltip>
            <template #default="{ row }">
              {{ row.response_meta_json ? JSON.stringify(row.response_meta_json) : "-" }}
            </template>
          </el-table-column>
        </el-table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.sync-log-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.sync-log-board {
  margin: 0;
}
</style>
