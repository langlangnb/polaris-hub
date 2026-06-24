<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";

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

const formatTime = (value: unknown) => {
  return formatDateTimeToShanghai(value);
};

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

onMounted(load);
</script>

<template>
  <div>
    <div class="page-header">
      <h2>同步日志</h2>
      <p>查看客户同步、倍率同步与失败记录。</p>
    </div>

    <div class="toolbar">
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

    <el-table v-loading="loading" :data="rows" border>
      <el-table-column prop="data_source_id" label="数据源ID" width="100" />
      <el-table-column prop="data_source_name" label="数据源名称" min-width="180" />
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
</template>
