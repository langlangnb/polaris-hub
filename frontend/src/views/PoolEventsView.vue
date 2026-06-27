<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElMessage } from "element-plus";

import { listPoolEvents, type PoolDispatchEvent } from "../api/pool";
import { formatDateTimeToShanghai } from "../utils/datetime";

const rows = ref<PoolDispatchEvent[]>([]);
const loading = ref(false);

const load = async () => {
  loading.value = true;
  try {
    rows.value = await listPoolEvents();
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "调度事件加载失败");
  } finally {
    loading.value = false;
  }
};

const formatTime = (value: unknown) => {
  return formatDateTimeToShanghai(value);
};

const statusType = (value: unknown) => {
  return value === "success" ? "success" : value === "failed" ? "danger" : "info";
};

const statusLabel = (value: unknown) => {
  if (value === "success") return "成功";
  if (value === "failed") return "失败";
  return String(value || "-");
};

const eventTypeLabel = (value: unknown) => {
  const mapping: Record<string, string> = {
    auto_circuit: "自动降权",
    auto_recover: "自动回调",
    manual_recover: "手动恢复优先级",
    manual_dispatch_toggle: "手动调度开关",
    manual_rate_multiplier_update: "手动倍率调整",
  };
  return mapping[String(value || "")] || String(value || "-");
};

const compactJson = (value: Record<string, unknown> | null | undefined) => {
  if (!value) return "-";

  const priority = value.priority;
  const basePriority = value.base_priority;
  const penaltyLevel = value.priority_penalty_level;
  const penaltyValue = value.priority_penalty_value;
  const recoverAt = value.priority_recover_at;
  const schedulable = value.schedulable;
  const rateMultiplier = value.rate_multiplier;

  const segments = [
    priority !== undefined ? `当前优先级 ${priority}` : "",
    basePriority !== undefined ? `基准 ${basePriority}` : "",
    penaltyLevel !== undefined ? `层级 ${penaltyLevel}` : "",
    penaltyValue !== undefined ? `降权 +${penaltyValue}` : "",
    rateMultiplier !== undefined ? `倍率 ${rateMultiplier}` : "",
    schedulable !== undefined ? `调度 ${schedulable ? "开启" : "关闭"}` : "",
    recoverAt ? `回调 ${formatTime(recoverAt)}` : "",
  ].filter(Boolean);

  return segments.length ? segments.join(" · ") : JSON.stringify(value);
};

const rowsWithDisplay = computed(() =>
  rows.value.map((row) => ({
    ...row,
    eventTypeLabel: eventTypeLabel(row.event_type),
    statusLabel: statusLabel(row.status),
    beforeDisplay: compactJson(row.before_value_json),
    afterDisplay: compactJson(row.after_value_json),
  })),
);

onMounted(load);
</script>

<template>
  <div class="pool-events-page">
    <div class="page-header with-action">
      <div>
        <h2>调度事件</h2>
        <p>查看手动开关、倍率修改、自动降权和自动回调记录。</p>
      </div>
      <div class="topbar-actions">
        <span class="topbar-pill">事件数 {{ rows.length }}</span>
        <el-button :loading="loading" @click="load">刷新</el-button>
      </div>
    </div>

    <el-table v-loading="loading" :data="rowsWithDisplay" border>
      <el-table-column prop="source_name" label="号池源" min-width="140" />
      <el-table-column prop="account_name" label="账号名" min-width="160" />
      <el-table-column prop="eventTypeLabel" label="事件类型" min-width="160" />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="statusType(row.status)">{{ row.statusLabel }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="actor" label="操作人" min-width="120" />
      <el-table-column prop="reason" label="原因" min-width="220" show-overflow-tooltip />
      <el-table-column label="发生时间" min-width="160">
        <template #default="{ row }">{{ formatTime(row.happened_at) }}</template>
      </el-table-column>
      <el-table-column label="变更前" min-width="180" show-overflow-tooltip>
        <template #default="{ row }">{{ row.beforeDisplay }}</template>
      </el-table-column>
      <el-table-column label="变更后" min-width="180" show-overflow-tooltip>
        <template #default="{ row }">{{ row.afterDisplay }}</template>
      </el-table-column>
    </el-table>
  </div>
</template>

<style scoped>
.pool-events-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.pool-events-page :deep(.el-table) {
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 22px;
  background: linear-gradient(180deg, rgba(8, 15, 28, 0.94), rgba(7, 14, 26, 0.96));
  box-shadow: 0 18px 42px rgba(2, 8, 23, 0.34);
}

.pool-events-page :deep(.el-table__header-wrapper th) {
  color: var(--pool-text-muted-2);
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.pool-events-page :deep(.el-table .cell) {
  color: var(--pool-text-subtle);
}

.pool-events-page .topbar-pill {
  color: var(--pool-text-hero);
}
</style>
