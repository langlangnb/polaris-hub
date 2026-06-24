<script setup lang="ts">
defineProps<{
  modelValue: boolean;
  rows: Array<Record<string, unknown>>;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
}>();

const formatRate = (value: unknown) => {
  const numeric = Number(value ?? 0);
  if (Number.isNaN(numeric)) return "-";
  return numeric.toFixed(3);
};

const formatChange = (row: Record<string, unknown>) => {
  const value = Number(row.rate_change ?? NaN);
  if (!Number.isFinite(value)) return "-";
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${value.toFixed(3)}`;
};

const formatPercent = (row: Record<string, unknown>) => {
  const value = Number(row.rate_change_percent ?? NaN);
  if (!Number.isFinite(value)) return "-";
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${value.toFixed(1)}%`;
};

const formatDirection = (row: Record<string, unknown>) => {
  const direction = String(row.rate_change_direction ?? "");
  if (direction === "up") return "上升";
  if (direction === "down") return "下降";
  if (direction === "relisted") return "重新上架";
  if (direction === "removed") return "已下架";
  if (direction === "status_changed") return "状态变化";
  if (direction === "same") return "不变";
  return "首次";
};
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    title="倍率变化历史"
    size="760px"
    @close="emit('update:modelValue', false)"
  >
    <el-table :data="rows" border>
      <el-table-column prop="group_name" label="分组" min-width="180" />
      <el-table-column label="当前倍率" width="100">
        <template #default="{ row }">
          {{ formatRate(row.rate_multiplier) }}
        </template>
      </el-table-column>
      <el-table-column label="上次倍率" width="100">
        <template #default="{ row }">
          {{ formatRate(row.previous_rate_multiplier) }}
        </template>
      </el-table-column>
      <el-table-column label="变化值" width="100">
        <template #default="{ row }">
          {{ formatChange(row) }}
        </template>
      </el-table-column>
      <el-table-column label="变化比例" width="110">
        <template #default="{ row }">
          {{ formatPercent(row) }}
        </template>
      </el-table-column>
      <el-table-column label="变化类型" width="110">
        <template #default="{ row }">
          {{ formatDirection(row) }}
        </template>
      </el-table-column>
      <el-table-column prop="captured_at" label="时间" min-width="180" />
    </el-table>
  </el-drawer>
</template>
