<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";

import {
  applyPoolRateBinding,
  createPoolRateBinding,
  deletePoolRateBinding,
  listPoolAccounts,
  listPoolRateBindings,
  updatePoolRateBinding,
  listPoolSources,
  recoverPoolAccount,
  refreshPoolMetricsNow,
  syncPoolSourceNow,
  togglePoolAccountDispatch,
  updatePoolAccountRateMultiplier,
  type PoolRateBinding,
  type PoolRateBindingPayload,
  type PoolAccountListResponse,
  type PoolAccountRow,
  type PoolAccountSummary,
  type PoolSource,
} from "../api/pool";
import { listCurrentGroupRates } from "../api/groupRates";
import { formatDateTimeToShanghai } from "../utils/datetime";
import { derivePoolDispatchMeta } from "../utils/poolDispatch";

type CurrentGroupRateRow = {
  id: number;
  data_source_id: number;
  data_source_name?: string | null;
  group_external_id?: string | null;
  group_name: string;
  group_desc?: string | null;
  platform_name?: string | null;
  rate_multiplier: number;
  status?: string | null;
  captured_at: string;
  previous_rate_multiplier?: number | null;
  rate_change?: number | null;
  rate_change_percent?: number | null;
  rate_change_direction?: string | null;
};

type CurrentGroupRateResponse =
  | CurrentGroupRateRow[]
  | {
      items?: CurrentGroupRateRow[];
    };

type DisplayPoolAccountRow = PoolAccountRow &
  ReturnType<typeof derivePoolDispatchMeta> & {
    binding?: PoolRateBinding | null;
  };

const LOCAL_SORT_FIELDS = new Set(["dispatch_weight", "dispatch_score"]);

const filters = reactive({
  keyword: "",
  sourceId: undefined as number | undefined,
  platform: "",
  capacityStatus: "",
  schedulable: "" as "" | "true" | "false",
  group: "",
  hasError: false,
  slowOnly: false,
  sortBy: "avg_first_token_ms_10",
  sortOrder: "desc",
  page: 1,
  pageSize: 50,
});

const rows = ref<PoolAccountRow[]>([]);
const sources = ref<PoolSource[]>([]);
const bindings = ref<PoolRateBinding[]>([]);
const currentGroupRates = ref<CurrentGroupRateRow[]>([]);
const loading = ref(false);
const bindingContextLoading = ref(false);
const actionLoadingId = ref<number | null>(null);
const lastUpdatedAt = ref("");
const pagination = reactive({ total: 0 });
const serverSummary = ref<PoolAccountSummary | null>(null);
const bindingSearch = ref("");
const bindingDialogVisible = ref(false);
const bindingSubmitting = ref(false);
const bindingActionLoadingId = ref<number | null>(null);
const bindingMode = ref<"create" | "edit">("create");
const bindingEditingId = ref<number | null>(null);
const bindingTargetAccountId = ref<number | null>(null);
const bindingTargetSourceId = ref<number | null>(null);
const bindingUpstreamSourceId = ref<number | null>(null);
const bindingUpstreamGroupKey = ref("");
const bindingFactor = ref(1);
const bindingEnabled = ref(true);
const bindingContextError = ref("");

const sourceMap = computed(() => new Map(sources.value.map((source) => [Number(source.id), source])));
const bindingMap = computed(
  () => new Map(bindings.value.map((binding) => [Number(binding.pool_account_snapshot_id), binding])),
);

const errorMessage = (error: any, fallback: string) => error?.response?.data?.detail || error?.message || fallback;

const normalizeGroupRates = (payload: unknown): CurrentGroupRateRow[] => {
  if (Array.isArray(payload)) {
    return payload as CurrentGroupRateRow[];
  }
  if (payload && typeof payload === "object") {
    const record = payload as CurrentGroupRateResponse;
    return Array.isArray(record.items) ? record.items : [];
  }
  return [];
};

const groupRateKey = (row: CurrentGroupRateRow) => String(row.group_external_id || row.group_name || "").trim();

const upstreamSourceOptions = computed(() => {
  const seen = new Map<number, { id: number; name: string; group_count: number }>();
  currentGroupRates.value.forEach((row) => {
    const id = Number(row.data_source_id);
    const existing = seen.get(id);
    if (existing) {
      existing.group_count += 1;
      if (!existing.name && row.data_source_name) {
        existing.name = row.data_source_name;
      }
      return;
    }
    seen.set(id, {
      id,
      name: String(row.data_source_name || `源 ${row.data_source_id}`),
      group_count: 1,
    });
  });
  return [...seen.values()].sort((left, right) => left.name.localeCompare(right.name, "zh-CN"));
});

const bindingGroupOptions = computed(() => {
  const sourceId = bindingUpstreamSourceId.value;
  return currentGroupRates.value
    .filter((row) => (sourceId ? Number(row.data_source_id) === Number(sourceId) : true))
    .map((row) => ({
      value: groupRateKey(row),
      label: `${row.group_name}${row.group_external_id ? ` · ${row.group_external_id}` : ""}`,
      row,
    }))
    .sort((left, right) => {
      const leftRate = Number(left.row.rate_multiplier || 0);
      const rightRate = Number(right.row.rate_multiplier || 0);
      if (leftRate !== rightRate) return rightRate - leftRate;
      return left.label.localeCompare(right.label, "zh-CN");
    });
});

const selectedGroupRate = computed(() => {
  const sourceId = bindingUpstreamSourceId.value;
  const groupKey = bindingUpstreamGroupKey.value;
  if (!sourceId || !groupKey) return null;
  return (
    currentGroupRates.value.find(
      (row) => Number(row.data_source_id) === Number(sourceId) && groupRateKey(row) === groupKey,
    ) || null
  );
});

const bindingTargetAccount = computed(() => {
  const accountId = bindingTargetAccountId.value;
  if (!accountId) return null;
  return rows.value.find((row) => Number(row.id) === Number(accountId)) || null;
});

const bindingTargetBinding = computed(() => {
  const accountId = bindingTargetAccountId.value;
  if (!accountId) return null;
  return bindings.value.find((binding) => Number(binding.pool_account_snapshot_id) === Number(accountId)) || null;
});

const bindingTargetRatePreview = computed(() => {
  const selected = selectedGroupRate.value;
  if (!selected) return null;
  return Number(selected.rate_multiplier || 0) * Number(bindingFactor.value || 1);
});

const bindingSummary = computed(() => ({
  total: bindings.value.length,
  enabled: bindings.value.filter((binding) => binding.is_enabled).length,
  disabled: bindings.value.filter((binding) => !binding.is_enabled).length,
  failed: bindings.value.filter((binding) => Boolean(binding.last_error)).length,
  upstream_sources: upstreamSourceOptions.value.length,
}));

const bindingDialogTitle = computed(() => (bindingMode.value === "edit" ? "编辑倍率绑定" : "新建倍率绑定"));

const bindingRows = computed(() => {
  const keyword = bindingSearch.value.trim().toLowerCase();
  if (!keyword) return bindings.value;
  return bindings.value.filter((binding) => {
    const parts = [
      binding.upstream_source_name,
      binding.upstream_group_name,
      binding.upstream_group_external_id,
      binding.pool_source_name,
      binding.pool_account_name,
      binding.last_error,
    ]
      .filter(Boolean)
      .map((value) => String(value).toLowerCase());
    return parts.some((part) => part.includes(keyword));
  });
});

const displayRows = computed<DisplayPoolAccountRow[]>(() => {
  const nextRows = rows.value.map((row) => ({
    ...row,
    ...derivePoolDispatchMeta(row, sourceMap.value.get(Number(row.pool_db_source_id)) || null),
    binding: bindingMap.value.get(Number(row.id)) || null,
  }));

  if (!LOCAL_SORT_FIELDS.has(filters.sortBy)) {
    return nextRows;
  }

  const factor = filters.sortOrder === "asc" ? 1 : -1;
  const getValue = (row: DisplayPoolAccountRow) =>
    filters.sortBy === "dispatch_score" ? row.effective_dispatch_score : row.effective_dispatch_weight;

  return [...nextRows].sort((left, right) => {
    const leftValue = Number(getValue(left));
    const rightValue = Number(getValue(right));
    const leftComparable = Number.isFinite(leftValue) ? leftValue : -Infinity;
    const rightComparable = Number.isFinite(rightValue) ? rightValue : -Infinity;

    if (leftComparable !== rightComparable) {
      return (leftComparable - rightComparable) * factor;
    }
    return (Number(left.id) - Number(right.id)) * -1;
  });
});

const localSummary = computed(() => {
  const avgValues = displayRows.value
    .map((row) => Number(row.avg_first_token_ms_10))
    .filter((value) => Number.isFinite(value));
  const eligibleRows = displayRows.value.filter((row) => row.effective_dispatch_eligible);
  const weightValues = eligibleRows
    .map((row) => Number(row.effective_dispatch_weight))
    .filter((value) => Number.isFinite(value));

  return {
    total: pagination.total || displayRows.value.length,
    schedulable: displayRows.value.filter((row) => row.schedulable).length,
    warning: displayRows.value.filter((row) => ["warning", "tight"].includes(String(row.capacity_status))).length,
    circuit_open: displayRows.value.filter((row) => row.capacity_status === "circuit_open").length,
    manual_disabled: displayRows.value.filter(
      (row) => row.capacity_status === "manual_disabled" || !row.schedulable,
    ).length,
    avg_first_token_ms: avgValues.length ? avgValues.reduce((sum, value) => sum + value, 0) / avgValues.length : null,
    slow_accounts: displayRows.value.filter((row) => Number(row.slow_over_20s_count_10 || 0) > 0).length,
    eligible_accounts: eligibleRows.length,
    avg_dispatch_weight: weightValues.length
      ? weightValues.reduce((sum, value) => sum + value, 0) / weightValues.length
      : null,
  };
});

const summary = computed(() => serverSummary.value || localSummary.value);
const activeSourceName = computed(() => {
  if (!filters.sourceId) return "全部号池源";
  const source = sources.value.find((item) => Number(item.id) === filters.sourceId);
  return source ? String(source.name) : `源 ${filters.sourceId}`;
});

const statCards = computed(() => [
  { label: "账号总数", value: summary.value.total, hint: activeSourceName.value, tone: "neutral" },
  { label: "可调度", value: summary.value.schedulable, hint: "当前允许进入调度池", tone: "good" },
  {
    label: "可入池",
    value: localSummary.value.eligible_accounts,
    hint: "综合权重允许参与分流",
    tone: "good",
  },
  {
    label: "倍率绑定",
    value: bindingSummary.value.total,
    hint: `${bindingSummary.value.enabled} 启用 / ${bindingSummary.value.disabled} 停用`,
    tone: "neutral",
  },
  { label: "告警/紧张", value: summary.value.warning, hint: "慢首 Token 或容量紧张", tone: "warning" },
  { label: "自动降权中", value: summary.value.circuit_open, hint: "仍可分流，但优先级已被拉低", tone: "danger" },
  {
    label: "综合均权",
    value:
      localSummary.value.avg_dispatch_weight === null || localSummary.value.avg_dispatch_weight === undefined
        ? "-"
        : formatNumber(localSummary.value.avg_dispatch_weight, 3),
    hint: "只统计当前可入池账号",
    tone: "weight",
  },
  {
    label: "平均首 Token",
    value:
      summary.value.avg_first_token_ms === null || summary.value.avg_first_token_ms === undefined
        ? "-"
        : `${formatNumber(summary.value.avg_first_token_ms, 0)}ms`,
    hint: `${summary.value.slow_accounts} 个慢账号`,
    tone: "speed",
  },
]);

const load = async () => {
  loading.value = true;
  try {
    const [accountResult, sourceResult, bindingResult, groupRateResult] = await Promise.allSettled([
      listPoolAccounts({
        keyword: filters.keyword || undefined,
        source_id: filters.sourceId,
        platform: filters.platform || undefined,
        capacity_status: filters.capacityStatus || undefined,
        schedulable: filters.schedulable === "" ? undefined : filters.schedulable === "true",
        group: filters.group || undefined,
        has_error: filters.hasError || undefined,
        slow_only: filters.slowOnly || undefined,
        sort_by: filters.sortBy,
        sort_order: filters.sortOrder,
        page: filters.page,
        page_size: filters.pageSize,
      }) as Promise<PoolAccountListResponse>,
      listPoolSources(),
      listPoolRateBindings(),
      listCurrentGroupRates(),
    ]);

    if (accountResult.status === "rejected") {
      throw accountResult.reason;
    }

    const accountData = accountResult.value;
    rows.value = accountData.items || [];
    pagination.total = accountData.total || 0;
    serverSummary.value = accountData.summary || null;

    if (sourceResult.status === "fulfilled") {
      sources.value = sourceResult.value;
    }
    if (bindingResult.status === "fulfilled") {
      bindings.value = bindingResult.value;
    }
    if (groupRateResult.status === "fulfilled") {
      currentGroupRates.value = normalizeGroupRates(groupRateResult.value);
      bindingContextError.value = "";
    } else {
      bindingContextError.value = errorMessage(groupRateResult.reason, "上游倍率上下文加载失败");
    }

    lastUpdatedAt.value = new Date().toLocaleString("zh-CN", { hour12: false });
    if (sourceResult.status === "rejected") {
      ElMessage.warning(errorMessage(sourceResult.reason, "号池来源加载失败"));
    }
    if (bindingResult.status === "rejected") {
      ElMessage.warning(errorMessage(bindingResult.reason, "倍率绑定列表加载失败"));
    }
  } catch (error: any) {
    ElMessage.error(errorMessage(error, "号池账号列表加载失败"));
  } finally {
    loading.value = false;
  }
};

const onSearch = async () => {
  filters.page = 1;
  await load();
};

const resetFilters = async () => {
  filters.keyword = "";
  filters.sourceId = undefined;
  filters.platform = "";
  filters.capacityStatus = "";
  filters.schedulable = "";
  filters.group = "";
  filters.hasError = false;
  filters.slowOnly = false;
  filters.sortBy = "avg_first_token_ms_10";
  filters.sortOrder = "desc";
  filters.page = 1;
  await load();
};

const formatNumber = (value: unknown, digits = 3) => {
  if (value === null || value === undefined || value === "") return "-";
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "-";
  return numeric.toFixed(digits);
};

const formatTime = (value: unknown) => formatDateTimeToShanghai(value);

const bindingStatusTagType = (binding: PoolRateBinding): "success" | "warning" | "danger" | "info" => {
  if (binding.last_error) return "danger";
  if (!binding.is_enabled) return "info";
  return "success";
};

const bindingStatusLabel = (binding: PoolRateBinding) => {
  if (binding.last_error) return "失败";
  if (!binding.is_enabled) return "已停用";
  return "已启用";
};

const statusType = (status: string) => {
  const mapping: Record<string, "success" | "warning" | "danger" | "info"> = {
    healthy: "success",
    tight: "warning",
    warning: "danger",
    circuit_open: "danger",
    manual_disabled: "info",
    expired: "danger",
    overloaded: "warning",
    rate_limited: "warning",
  };
  return mapping[status] || "info";
};

const statusLabel = (status: string) => {
  const mapping: Record<string, string> = {
    healthy: "充足",
    tight: "紧张",
    warning: "告警",
    circuit_open: "自动降权中",
    manual_disabled: "手动关闭",
    expired: "已过期",
    overloaded: "过载中",
    rate_limited: "限流中",
  };
  return mapping[status] || status || "-";
};

const rowTone = (row: DisplayPoolAccountRow) => {
  const status = String(row.capacity_status || "");
  if (!row.effective_dispatch_eligible && !row.is_priority_degraded) return "blocked";
  if (row.is_priority_degraded) return "degraded";
  if (status === "circuit_open" || status === "expired") return "danger";
  if (status === "warning") return "warning";
  if (status === "tight" || status === "overloaded" || status === "rate_limited") return "tight";
  if (!row.schedulable || status === "manual_disabled") return "muted";
  return "healthy";
};

const dispatchTagType = (row: DisplayPoolAccountRow): "success" | "warning" | "danger" | "info" => {
  if (row.is_priority_degraded) return "warning";
  if (!row.effective_dispatch_eligible) return "danger";
  if (row.effective_dispatch_weight >= 0.8) return "success";
  if (row.effective_dispatch_weight >= 0.45) return "warning";
  return "info";
};

const dispatchTagLabel = (row: DisplayPoolAccountRow) => {
  if (row.is_priority_degraded) return "自动降权中";
  if (!row.effective_dispatch_eligible) return "暂不可入池";
  if (row.effective_dispatch_weight >= 0.8) return "高优入池";
  if (row.effective_dispatch_weight >= 0.45) return "平衡入池";
  return "低频观察";
};

const onToggleDispatch = async (row: DisplayPoolAccountRow) => {
  actionLoadingId.value = Number(row.id);
  try {
    await togglePoolAccountDispatch(Number(row.id), {
      schedulable: !row.schedulable,
      reason: row.schedulable ? "管理员手动关闭调度" : "管理员手动开启调度",
    });
    ElMessage.success("调度状态已更新");
    await load();
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "更新调度状态失败");
  } finally {
    actionLoadingId.value = null;
  }
};

const onUpdateRateMultiplier = async (row: DisplayPoolAccountRow) => {
  try {
    const { value } = await ElMessageBox.prompt("请输入新的账号倍率", "修改倍率", {
      confirmButtonText: "保存",
      cancelButtonText: "取消",
      inputValue: String(row.rate_multiplier ?? "1"),
      inputPattern: /^(\d+)(\.\d+)?$/,
      inputErrorMessage: "请输入有效数字",
    });
    actionLoadingId.value = Number(row.id);
    await updatePoolAccountRateMultiplier(Number(row.id), {
      rate_multiplier: Number(value),
      reason: "管理员手动修改倍率",
    });
    ElMessage.success("账号倍率已更新");
    await load();
  } catch (error: any) {
    if (error !== "cancel") {
      ElMessage.error(error?.response?.data?.detail || "修改账号倍率失败");
    }
  } finally {
    actionLoadingId.value = null;
  }
};

const onRecover = async (row: DisplayPoolAccountRow) => {
  actionLoadingId.value = Number(row.id);
  try {
    await recoverPoolAccount(Number(row.id), { reason: "管理员手动恢复优先级" });
    ElMessage.success("账号优先级已恢复");
    await load();
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "手动恢复优先级失败");
  } finally {
    actionLoadingId.value = null;
  }
};

const resetBindingForm = () => {
  bindingMode.value = "create";
  bindingEditingId.value = null;
  bindingTargetAccountId.value = null;
  bindingTargetSourceId.value = null;
  bindingUpstreamSourceId.value = upstreamSourceOptions.value[0]?.id ?? null;
  bindingUpstreamGroupKey.value = "";
  bindingFactor.value = 1;
  bindingEnabled.value = true;
};

const openBindingDialog = (row: DisplayPoolAccountRow) => {
  resetBindingForm();
  bindingTargetAccountId.value = Number(row.id);
  bindingTargetSourceId.value = Number(row.pool_db_source_id);
  const existing = row.binding || bindingMap.value.get(Number(row.id)) || null;
  if (existing) {
    bindingMode.value = "edit";
    bindingEditingId.value = existing.id;
    bindingUpstreamSourceId.value = Number(existing.upstream_data_source_id);
    bindingUpstreamGroupKey.value = String(existing.upstream_group_external_id || existing.upstream_group_key || "");
    bindingFactor.value = Number(existing.multiplier_factor || 1);
    bindingEnabled.value = Boolean(existing.is_enabled);
  }
  if (!bindingUpstreamSourceId.value) {
    bindingUpstreamSourceId.value = upstreamSourceOptions.value[0]?.id ?? null;
  }
  bindingDialogVisible.value = true;
};

const openEditBindingDialog = (binding: PoolRateBinding) => {
  resetBindingForm();
  bindingMode.value = "edit";
  bindingEditingId.value = Number(binding.id);
  bindingTargetAccountId.value = Number(binding.pool_account_snapshot_id);
  bindingTargetSourceId.value = Number(binding.pool_db_source_id);
  bindingUpstreamSourceId.value = Number(binding.upstream_data_source_id);
  bindingUpstreamGroupKey.value = String(binding.upstream_group_external_id || binding.upstream_group_key || "");
  bindingFactor.value = Number(binding.multiplier_factor || 1);
  bindingEnabled.value = Boolean(binding.is_enabled);
  bindingDialogVisible.value = true;
};

const onBindingUpstreamSourceChange = () => {
  bindingUpstreamGroupKey.value = "";
};

const submitBinding = async () => {
  if (!bindingTargetAccountId.value || !bindingTargetSourceId.value || !bindingUpstreamSourceId.value) {
    ElMessage.warning("请先选择上游源、分组和目标账号");
    return;
  }
  const selectedGroup = selectedGroupRate.value;
  const targetRow =
    displayRows.value.find((item) => Number(item.id) === Number(bindingTargetAccountId.value)) ||
    bindingTargetAccount.value;
  if (!selectedGroup || !targetRow) {
    ElMessage.warning("请先选择有效的上游分组");
    return;
  }
  bindingSubmitting.value = true;
  try {
    const payload: PoolRateBindingPayload = {
      upstream_data_source_id: Number(bindingUpstreamSourceId.value),
      upstream_group_key: String(bindingUpstreamGroupKey.value),
      upstream_group_external_id: selectedGroup.group_external_id || null,
      upstream_group_name: String(selectedGroup.group_name || bindingUpstreamGroupKey.value),
      upstream_group_desc: selectedGroup.group_desc || null,
      upstream_platform_name: selectedGroup.platform_name || null,
      pool_db_source_id: Number(bindingTargetSourceId.value),
      pool_account_snapshot_id: Number(bindingTargetAccountId.value),
      multiplier_factor: Number(bindingFactor.value || 1),
      is_enabled: Boolean(bindingEnabled.value),
    };
    if (bindingMode.value === "edit" && bindingEditingId.value) {
      await updatePoolRateBinding(bindingEditingId.value, payload);
    } else {
      await createPoolRateBinding(payload);
    }
    ElMessage.success(bindingMode.value === "edit" ? "绑定已更新并重新应用" : "绑定已创建并已应用倍率");
    bindingDialogVisible.value = false;
    await load();
  } catch (error: any) {
    ElMessage.error(errorMessage(error, "创建绑定失败"));
  } finally {
    bindingSubmitting.value = false;
  }
};

const onApplyBinding = async (binding: PoolRateBinding) => {
  bindingActionLoadingId.value = Number(binding.id);
  try {
    await applyPoolRateBinding(Number(binding.id));
    ElMessage.success("绑定已重新应用");
    await load();
  } catch (error: any) {
    ElMessage.error(errorMessage(error, "应用绑定失败"));
  } finally {
    bindingActionLoadingId.value = null;
  }
};

const onDeleteBinding = async (binding: PoolRateBinding) => {
  try {
    await ElMessageBox.confirm(
      `确认删除绑定「${binding.upstream_source_name || binding.upstream_group_name} → ${
        binding.pool_account_name || binding.pool_account_snapshot_id
      }」？`,
      "删除绑定",
      { type: "warning", confirmButtonText: "删除", cancelButtonText: "取消" },
    );
  } catch {
    return;
  }
  bindingActionLoadingId.value = Number(binding.id);
  try {
    await deletePoolRateBinding(Number(binding.id));
    ElMessage.success("绑定已删除");
    await load();
  } catch (error: any) {
    ElMessage.error(errorMessage(error, "删除绑定失败"));
  } finally {
    bindingActionLoadingId.value = null;
  }
};

const refreshBindingContext = async () => {
  bindingContextLoading.value = true;
  try {
    const payload = await listCurrentGroupRates();
    currentGroupRates.value = normalizeGroupRates(payload);
    bindingContextError.value = "";
  } catch (error: any) {
    bindingContextError.value = errorMessage(error, "上游倍率上下文加载失败");
  } finally {
    bindingContextLoading.value = false;
  }
};

const poolTargetAccountLabel = (account: DisplayPoolAccountRow | null) => {
  if (!account) return "-";
  return `${account.name} · ${account.source_name || `源 ${account.pool_db_source_id}`}`;
};

const poolTargetSourceLabel = (sourceId: number | null) => {
  if (!sourceId) return "-";
  const source = sourceMap.value.get(Number(sourceId));
  return source ? source.name : `源 ${sourceId}`;
};

const onRefreshMetrics = async () => {
  if (!filters.sourceId) {
    ElMessage.warning("请先选择一个号池源再刷新指标");
    return;
  }
  loading.value = true;
  try {
    await refreshPoolMetricsNow(filters.sourceId);
    ElMessage.success("指标已刷新");
    await load();
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "刷新指标失败");
  } finally {
    loading.value = false;
  }
};

const onSyncSelectedSource = async () => {
  if (!filters.sourceId) {
    ElMessage.warning("请先选择一个号池源再同步账号");
    return;
  }
  loading.value = true;
  try {
    await syncPoolSourceNow(filters.sourceId);
    ElMessage.success("号池账号已同步，账号名已按远端刷新");
    await load();
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "同步号池账号失败");
  } finally {
    loading.value = false;
  }
};

onMounted(load);
</script>

<template>
  <div class="pool-accounts-page">
    <section class="pool-hero">
      <div>
        <p class="eyebrow">POOL DISPATCH CONSOLE</p>
        <h2>号池账号调度</h2>
        <p class="hero-copy">
          把账号容量、首 Token 速度、调度开关、倍率和综合权重放在同一张作战台里。先看自动降权保护，再看分数，最后动调度。
        </p>
      </div>
      <div class="hero-actions">
        <span class="refresh-pill">最近刷新：{{ lastUpdatedAt || "等待加载" }}</span>
        <el-button :loading="loading" @click="load">刷新列表</el-button>
        <el-button type="success" :loading="loading" @click="onSyncSelectedSource">同步选中源账号</el-button>
        <el-button type="primary" :loading="loading" @click="onRefreshMetrics">刷新选中源指标</el-button>
      </div>
    </section>

    <section class="pool-stats">
      <article v-for="card in statCards" :key="card.label" class="pool-stat-card" :class="`tone-${card.tone}`">
        <span>{{ card.label }}</span>
        <strong>{{ card.value }}</strong>
        <small>{{ card.hint }}</small>
      </article>
    </section>

    <section class="binding-panel">
      <div class="binding-panel__head">
        <div>
          <p class="eyebrow">RATE BINDINGS</p>
          <h3>倍率绑定管理</h3>
          <p>
            将上游分组倍率绑定到号池账号倍率，启用后会在上游倍率同步时自动写回号池账号倍率。
          </p>
        </div>
        <div class="binding-panel__actions">
          <el-input v-model="bindingSearch" clearable placeholder="搜索绑定 / 上游 / 账号" />
          <el-button :loading="bindingContextLoading" @click="refreshBindingContext">刷新上游上下文</el-button>
        </div>
      </div>

      <el-alert
        v-if="bindingContextError"
        :title="bindingContextError"
        type="warning"
        :closable="false"
        show-icon
        class="binding-panel__alert"
      />

      <div class="binding-summary">
        <article>
          <strong>{{ bindingSummary.total }}</strong>
          <span>绑定总数</span>
        </article>
        <article>
          <strong>{{ bindingSummary.enabled }}</strong>
          <span>已启用</span>
        </article>
        <article>
          <strong>{{ bindingSummary.failed }}</strong>
          <span>异常绑定</span>
        </article>
        <article>
          <strong>{{ bindingSummary.upstream_sources }}</strong>
          <span>上游数据源</span>
        </article>
      </div>

      <div class="binding-panel__table">
        <div class="binding-board-head">
          <span>上游</span>
          <span>分组</span>
          <span>目标账号</span>
          <span>倍率</span>
          <span>当前 / 目标</span>
          <span>状态</span>
          <span>操作</span>
        </div>
        <div v-if="bindingRows.length" class="binding-list">
          <article v-for="binding in bindingRows" :key="binding.id" class="binding-row">
            <div class="binding-cell">
              <strong>{{ binding.upstream_source_name || `源 ${binding.upstream_data_source_id}` }}</strong>
              <span>#{{ binding.upstream_data_source_id }}</span>
            </div>
            <div class="binding-cell">
              <strong>{{ binding.upstream_group_name }}</strong>
              <span>{{ binding.upstream_group_external_id || binding.upstream_group_key }}</span>
            </div>
            <div class="binding-cell">
              <strong>{{ binding.pool_account_name || `账号 ${binding.pool_account_snapshot_id}` }}</strong>
              <span>{{ binding.pool_source_name || `源 ${binding.pool_db_source_id}` }}</span>
            </div>
            <div class="binding-cell">
              <strong>{{ formatNumber(binding.multiplier_factor, 3) }}</strong>
              <span>系数</span>
            </div>
            <div class="binding-cell">
              <strong>{{ formatNumber(binding.current_group_rate, 3) }} / {{ formatNumber(binding.target_rate, 3) }}</strong>
              <span>当前 / 目标</span>
            </div>
            <div class="binding-cell">
              <el-tag :type="bindingStatusTagType(binding)">{{ bindingStatusLabel(binding) }}</el-tag>
              <span>{{ formatTime(binding.last_applied_at) }}</span>
              <small v-if="binding.last_error" class="binding-error">{{ binding.last_error }}</small>
            </div>
            <div class="binding-actions">
              <el-button
                link
                type="primary"
                :loading="bindingActionLoadingId === binding.id"
                @click="onApplyBinding(binding)"
              >
                立即应用
              </el-button>
              <el-button link type="warning" @click="openEditBindingDialog(binding)">编辑</el-button>
              <el-button
                link
                type="danger"
                :loading="bindingActionLoadingId === binding.id"
                @click="onDeleteBinding(binding)"
              >
                删除
              </el-button>
            </div>
          </article>
        </div>
        <el-empty v-else description="暂无倍率绑定" />
      </div>
    </section>

    <section class="pool-filters">
      <el-input v-model="filters.keyword" clearable placeholder="搜索账号 / 平台 / 数据源 / 错误" @keyup.enter="onSearch" />
      <el-select v-model="filters.sourceId" clearable placeholder="号池源" @change="onSearch">
        <el-option v-for="source in sources" :key="source.id" :label="source.name" :value="source.id" />
      </el-select>
      <el-input v-model="filters.group" clearable placeholder="分组关键词" @keyup.enter="onSearch" />
      <el-select v-model="filters.platform" clearable placeholder="平台" @change="onSearch">
        <el-option label="Claude" value="claude" />
        <el-option label="OpenAI" value="openai" />
        <el-option label="Gemini" value="gemini" />
      </el-select>
      <el-select v-model="filters.capacityStatus" clearable placeholder="容量状态" @change="onSearch">
        <el-option label="充足" value="healthy" />
        <el-option label="紧张" value="tight" />
        <el-option label="告警" value="warning" />
        <el-option label="自动降权中" value="circuit_open" />
        <el-option label="手动关闭" value="manual_disabled" />
      </el-select>
      <el-select v-model="filters.schedulable" clearable placeholder="调度状态" @change="onSearch">
        <el-option label="可调度" value="true" />
        <el-option label="已关闭" value="false" />
      </el-select>
      <el-select v-model="filters.sortBy" placeholder="排序字段" @change="onSearch">
        <el-option label="综合权重" value="dispatch_weight" />
        <el-option label="综合评分" value="dispatch_score" />
        <el-option label="首 Token 均值" value="avg_first_token_ms_10" />
        <el-option label="慢请求次数" value="slow_over_20s_count_10" />
        <el-option label="倍率" value="rate_multiplier" />
        <el-option label="1d 成本" value="actual_cost_1d" />
        <el-option label="7d 成本" value="actual_cost_7d" />
        <el-option label="最后使用" value="last_used_at" />
      </el-select>
      <el-select v-model="filters.sortOrder" placeholder="排序方向" @change="onSearch">
        <el-option label="从高到低" value="desc" />
        <el-option label="从低到高" value="asc" />
      </el-select>
      <div class="switch-row">
        <el-switch v-model="filters.slowOnly" inline-prompt active-text="慢账号" inactive-text="全部" @change="onSearch" />
        <el-switch v-model="filters.hasError" inline-prompt active-text="错误" inactive-text="全部" @change="onSearch" />
      </div>
      <div class="filter-actions">
        <el-button :loading="loading" @click="resetFilters">重置</el-button>
        <el-button type="primary" :loading="loading" @click="onSearch">筛选</el-button>
      </div>
    </section>

    <section v-loading="loading" class="account-board">
      <div class="board-head">
        <span>账号</span>
        <span>状态</span>
        <span>综合权重</span>
        <span>首 Token</span>
        <span>容量</span>
        <span>成本</span>
        <span>时间</span>
        <span>操作</span>
      </div>

      <TransitionGroup name="account-row" tag="div" class="account-list">
        <article v-for="row in displayRows" :key="row.id" class="account-row" :class="`row-${rowTone(row)}`">
          <div class="account-main">
            <strong>{{ row.name }}</strong>
            <span>{{ row.source_name || "-" }} / {{ row.platform }}</span>
            <div class="group-tags">
              <el-tag v-for="group in (row.group_names_json || []).slice(0, 3)" :key="group" size="small" effect="plain">
                {{ group }}
              </el-tag>
              <el-tag v-if="(row.group_names_json || []).length > 3" size="small" effect="plain">
                +{{ (row.group_names_json || []).length - 3 }}
              </el-tag>
            </div>
          </div>

          <div class="status-cell">
            <el-tag :type="row.schedulable ? 'success' : 'info'">{{ row.schedulable ? "调度开启" : "调度关闭" }}</el-tag>
            <span>倍率 {{ formatNumber(row.rate_multiplier, 3) }}</span>
            <span v-if="row.is_priority_degraded">自动降权 +{{ row.priority_penalty_value ?? 0 }}</span>
            <span>远端 {{ row.status || "-" }}</span>
            <span v-if="row.binding" class="binding-line">
              绑定 {{ row.binding.upstream_source_name || `源 ${row.binding.upstream_data_source_id}` }} ·
              {{ row.binding.upstream_group_name }}
            </span>
          </div>

          <div class="dispatch-cell">
            <div class="dispatch-topline">
              <el-tag :type="dispatchTagType(row)">{{ dispatchTagLabel(row) }}</el-tag>
              <span class="dispatch-origin" :class="{ backend: row.dispatch_weight_origin === 'backend' && row.dispatch_score_origin === 'backend' }">
                {{ row.dispatch_weight_origin === "backend" && row.dispatch_score_origin === "backend" ? "后端权重" : "前端预估" }}
              </span>
            </div>
            <strong>{{ formatNumber(row.effective_dispatch_weight, 3) }}</strong>
            <span>综合评分 {{ formatNumber(row.effective_dispatch_score, 1) }}</span>
            <small>
              速 {{ formatNumber(row.speed_score, 0) }} / 稳 {{ formatNumber(row.stability_score, 0) }} / 容 {{ formatNumber(row.capacity_score, 0) }}
            </small>
            <span v-if="row.effective_dispatch_block_reason" class="dispatch-block">
              {{ row.effective_dispatch_block_reason }}
            </span>
          </div>

          <div class="speed-cell">
            <strong>{{ formatNumber(row.avg_first_token_ms_10, 0) }}ms</strong>
            <span>最新 {{ formatNumber(row.latest_first_token_ms, 0) }}ms</span>
            <span>慢请求 {{ row.slow_over_20s_count_10 ?? 0 }} 次</span>
          </div>

          <div class="capacity-cell">
            <el-tag :type="statusType(String(row.capacity_status))">{{ statusLabel(String(row.capacity_status)) }}</el-tag>
            <span>并发 {{ row.concurrency ?? 0 }} / 当前优先级 {{ row.priority ?? "-" }}</span>
            <span>基准 {{ row.base_priority ?? row.priority ?? "-" }} / 降权层级 {{ row.priority_penalty_level ?? 0 }}</span>
            <span>成本分 {{ formatNumber(row.cost_score, 0) }} / 成熟度 {{ formatNumber(row.maturity_score, 0) }}</span>
            <span v-if="row.error_message" class="error-text">{{ row.error_message }}</span>
          </div>

          <div class="cost-cell">
            <strong>{{ formatNumber(row.actual_cost_1d, 3) }}</strong>
            <span>1d 成本</span>
            <small>7d {{ formatNumber(row.actual_cost_7d, 3) }}</small>
          </div>

          <div class="time-cell">
            <strong>{{ formatTime(row.last_used_at) }}</strong>
            <span>{{ row.is_priority_degraded ? "回调时间" : "保护窗口" }} {{ formatTime(row.priority_recover_at) }}</span>
            <small>同步 {{ formatTime(row.synced_at) }}</small>
          </div>

          <div class="action-cell">
            <el-button link type="primary" :loading="actionLoadingId === row.id" @click="onToggleDispatch(row)">
              {{ row.schedulable ? "关闭调度" : "开启调度" }}
            </el-button>
            <el-button link type="warning" :loading="actionLoadingId === row.id" @click="onUpdateRateMultiplier(row)">
              改倍率
            </el-button>
            <el-button link type="primary" @click="openBindingDialog(row)">
              {{ row.binding ? "改绑定" : "建绑定" }}
            </el-button>
            <el-button
              v-if="row.is_priority_degraded || row.capacity_status === 'circuit_open'"
              link
              type="success"
              :loading="actionLoadingId === row.id"
              @click="onRecover(row)"
            >
              恢复优先级
            </el-button>
          </div>
        </article>
      </TransitionGroup>

      <el-empty v-if="!loading && displayRows.length === 0" description="暂无匹配的号池账号" />
    </section>

    <div class="pagination-bar">
      <el-pagination
        background
        layout="total, sizes, prev, pager, next"
        :total="pagination.total"
        :current-page="filters.page"
        :page-size="filters.pageSize"
        :page-sizes="[50, 100, 200]"
        @current-change="
          (page: number) => {
            filters.page = page;
            load();
          }
        "
        @size-change="
          (size: number) => {
            filters.pageSize = size;
            filters.page = 1;
            load();
          }
        "
      />
    </div>

    <el-dialog v-model="bindingDialogVisible" :title="bindingDialogTitle" width="760px">
      <el-form label-width="120px" class="binding-form">
        <el-form-item label="目标账号">
          <el-select v-model="bindingTargetAccountId" filterable disabled style="width: 100%">
            <el-option
              v-for="row in displayRows"
              :key="row.id"
              :label="row.name"
              :value="row.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="上游来源">
          <el-select
            v-model="bindingUpstreamSourceId"
            filterable
            style="width: 100%"
            @change="onBindingUpstreamSourceChange"
          >
            <el-option
              v-for="source in upstreamSourceOptions"
              :key="source.id"
              :label="`${source.name} · ${source.group_count} 个分组`"
              :value="source.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="上游分组">
          <el-select v-model="bindingUpstreamGroupKey" filterable style="width: 100%">
            <el-option
              v-for="option in bindingGroupOptions"
              :key="option.value"
              :label="`${option.label} · ${formatNumber(option.row.rate_multiplier, 3)}`"
              :value="option.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="倍率系数">
          <el-input-number v-model="bindingFactor" :min="0" :step="0.1" :precision="3" />
        </el-form-item>
        <el-form-item label="系数说明">
          <el-input model-value="目标号池账号倍率 = 上游当前分组倍率 × 倍率系数" disabled />
        </el-form-item>
        <el-form-item label="目标账号">
          <el-input :model-value="poolTargetAccountLabel(bindingTargetAccount)" disabled />
        </el-form-item>
        <el-form-item label="目标来源">
          <el-input :model-value="poolTargetSourceLabel(bindingTargetSourceId)" disabled />
        </el-form-item>
        <el-form-item label="当前分组倍率">
          <el-input :model-value="formatNumber(selectedGroupRate?.rate_multiplier, 3)" disabled />
        </el-form-item>
        <el-form-item label="目标倍率预览">
          <el-input :model-value="formatNumber(bindingTargetRatePreview, 3)" disabled />
        </el-form-item>
        <el-form-item label="启用绑定">
          <el-switch v-model="bindingEnabled" inline-prompt active-text="启用" inactive-text="停用" />
        </el-form-item>
      </el-form>
      <div class="binding-dialog-note">
        <span v-if="bindingMode === 'edit'">编辑现有绑定后会重新计算并写回倍率。</span>
        <span v-else>创建后会立即应用一次倍率，后续上游同步会自动刷新。</span>
      </div>
      <template #footer>
        <el-button @click="bindingDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="bindingSubmitting" @click="submitBinding">
          {{ bindingMode === "edit" ? "更新并应用" : "创建并应用" }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.pool-accounts-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.pool-hero {
  display: flex;
  justify-content: space-between;
  gap: 22px;
  padding: 26px;
  border: 1px solid rgba(8, 145, 178, 0.18);
  border-radius: 26px;
  background:
    radial-gradient(circle at 0% 0%, rgba(34, 211, 238, 0.2), transparent 32%),
    radial-gradient(circle at 96% 18%, rgba(245, 158, 11, 0.16), transparent 28%),
    linear-gradient(135deg, #f8fcff 0%, #edf9f8 52%, #fff7ed 100%);
  box-shadow: 0 24px 60px rgba(15, 76, 92, 0.1);
}

.eyebrow {
  margin: 0 0 8px;
  color: var(--accent-cyan);
  font-size: 12px;
  font-weight: 900;
  letter-spacing: 0.18em;
}

.pool-hero h2 {
  margin: 0;
  color: var(--text-primary);
  font-size: 34px;
  letter-spacing: -0.04em;
}

.hero-copy {
  max-width: 760px;
  margin: 10px 0 0;
  color: var(--text-secondary);
  line-height: 1.7;
}

.hero-actions {
  display: flex;
  min-width: 280px;
  flex-wrap: wrap;
  justify-content: flex-end;
  align-content: center;
  gap: 10px;
}

.refresh-pill {
  width: 100%;
  color: var(--text-secondary);
  font-size: 12px;
  text-align: right;
}

.pool-stats {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 12px;
}

.binding-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px;
  border: 1px solid rgba(125, 211, 252, 0.16);
  border-radius: 24px;
  background:
    linear-gradient(180deg, rgba(10, 18, 33, 0.96), rgba(8, 15, 28, 0.94)),
    radial-gradient(circle at top right, rgba(34, 211, 238, 0.1), transparent 28%);
  box-shadow: 0 18px 40px rgba(2, 8, 23, 0.34);
}

.binding-panel__head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: flex-start;
}

.binding-panel__head h3 {
  margin: 0;
  color: var(--text-primary);
  font-size: 22px;
}

.binding-panel__head p {
  max-width: 860px;
  margin: 8px 0 0;
  color: var(--text-secondary);
  line-height: 1.6;
}

.binding-panel__actions {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 420px;
}

.binding-panel__actions .el-input {
  flex: 1;
}

.binding-panel__alert {
  margin-top: 2px;
}

.binding-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.binding-summary article {
  padding: 14px 16px;
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 18px;
  background: linear-gradient(180deg, rgba(12, 20, 36, 0.96), rgba(8, 15, 28, 0.92));
}

.binding-summary strong {
  display: block;
  color: var(--text-primary);
  font-size: 24px;
}

.binding-summary span {
  display: block;
  margin-top: 4px;
  color: var(--text-secondary);
  font-size: 12px;
}

.binding-panel__table {
  overflow: hidden;
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 18px;
  background: linear-gradient(180deg, rgba(8, 15, 28, 0.96), rgba(7, 14, 26, 0.96));
  box-shadow: 0 14px 34px rgba(2, 8, 23, 0.28);
}

.binding-board-head,
.binding-row {
  display: grid;
  grid-template-columns:
    minmax(180px, 1fr)
    minmax(180px, 1.1fr)
    minmax(180px, 1.1fr)
    120px
    minmax(150px, 0.9fr)
    130px
    160px;
  gap: 12px;
  align-items: center;
}

.binding-board-head {
  padding: 14px 16px;
  color: var(--text-muted);
  font-size: 12px;
  background: rgba(12, 20, 36, 0.96);
  text-transform: uppercase;
  letter-spacing: 0.12em;
}

.binding-list {
  display: flex;
  flex-direction: column;
}

.binding-row {
  padding: 14px 16px;
  border-top: 1px solid rgba(148, 163, 184, 0.1);
  background: rgba(8, 15, 28, 0.88);
}

.binding-cell strong,
.binding-cell span,
.binding-cell small {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.binding-cell strong {
  color: var(--text-primary);
  font-size: 14px;
}

.binding-cell span,
.binding-cell small {
  margin-top: 4px;
  color: var(--text-secondary);
  font-size: 12px;
}

.binding-error {
  color: var(--accent-red) !important;
}

.binding-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.binding-form :deep(.el-input),
.binding-form :deep(.el-select),
.binding-form :deep(.el-input-number) {
  width: 100%;
}

.binding-dialog-note {
  margin-top: 12px;
  padding: 12px 14px;
  border-radius: 14px;
  background: rgba(34, 211, 238, 0.08);
  color: var(--text-secondary);
  font-size: 13px;
}

.pool-stat-card {
  padding: 16px;
  border: 1px solid #dbe8f3;
  border-radius: 20px;
  background: rgba(255, 255, 255, 0.88);
  box-shadow: 0 14px 34px rgba(15, 76, 92, 0.07);
}

.pool-stat-card span,
.pool-stat-card small {
  display: block;
  color: var(--text-secondary);
}

.pool-stat-card strong {
  display: block;
  margin: 8px 0 4px;
  color: var(--text-primary);
  font-size: 25px;
  letter-spacing: -0.03em;
}

.tone-good strong,
.tone-weight strong {
  color: var(--accent-emerald);
}

.tone-warning strong,
.tone-speed strong {
  color: var(--accent-amber);
}

.tone-danger strong {
  color: var(--accent-red);
}

.tone-muted strong {
  color: var(--text-muted);
}

.pool-filters {
  display: grid;
  grid-template-columns: minmax(220px, 1.4fr) repeat(4, minmax(130px, 1fr));
  gap: 12px;
  align-items: center;
  padding: 14px;
  border: 1px solid #dbe8f3;
  border-radius: 20px;
  background: rgba(255, 255, 255, 0.82);
}

.switch-row,
.filter-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.filter-actions {
  justify-content: flex-end;
}

.account-board {
  overflow: hidden;
  border: 1px solid #d4e3f0;
  border-radius: 24px;
  background: rgba(255, 255, 255, 0.78);
  box-shadow: 0 18px 42px rgba(15, 76, 92, 0.08);
}

.board-head,
.account-row {
  display: grid;
  grid-template-columns:
    minmax(220px, 1.2fr)
    140px
    minmax(210px, 1.2fr)
    130px
    170px
    110px
    minmax(178px, 0.9fr)
    160px;
  gap: 14px;
  align-items: center;
}

.board-head {
  padding: 14px 18px;
  color: var(--text-muted);
  font-size: 12px;
  background: #eef6fb;
}

.account-list {
  position: relative;
  padding: 2px 0;
}

.account-row {
  margin: 10px;
  padding: 14px;
  border: 1px solid #d8e6f0;
  border-left: 5px solid #14b8a6;
  border-radius: 18px;
  background: rgba(255, 255, 255, 0.94);
  color: var(--text-primary);
  box-shadow: 0 8px 22px rgba(15, 76, 92, 0.05);
  transition: transform 0.28s ease, box-shadow 0.28s ease, border-color 0.28s ease;
}

.account-row:hover {
  transform: translateY(-1px);
  box-shadow: 0 14px 32px rgba(15, 76, 92, 0.09);
}

.row-danger {
  border-left-color: #dc2626;
  background: linear-gradient(135deg, rgba(254, 242, 242, 0.96), rgba(255, 255, 255, 0.94));
}

.row-warning,
.row-tight {
  border-left-color: #f59e0b;
}

.row-degraded {
  border-left-color: #d97706;
  background: linear-gradient(135deg, rgba(255, 247, 237, 0.96), rgba(255, 255, 255, 0.94));
}

.row-muted {
  border-left-color: #94a3b8;
}

.row-blocked {
  border-left-color: #7c3aed;
  background: linear-gradient(135deg, rgba(245, 243, 255, 0.92), rgba(255, 255, 255, 0.94));
}

.account-main strong,
.dispatch-cell strong,
.speed-cell strong,
.cost-cell strong,
.time-cell strong {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.account-main span,
.status-cell span,
.dispatch-cell span,
.dispatch-cell small,
.speed-cell span,
.capacity-cell span,
.cost-cell span,
.time-cell span,
.time-cell small,
.cost-cell small {
  display: block;
  overflow: hidden;
  margin-top: 4px;
  color: var(--text-secondary);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.status-cell .binding-line {
  color: var(--accent-cyan);
  font-weight: 600;
}

.group-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 8px;
}

.dispatch-topline {
  display: flex;
  align-items: center;
  gap: 8px;
}

.dispatch-origin {
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  background: rgba(8, 15, 28, 0.86);
  color: var(--text-secondary);
  font-size: 11px;
  white-space: nowrap;
}

.dispatch-origin.backend {
  border-color: rgba(34, 211, 238, 0.16);
  background: linear-gradient(135deg, rgba(20, 184, 166, 0.12), rgba(8, 15, 28, 0.9));
  color: var(--accent-cyan);
}

.dispatch-cell strong {
  color: var(--accent-cyan);
  font-size: 22px;
}

.dispatch-block {
  color: var(--accent-red) !important;
}

.speed-cell strong {
  color: var(--accent-blue);
  font-size: 20px;
}

.cost-cell strong {
  color: var(--accent-emerald);
  font-size: 18px;
}

.error-text {
  color: var(--accent-red) !important;
}

.action-cell {
  display: flex;
  flex-wrap: wrap;
  gap: 2px;
}

.pagination-bar {
  display: flex;
  justify-content: flex-end;
}

.account-row-move,
.account-row-enter-active,
.account-row-leave-active {
  transition: all 0.35s ease;
}

.account-row-enter-from,
.account-row-leave-to {
  opacity: 0;
  transform: translateY(12px) scale(0.98);
}

@media (max-width: 1480px) {
  .pool-stats {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

@media (max-width: 1280px) {
  .pool-filters {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .account-board {
    overflow-x: auto;
  }

  .board-head,
  .account-row {
    min-width: 1480px;
  }
}

@media (max-width: 760px) {
  .pool-hero {
    flex-direction: column;
  }

  .hero-actions {
    justify-content: flex-start;
  }

  .refresh-pill {
    text-align: left;
  }

  .pool-stats,
  .pool-filters {
    grid-template-columns: 1fr;
  }
}
</style>
