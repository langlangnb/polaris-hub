<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";

import AlertRuleFormDialog from "../components/AlertRuleFormDialog.vue";
import {
  createAlertRule,
  deleteAlertRule,
  getAlertSummary,
  listAlertRules,
  listAlerts,
  resendAlert,
  resolveAlert,
  updateAlertRule,
} from "../api/alerts";
import { formatDateTimeToShanghai } from "../utils/datetime";

type AlertSummary = {
  total: number;
  unresolved: number;
  critical: number;
  unresolved_critical: number;
  data_source: number;
  upstream_low_balance: number;
  sync_failure: number;
  rate_change: number;
  customer_balance: number;
  pool_account: number;
  new_today: number;
};

type AlertRow = {
  id: number;
  alert_rule_id: number;
  rule_name?: string | null;
  trigger_type?: string | null;
  entity_type: string;
  entity_key: string;
  dedupe_key: string;
  severity: string;
  title: string;
  message: string;
  payload_json: Record<string, unknown>;
  status: string;
  triggered_at: string;
  sent_at?: string | null;
  resolved_at?: string | null;
};

type AlertRuleRow = Record<string, any>;

const defaultSummary = (): AlertSummary => ({
  total: 0,
  unresolved: 0,
  critical: 0,
  unresolved_critical: 0,
  data_source: 0,
  upstream_low_balance: 0,
  sync_failure: 0,
  rate_change: 0,
  customer_balance: 0,
  pool_account: 0,
  new_today: 0,
});

const filters = reactive({
  keyword: "",
  status: "",
  severity: "",
  entityType: "",
  triggerType: "",
  ruleId: undefined as number | undefined,
  unresolvedOnly: false,
});

const rows = ref<AlertRow[]>([]);
const rules = ref<AlertRuleRow[]>([]);
const summary = ref<AlertSummary>(defaultSummary());
const loading = ref(false);
const ruleLoading = ref(false);
const dialogVisible = ref(false);
const editingRule = ref<AlertRuleRow | null>(null);
const detailVisible = ref(false);
const activeDetail = ref<AlertRow | null>(null);

const errorDetail = (error: any, fallback: string) => error?.response?.data?.detail || error?.message || fallback;

const inferTriggerType = (row: Partial<AlertRow>) => {
  if (row.trigger_type) return String(row.trigger_type);
  const dedupeKey = String(row.dedupe_key || "");
  if (dedupeKey.startsWith("upstream_low_balance:")) return "upstream_low_balance";
  if (dedupeKey.startsWith("rate_change:")) return "rate_change";
  if (dedupeKey.startsWith("sync_failure:")) return "sync_failure";
  if (dedupeKey.startsWith("balance_fetch_failure:")) return "balance_fetch_failure";
  return "";
};

const buildAlertParams = () => ({
  keyword: filters.keyword || undefined,
  status: filters.status || undefined,
  severity: filters.severity || undefined,
  entity_type: filters.entityType || undefined,
  trigger_type: filters.triggerType || undefined,
  rule_id: filters.ruleId,
  unresolved_only: filters.unresolvedOnly || undefined,
  limit: 800,
});

const loadAlerts = async () => {
  loading.value = true;
  try {
    rows.value = (await listAlerts(buildAlertParams())) as AlertRow[];
  } catch (error: any) {
    ElMessage.error(errorDetail(error, "加载告警列表失败"));
  } finally {
    loading.value = false;
  }
};

const loadRules = async () => {
  ruleLoading.value = true;
  try {
    rules.value = (await listAlertRules()) as AlertRuleRow[];
  } catch (error: any) {
    ElMessage.error(errorDetail(error, "加载告警规则失败"));
  } finally {
    ruleLoading.value = false;
  }
};

const buildFallbackSummary = (): AlertSummary => {
  const today = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
  return {
    total: rows.value.length,
    unresolved: rows.value.filter((row) => row.status !== "resolved").length,
    critical: rows.value.filter((row) => ["critical", "high"].includes(String(row.severity))).length,
    unresolved_critical: rows.value.filter(
      (row) => row.status !== "resolved" && ["critical", "high"].includes(String(row.severity)),
    ).length,
    data_source: rows.value.filter((row) => row.entity_type === "data_source").length,
    upstream_low_balance: rows.value.filter((row) => inferTriggerType(row) === "upstream_low_balance").length,
    sync_failure: rows.value.filter((row) =>
      ["sync_failure", "balance_fetch_failure"].includes(inferTriggerType(row)),
    ).length,
    rate_change: rows.value.filter((row) => inferTriggerType(row) === "rate_change").length,
    customer_balance: rows.value.filter((row) => row.entity_type === "customer").length,
    pool_account: rows.value.filter((row) => row.entity_type === "pool_account").length,
    new_today: rows.value.filter((row) => String(formatTime(row.triggered_at)).slice(0, 10) === today).length,
  };
};

const loadSummary = async () => {
  try {
    summary.value = (await getAlertSummary()) as AlertSummary;
  } catch {
    summary.value = buildFallbackSummary();
  }
};

const loadAll = async () => {
  await Promise.all([loadAlerts(), loadRules(), loadSummary()]);
};

const openCreateRule = () => {
  editingRule.value = null;
  dialogVisible.value = true;
};

const openEditRule = (rule: AlertRuleRow) => {
  editingRule.value = { ...rule };
  dialogVisible.value = true;
};

const onSubmitRule = async (payload: Record<string, unknown>, ruleId?: number) => {
  try {
    if (ruleId) {
      await updateAlertRule(ruleId, payload);
      ElMessage.success("告警规则已更新");
    } else {
      await createAlertRule(payload);
      ElMessage.success("告警规则已创建");
    }
    dialogVisible.value = false;
    editingRule.value = null;
    await Promise.all([loadRules(), loadAlerts(), loadSummary()]);
  } catch (error: any) {
    ElMessage.error(errorDetail(error, "保存告警规则失败"));
  }
};

const onDeleteRule = async (rule: AlertRuleRow) => {
  try {
    await ElMessageBox.confirm(`确认删除规则“${String(rule.name || "-")}”吗？`, "删除告警规则", {
      confirmButtonText: "删除",
      cancelButtonText: "取消",
      type: "warning",
    });
    await deleteAlertRule(Number(rule.id));
    ElMessage.success("告警规则已删除");
    await Promise.all([loadRules(), loadAlerts(), loadSummary()]);
  } catch (error: any) {
    if (error === "cancel") return;
    ElMessage.error(errorDetail(error, "删除告警规则失败"));
  }
};

const onResolve = async (id: number) => {
  try {
    await resolveAlert(id);
    ElMessage.success("告警已处理");
    await Promise.all([loadAlerts(), loadSummary()]);
  } catch (error: any) {
    ElMessage.error(errorDetail(error, "处理告警失败"));
  }
};

const onResend = async (id: number) => {
  try {
    await resendAlert(id);
    ElMessage.success("告警已重新入列");
    await Promise.all([loadAlerts(), loadSummary()]);
  } catch (error: any) {
    ElMessage.error(errorDetail(error, "重发告警失败"));
  }
};

const openDetail = (row: AlertRow) => {
  activeDetail.value = row;
  detailVisible.value = true;
};

const severityType = (value: unknown) => {
  const mapping: Record<string, string> = {
    critical: "danger",
    high: "danger",
    warning: "warning",
    medium: "warning",
    low: "info",
  };
  return mapping[String(value)] || "info";
};

const statusType = (value: unknown) => {
  const mapping: Record<string, string> = {
    new: "danger",
    sent: "warning",
    resolved: "success",
  };
  return mapping[String(value)] || "info";
};

const entityTypeLabel = (value: unknown) => {
  const mapping: Record<string, string> = {
    customer: "客户",
    data_source: "数据源",
    group_rate: "倍率分组",
    pool_account: "号池账号",
  };
  return mapping[String(value)] || String(value || "-");
};

const triggerTypeLabel = (value: unknown) => {
  const mapping: Record<string, string> = {
    zero_balance: "余额归零",
    fixed_threshold: "固定阈值",
    predicted_depletion: "预测不足",
    upstream_low_balance: "上游余额不足",
    rate_change: "倍率变化",
    sync_failure: "同步失败",
    balance_fetch_failure: "余额拉取失败",
  };
  return mapping[String(value)] || String(value || "其他事件");
};

const triggerTagType = (value: unknown) => {
  const key = String(value || "");
  if (["sync_failure", "balance_fetch_failure"].includes(key)) return "danger";
  if (key === "upstream_low_balance") return "warning";
  if (key === "rate_change") return "primary";
  if (["fixed_threshold", "predicted_depletion", "zero_balance"].includes(key)) return "success";
  return "info";
};

const formatTime = (value: unknown) => formatDateTimeToShanghai(value);

const compactText = (value: unknown, limit = 70) => {
  const text = String(value || "").trim();
  if (!text) return "-";
  return text.length > limit ? `${text.slice(0, limit)}...` : text;
};

const payloadPreview = (row: AlertRow) => {
  const payload = row.payload_json as Record<string, unknown> | undefined;
  const triggerType = inferTriggerType(row);
  if (!payload) return "-";

  if (triggerType === "upstream_low_balance") {
    const name = String(payload.data_source_name || payload.data_source_id || row.entity_key || "-");
    const balance = payload.balance ?? payload.balance_raw ?? "-";
    const threshold = payload.threshold ?? "-";
    return `${name} / 余额 ${balance} / 阈值 ${threshold}`;
  }

  if (triggerType === "rate_change" || row.entity_type === "group_rate") {
    const previous = payload.previous ?? payload.previous_rate_multiplier ?? "-";
    const latest = payload.latest ?? payload.rate_multiplier ?? "-";
    const direction = payload.direction ?? row.trigger_type ?? "-";
    return `上一档 ${previous} / 当前 ${latest} / ${direction}`;
  }

  if (triggerType === "sync_failure" || triggerType === "balance_fetch_failure") {
    const sourceName = payload.data_source_name ?? row.entity_key ?? "-";
    const error = payload.error ?? payload.reason ?? payload.message ?? row.message;
    return `${sourceName} / ${compactText(error, 56)}`;
  }

  if (row.entity_type === "customer") {
    const balance = payload.balance ?? payload.current_balance ?? "-";
    const remainDays = payload.predicted_remain_days ?? payload.remain_days ?? "-";
    return `余额 ${balance} / 预计剩余 ${remainDays} 天`;
  }

  return compactText(JSON.stringify(payload), 90);
};

const highRiskRows = computed(() =>
  rows.value.filter((row) => row.status !== "resolved" && ["critical", "high"].includes(String(row.severity))),
);

const latestHighRisk = computed(() => highRiskRows.value[0] || null);
const unresolvedRows = computed(() => rows.value.filter((row) => row.status !== "resolved"));
const latestSyncFailures = computed(() =>
  rows.value
    .filter((row) => ["sync_failure", "balance_fetch_failure"].includes(inferTriggerType(row)))
    .slice(0, 3),
);
const rateChangeRows = computed(() => rows.value.filter((row) => inferTriggerType(row) === "rate_change"));
const upstreamLowBalanceRows = computed(() => rows.value.filter((row) => inferTriggerType(row) === "upstream_low_balance"));
const topRules = computed(() => rules.value.slice(0, 6));

const summaryCards = computed(() => [
  { label: "告警总数", value: summary.value.total, note: "所有已记录事件", className: "neutral" },
  { label: "未处理", value: summary.value.unresolved, note: "需要跟进处理", className: "accent" },
  { label: "高危", value: summary.value.critical, note: "critical / high", className: "danger" },
  { label: "未处理高危", value: summary.value.unresolved_critical, note: "优先排查", className: "danger-strong" },
  { label: "同步失败", value: summary.value.sync_failure, note: "拉取与同步链路异常", className: "amber" },
  { label: "倍率变化", value: summary.value.rate_change, note: "最近倍率事件", className: "ocean" },
  { label: "上游余额不足", value: summary.value.upstream_low_balance, note: "命中余额阈值", className: "violet" },
  { label: "今日新增", value: summary.value.new_today, note: "北京时间今日", className: "neutral" },
]);

const applyQuickFilter = async (mode: string) => {
  loading.value = true;
  filters.keyword = "";
  filters.ruleId = undefined;
  filters.entityType = "";
  filters.status = "";
  filters.severity = "";
  filters.triggerType = "";
  filters.unresolvedOnly = false;

  if (mode === "unresolved_critical") {
    try {
      rows.value = ((await listAlerts({
        unresolved_only: true,
        limit: 800,
      })) as AlertRow[]).filter((row) => ["critical", "high"].includes(String(row.severity)));
      return;
    } finally {
      loading.value = false;
    }
  }
  try {
    if (mode === "unresolved_high_risk") {
      filters.unresolvedOnly = true;
      filters.status = "";
    } else if (mode === "sync_failure") {
      filters.unresolvedOnly = true;
      rows.value = (await listAlerts({
        trigger_types: "sync_failure,balance_fetch_failure",
        unresolved_only: true,
        limit: 800,
      })) as AlertRow[];
      return;
    } else if (mode === "upstream_low_balance") {
      filters.entityType = "data_source";
      filters.triggerType = "upstream_low_balance";
    } else if (mode === "rate_change") {
      filters.entityType = "group_rate";
      filters.triggerType = "rate_change";
    } else if (mode === "customer_balance") {
      filters.entityType = "customer";
    } else if (mode === "pool_account") {
      filters.entityType = "pool_account";
    }
    rows.value = (await listAlerts(buildAlertParams())) as AlertRow[];
  } catch (error: any) {
    ElMessage.error(errorDetail(error, "快捷筛选失败"));
  } finally {
    loading.value = false;
  }
};

const resetFilters = async () => {
  filters.keyword = "";
  filters.status = "";
  filters.severity = "";
  filters.entityType = "";
  filters.triggerType = "";
  filters.ruleId = undefined;
  filters.unresolvedOnly = false;
  await loadAlerts();
};

const rowClassName = ({ row }: { row: AlertRow }) => {
  if (row.status !== "resolved" && ["critical", "high"].includes(String(row.severity))) return "alert-row-emphasis";
  if (inferTriggerType(row) === "sync_failure" || inferTriggerType(row) === "balance_fetch_failure") {
    return "alert-row-warning";
  }
  return "";
};

onMounted(loadAll);
</script>

<template>
  <div class="alert-center-page">
    <section class="alert-hero">
      <div>
        <p class="eyebrow">ALERT OPERATIONS CONSOLE</p>
        <h2>告警中心</h2>
        <p class="hero-copy">
          统一查看客户余额、上游余额、倍率变化、同步失败与号池异常告警。现在重点把未处理高危、同步失败和上游余额不足放到第一视角。
        </p>
      </div>
      <div class="hero-actions">
        <el-button @click="loadAll">刷新面板</el-button>
        <el-button type="primary" @click="openCreateRule">新增告警规则</el-button>
      </div>
    </section>

    <section class="summary-grid">
      <article v-for="card in summaryCards" :key="card.label" class="summary-card" :class="card.className">
        <span>{{ card.label }}</span>
        <strong>{{ card.value }}</strong>
        <small>{{ card.note }}</small>
      </article>
    </section>

    <section class="focus-strip">
      <article class="focus-card danger">
        <span>当前最需要处理</span>
        <strong>{{ latestHighRisk?.title || "暂无未处理高危" }}</strong>
        <small>
          {{ latestHighRisk ? `${entityTypeLabel(latestHighRisk.entity_type)} / ${formatTime(latestHighRisk.triggered_at)}` : "高危告警会在这里优先显示" }}
        </small>
      </article>
      <article class="focus-card amber">
        <span>最近同步异常</span>
        <strong>{{ summary.sync_failure }} 条</strong>
        <small>
          {{ latestSyncFailures[0]?.title || "当前未发现同步失败事件" }}
        </small>
      </article>
      <article class="focus-card ocean">
        <span>最近倍率变化</span>
        <strong>{{ rateChangeRows.length }} 条</strong>
        <small>{{ rateChangeRows[0]?.title || "当前没有新的倍率变化事件" }}</small>
      </article>
    </section>

    <div class="alert-layout">
      <section class="rule-panel">
        <div class="panel-head">
          <div>
            <h3>规则面板</h3>
            <p>高频规则在这里直接维护，冷却时间和阈值一眼可看。</p>
          </div>
          <el-button link type="primary" @click="openCreateRule">新增</el-button>
        </div>

        <div v-loading="ruleLoading" class="rule-list">
          <article v-for="rule in topRules" :key="Number(rule.id)" class="rule-card">
            <div class="rule-card-head">
              <strong>{{ rule.name }}</strong>
              <el-tag :type="rule.is_enabled ? 'success' : 'info'" size="small">
                {{ rule.is_enabled ? "启用" : "停用" }}
              </el-tag>
            </div>
            <div class="rule-meta">
              <span>{{ triggerTypeLabel(rule.trigger_type) }}</span>
              <span>{{ rule.severity }}</span>
              <span>冷却 {{ rule.cooldown_minutes }} 分钟</span>
            </div>
            <div class="rule-config">
              <template v-if="rule.trigger_type === 'upstream_low_balance'">
                上游余额低于 {{ rule.config_json?.threshold ?? "-" }} 时告警
              </template>
              <template v-else-if="rule.trigger_type === 'fixed_threshold'">
                客户余额低于 {{ rule.config_json?.threshold ?? "-" }} 时告警
              </template>
              <template v-else-if="rule.trigger_type === 'predicted_depletion'">
                近 {{ rule.config_json?.days ?? 3 }} 天预测剩余低于
                {{ rule.config_json?.remain_days_threshold ?? 1 }} 天
              </template>
              <template v-else-if="rule.trigger_type === 'rate_change'">
                分组倍率变化时立即记录并触发提醒
              </template>
              <template v-else>
                {{ triggerTypeLabel(rule.trigger_type) }}
              </template>
            </div>
            <div class="rule-actions">
              <el-button link type="primary" @click="openEditRule(rule)">编辑</el-button>
              <el-button link type="danger" @click="onDeleteRule(rule)">删除</el-button>
            </div>
          </article>

          <el-empty v-if="!ruleLoading && !rules.length" description="暂无告警规则" />
        </div>
      </section>

      <section class="event-panel">
        <div class="panel-head">
          <div>
            <h3>事件面板</h3>
            <p>支持按事件类型、级别、实体与规则筛选，优先高亮未处理高危与同步失败。</p>
          </div>
          <el-button link type="info" @click="resetFilters">重置筛选</el-button>
        </div>

        <div class="filter-bar">
          <el-input v-model="filters.keyword" clearable placeholder="搜索标题 / 内容 / 实体 / 规则名" />
          <el-select v-model="filters.status" clearable placeholder="状态">
            <el-option label="new" value="new" />
            <el-option label="sent" value="sent" />
            <el-option label="resolved" value="resolved" />
          </el-select>
          <el-select v-model="filters.severity" clearable placeholder="级别">
            <el-option label="critical" value="critical" />
            <el-option label="high" value="high" />
            <el-option label="warning" value="warning" />
            <el-option label="medium" value="medium" />
            <el-option label="low" value="low" />
          </el-select>
          <el-select v-model="filters.entityType" clearable placeholder="实体类型">
            <el-option label="客户" value="customer" />
            <el-option label="数据源" value="data_source" />
            <el-option label="倍率分组" value="group_rate" />
            <el-option label="号池账号" value="pool_account" />
          </el-select>
          <el-select v-model="filters.triggerType" clearable placeholder="事件类型">
            <el-option label="余额归零" value="zero_balance" />
            <el-option label="固定阈值" value="fixed_threshold" />
            <el-option label="预测不足" value="predicted_depletion" />
            <el-option label="上游余额不足" value="upstream_low_balance" />
            <el-option label="倍率变化" value="rate_change" />
            <el-option label="同步失败" value="sync_failure" />
            <el-option label="余额拉取失败" value="balance_fetch_failure" />
          </el-select>
          <el-select v-model="filters.ruleId" clearable placeholder="规则">
            <el-option
              v-for="rule in rules"
              :key="Number(rule.id)"
              :label="String(rule.name || '-')"
              :value="Number(rule.id)"
            />
          </el-select>
          <el-switch
            v-model="filters.unresolvedOnly"
            inline-prompt
            active-text="仅未处理"
            inactive-text="全部"
          />
          <el-button type="primary" :loading="loading" @click="loadAlerts">筛选</el-button>
        </div>

        <div class="quick-strip">
          <button class="quick-pill danger" @click="applyQuickFilter('unresolved_high_risk')">
            待处理 {{ unresolvedRows.length }}
          </button>
          <button class="quick-pill critical" @click="applyQuickFilter('unresolved_critical')">
            未处理高危 {{ summary.unresolved_critical }}
          </button>
          <button class="quick-pill amber" @click="applyQuickFilter('sync_failure')">
            同步失败 {{ summary.sync_failure }}
          </button>
          <button class="quick-pill ocean" @click="applyQuickFilter('rate_change')">
            倍率变化 {{ summary.rate_change }}
          </button>
          <button class="quick-pill accent" @click="applyQuickFilter('customer_balance')">
            客户余额告警 {{ summary.customer_balance }}
          </button>
          <button class="quick-pill violet" @click="applyQuickFilter('upstream_low_balance')">
            上游余额不足 {{ upstreamLowBalanceRows.length }}
          </button>
          <button class="quick-pill neutral" @click="applyQuickFilter('pool_account')">
            号池异常 {{ summary.pool_account }}
          </button>
        </div>

        <el-table v-loading="loading" :data="rows" border class="alert-table" :row-class-name="rowClassName">
          <el-table-column label="级别" width="110">
            <template #default="{ row }">
              <el-tag :type="severityType(row.severity)" effect="dark">{{ row.severity }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="事件" min-width="290">
            <template #default="{ row }">
              <div class="event-primary">
                <div class="event-topline">
                  <el-tag size="small" :type="severityType(row.severity)" effect="plain">
                    {{ triggerTypeLabel(inferTriggerType(row)) }}
                  </el-tag>
                  <el-tag size="small" type="info" effect="plain">
                    {{ entityTypeLabel(row.entity_type) }}
                  </el-tag>
                </div>
                <strong>{{ row.title || "-" }}</strong>
                <p>{{ row.message || "-" }}</p>
              </div>
            </template>
          </el-table-column>
          <el-table-column prop="rule_name" label="规则" min-width="160" />
          <el-table-column prop="entity_key" label="实体标识" min-width="130" />
          <el-table-column label="摘要" min-width="240" show-overflow-tooltip>
            <template #default="{ row }">
              <div class="summary-snippet">{{ payloadPreview(row) }}</div>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag :type="statusType(row.status)">{{ row.status }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="触发时间" min-width="170">
            <template #default="{ row }">{{ formatTime(row.triggered_at) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="170" fixed="right">
            <template #default="{ row }">
              <el-button link type="info" @click="openDetail(row)">详情</el-button>
              <el-button link type="primary" @click="onResolve(Number(row.id))">处理</el-button>
              <el-button link type="warning" @click="onResend(Number(row.id))">重发</el-button>
            </template>
          </el-table-column>
        </el-table>
      </section>
    </div>

    <AlertRuleFormDialog
      :model-value="dialogVisible"
      :initial-value="editingRule"
      @update:model-value="dialogVisible = $event"
      @submit="onSubmitRule"
    />

    <el-drawer v-model="detailVisible" title="告警详情" size="560px">
      <div v-if="activeDetail" class="detail-shell">
        <div class="detail-head">
          <div class="detail-head-tags">
            <el-tag :type="severityType(activeDetail.severity)" effect="dark">{{ activeDetail.severity }}</el-tag>
            <el-tag :type="statusType(activeDetail.status)">{{ activeDetail.status }}</el-tag>
            <el-tag effect="plain" :type="triggerTagType(inferTriggerType(activeDetail))">
              {{ triggerTypeLabel(inferTriggerType(activeDetail)) }}
            </el-tag>
          </div>
          <strong>{{ activeDetail.rule_name || "-" }}</strong>
        </div>

        <div class="detail-section">
          <span>标题</span>
          <strong>{{ activeDetail.title || "-" }}</strong>
          <p>{{ activeDetail.message || "-" }}</p>
        </div>

        <div class="detail-grid">
          <div class="detail-item">
            <span>实体类型</span>
            <strong>{{ entityTypeLabel(activeDetail.entity_type) }}</strong>
          </div>
          <div class="detail-item">
            <span>实体标识</span>
            <strong>{{ activeDetail.entity_key || "-" }}</strong>
          </div>
          <div class="detail-item">
            <span>触发时间</span>
            <strong>{{ formatTime(activeDetail.triggered_at) }}</strong>
          </div>
          <div class="detail-item">
            <span>发送时间</span>
            <strong>{{ formatTime(activeDetail.sent_at) }}</strong>
          </div>
          <div class="detail-item">
            <span>处理时间</span>
            <strong>{{ formatTime(activeDetail.resolved_at) }}</strong>
          </div>
          <div class="detail-item">
            <span>去重键</span>
            <strong>{{ compactText(activeDetail.dedupe_key, 46) }}</strong>
          </div>
        </div>

        <div class="detail-section">
          <span>事件摘要</span>
          <p>{{ payloadPreview(activeDetail) }}</p>
        </div>

        <div class="payload-panel">
          <span>Payload JSON</span>
          <pre>{{ JSON.stringify(activeDetail.payload_json || {}, null, 2) }}</pre>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<style scoped>
.alert-center-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.alert-hero {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  padding: 28px;
  border: 1px solid rgba(14, 165, 233, 0.16);
  border-radius: 24px;
  background:
    radial-gradient(circle at 10% 8%, rgba(56, 189, 248, 0.18), transparent 30%),
    radial-gradient(circle at 94% 0%, rgba(244, 114, 182, 0.14), transparent 28%),
    linear-gradient(135deg, #f8fcff, #fffaf6);
  box-shadow: 0 24px 56px rgba(15, 23, 42, 0.08);
}

.eyebrow {
  margin: 0 0 8px;
  color: #0284c7;
  font-size: 12px;
  font-weight: 900;
  letter-spacing: 0.18em;
}

.alert-hero h2 {
  margin: 0;
  color: #0f172a;
  font-size: 34px;
  letter-spacing: -0.04em;
}

.hero-copy {
  max-width: 780px;
  margin: 10px 0 0;
  color: #52667d;
  line-height: 1.75;
}

.hero-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

.summary-card {
  padding: 18px;
  border: 1px solid rgba(148, 163, 184, 0.18);
  border-radius: 20px;
  background: rgba(255, 255, 255, 0.92);
  box-shadow: 0 16px 36px rgba(15, 23, 42, 0.06);
}

.summary-card span,
.summary-card small {
  display: block;
  color: #64748b;
}

.summary-card strong {
  display: block;
  margin: 9px 0 6px;
  color: #0f172a;
  font-size: 28px;
  letter-spacing: -0.03em;
}

.summary-card.accent strong {
  color: #0f766e;
}

.summary-card.danger strong,
.summary-card.danger-strong strong {
  color: #dc2626;
}

.summary-card.danger-strong {
  background: linear-gradient(135deg, rgba(254, 242, 242, 0.96), rgba(255, 255, 255, 0.92));
  border-color: rgba(248, 113, 113, 0.32);
}

.summary-card.amber strong {
  color: #b45309;
}

.summary-card.ocean strong {
  color: #0369a1;
}

.summary-card.violet strong {
  color: #7c3aed;
}

.focus-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
}

.focus-card {
  padding: 18px;
  border-radius: 20px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  background: rgba(255, 255, 255, 0.9);
  box-shadow: 0 16px 36px rgba(15, 23, 42, 0.05);
}

.focus-card span,
.focus-card small {
  display: block;
}

.focus-card span {
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.08em;
}

.focus-card strong {
  display: block;
  margin: 10px 0 6px;
  color: #0f172a;
  font-size: 19px;
  line-height: 1.45;
}

.focus-card small {
  color: #64748b;
  line-height: 1.6;
}

.focus-card.danger {
  background: linear-gradient(135deg, rgba(254, 242, 242, 0.98), rgba(255, 255, 255, 0.94));
}

.focus-card.amber {
  background: linear-gradient(135deg, rgba(255, 251, 235, 0.98), rgba(255, 255, 255, 0.94));
}

.focus-card.ocean {
  background: linear-gradient(135deg, rgba(240, 249, 255, 0.98), rgba(255, 255, 255, 0.94));
}

.alert-layout {
  display: grid;
  grid-template-columns: 340px minmax(0, 1fr);
  gap: 18px;
  align-items: start;
}

.rule-panel,
.event-panel {
  padding: 18px;
  border: 1px solid rgba(148, 163, 184, 0.18);
  border-radius: 22px;
  background: rgba(255, 255, 255, 0.9);
  box-shadow: 0 16px 36px rgba(15, 23, 42, 0.05);
}

.panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.panel-head h3 {
  margin: 0;
  color: #0f172a;
  font-size: 20px;
}

.panel-head p {
  margin: 6px 0 0;
  color: #64748b;
  font-size: 13px;
}

.rule-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.rule-card {
  padding: 14px;
  border: 1px solid rgba(59, 130, 246, 0.14);
  border-radius: 18px;
  background:
    radial-gradient(circle at 100% 0%, rgba(56, 189, 248, 0.08), transparent 34%),
    linear-gradient(180deg, #ffffff, #f9fbff);
}

.rule-card-head,
.rule-actions,
.detail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.rule-card-head strong {
  color: #0f172a;
}

.rule-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 10px;
  margin-top: 8px;
  color: #64748b;
  font-size: 12px;
}

.rule-config {
  margin-top: 10px;
  color: #334155;
  font-size: 13px;
  line-height: 1.6;
}

.rule-actions {
  justify-content: flex-end;
  margin-top: 8px;
}

.filter-bar {
  display: grid;
  grid-template-columns: minmax(220px, 1.6fr) repeat(5, minmax(120px, 1fr)) auto auto;
  gap: 12px;
  align-items: center;
  margin-bottom: 12px;
}

.quick-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 14px;
}

.quick-pill {
  padding: 8px 12px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  border-radius: 999px;
  background: rgba(8, 15, 28, 0.86);
  color: var(--text-primary);
  cursor: pointer;
  transition:
    transform 0.2s ease,
    box-shadow 0.2s ease,
    border-color 0.2s ease;
}

.quick-pill:hover {
  transform: translateY(-1px);
  box-shadow: 0 10px 22px rgba(2, 8, 23, 0.22);
}

.quick-pill.accent {
  border-color: rgba(13, 148, 136, 0.24);
  background: #ecfeff;
  color: #0f766e;
}

.quick-pill.danger,
.quick-pill.critical {
  border-color: rgba(248, 113, 113, 0.24);
  background: #fef2f2;
  color: #b91c1c;
}

.quick-pill.amber {
  border-color: rgba(245, 158, 11, 0.28);
  background: #fffbeb;
  color: #b45309;
}

.quick-pill.ocean {
  border-color: rgba(14, 165, 233, 0.24);
  background: #f0f9ff;
  color: #0369a1;
}

.quick-pill.violet {
  border-color: rgba(124, 58, 237, 0.22);
  background: #f5f3ff;
  color: #6d28d9;
}

.quick-pill.neutral {
  border-color: rgba(148, 163, 184, 0.24);
}

.alert-table {
  overflow: hidden;
  border-radius: 18px;
}

:deep(.alert-row-emphasis) {
  --el-table-tr-bg-color: rgba(49, 17, 26, 0.78);
}

:deep(.alert-row-warning) {
  --el-table-tr-bg-color: rgba(49, 34, 17, 0.76);
}

.event-primary {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.event-topline {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.event-primary strong {
  color: #0f172a;
  line-height: 1.4;
}

.event-primary p,
.summary-snippet {
  margin: 0;
  color: #64748b;
  line-height: 1.65;
}

.detail-shell {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.detail-head {
  flex-direction: column;
  align-items: flex-start;
}

.detail-head-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.detail-head strong {
  color: #0f172a;
  font-size: 18px;
}

.detail-section,
.detail-item {
  padding: 14px;
  border: 1px solid rgba(148, 163, 184, 0.18);
  border-radius: 16px;
  background: rgba(248, 250, 252, 0.78);
}

.detail-section span,
.detail-item span,
.payload-panel span {
  display: block;
  margin-bottom: 6px;
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.06em;
}

.detail-section strong,
.detail-item strong,
.detail-section p {
  margin: 0;
  color: #0f172a;
}

.detail-section p {
  margin-top: 6px;
  line-height: 1.7;
}

.detail-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.payload-panel {
  padding: 14px;
  border-radius: 16px;
  background: linear-gradient(180deg, rgba(8, 15, 28, 0.98), rgba(7, 14, 26, 0.96));
  border: 1px solid rgba(148, 163, 184, 0.14);
}

.payload-panel pre {
  overflow: auto;
  margin: 0;
  color: #f8fafc;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}

@media (max-width: 1280px) {
  .summary-grid,
  .focus-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .alert-layout {
    grid-template-columns: 1fr;
  }

  .filter-bar {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 760px) {
  .alert-hero {
    flex-direction: column;
  }

  .hero-actions {
    justify-content: flex-start;
    flex-wrap: wrap;
  }

  .summary-grid,
  .focus-strip,
  .filter-bar,
  .detail-grid {
    grid-template-columns: 1fr;
  }
}
</style>
