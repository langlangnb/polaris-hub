<script setup lang="ts">
import { computed, reactive, watch } from "vue";
import { ElMessage } from "element-plus";

const props = defineProps<{
  modelValue: boolean;
  initialValue?: Record<string, unknown> | null;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "submit", value: Record<string, unknown>, ruleId?: number): void;
}>();

const createDefaultForm = () => ({
  name: "",
  trigger_type: "upstream_low_balance",
  severity: "warning",
  cooldown_minutes: 30,
  is_enabled: true,
  channel_type: "in_app",
  webhook_url: "",
  target_scope_json: {},
  threshold: 5,
  remain_days_threshold: 1,
  prediction_days: 3,
});

const form = reactive(createDefaultForm());

const triggerOptions = [
  { label: "上游余额不足", value: "upstream_low_balance" },
  { label: "客户余额为 0", value: "zero_balance" },
  { label: "客户固定阈值", value: "fixed_threshold" },
  { label: "客户预测不足", value: "predicted_depletion" },
  { label: "上游倍率变化", value: "rate_change" },
  { label: "同步失败", value: "sync_failure" },
];

const isEditing = computed(() => Boolean(props.initialValue?.id));
const isWebhook = computed(() => form.channel_type === "webhook");
const isFixedThreshold = computed(() => form.trigger_type === "fixed_threshold");
const isPredictedDepletion = computed(() => form.trigger_type === "predicted_depletion");
const isUpstreamLowBalance = computed(() => form.trigger_type === "upstream_low_balance");

const triggerHint = computed(() => {
  if (isUpstreamLowBalance.value) {
    return "基于上游数据源已缓存的实时余额告警，不额外阻塞页面请求。";
  }
  if (isFixedThreshold.value) {
    return "当客户当前余额低于固定阈值时触发。";
  }
  if (isPredictedDepletion.value) {
    return "基于近 N 天平均消耗预测剩余可用天数。";
  }
  if (form.trigger_type === "rate_change") {
    return "当分组倍率与上一条快照不同就触发。";
  }
  if (form.trigger_type === "sync_failure") {
    return "当同步日志中出现失败记录时触发。";
  }
  return "当客户余额归零时触发。";
});

watch(
  () => props.initialValue,
  (value) => {
    Object.assign(form, createDefaultForm());
    if (!value) return;

    const config = (value.config_json as Record<string, unknown> | undefined) || {};
    const channel = (value.channel_json as Record<string, unknown> | undefined) || {};
    Object.assign(form, {
      name: String(value.name ?? ""),
      trigger_type: String(value.trigger_type ?? "upstream_low_balance"),
      severity: String(value.severity ?? "warning"),
      cooldown_minutes: Number(value.cooldown_minutes ?? 30),
      is_enabled: Boolean(value.is_enabled ?? true),
      channel_type: String(channel.type ?? "in_app"),
      webhook_url: String(channel.webhook_url ?? ""),
      target_scope_json: (value.target_scope_json as Record<string, unknown> | undefined) || {},
      threshold: Number(config.threshold ?? 5),
      remain_days_threshold: Number(config.remain_days_threshold ?? 1),
      prediction_days: Number(config.days ?? 3),
    });
  },
  { immediate: true },
);

watch(
  () => form.trigger_type,
  (value) => {
    if (value === "upstream_low_balance" && !form.name.trim()) {
      form.name = "上游余额不足提醒";
    }
  },
);

const onSubmit = () => {
  if (!form.name.trim()) {
    ElMessage.error("请填写规则名称");
    return;
  }
  if (isWebhook.value && !form.webhook_url.trim()) {
    ElMessage.error("Webhook 模式下请填写 Webhook 地址");
    return;
  }
  if ((isFixedThreshold.value || isUpstreamLowBalance.value) && Number(form.threshold) < 0) {
    ElMessage.error("阈值不能小于 0");
    return;
  }
  if (isPredictedDepletion.value && Number(form.prediction_days) <= 0) {
    ElMessage.error("预测天数必须大于 0");
    return;
  }

  const config_json: Record<string, unknown> = {};
  if (isFixedThreshold.value || isUpstreamLowBalance.value) {
    config_json.threshold = Number(form.threshold);
  }
  if (isPredictedDepletion.value) {
    config_json.days = Number(form.prediction_days);
    config_json.remain_days_threshold = Number(form.remain_days_threshold);
  }

  emit(
    "submit",
    {
      name: form.name.trim(),
      trigger_type: form.trigger_type,
      severity: form.severity,
      cooldown_minutes: Number(form.cooldown_minutes),
      is_enabled: form.is_enabled,
      target_scope_json: form.target_scope_json,
      config_json,
      channel_json: {
        type: form.channel_type,
        ...(isWebhook.value ? { webhook_url: form.webhook_url.trim() } : {}),
      },
    },
    props.initialValue?.id ? Number(props.initialValue.id) : undefined,
  );
};
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    :title="isEditing ? '编辑告警规则' : '新增告警规则'"
    width="620px"
    @close="emit('update:modelValue', false)"
  >
    <div class="alert-rule-shell">
      <div class="alert-rule-hero">
        <div>
          <p class="eyebrow">ALERT RULE BUILDER</p>
          <strong>{{ triggerOptions.find((item) => item.value === form.trigger_type)?.label }}</strong>
        </div>
        <el-switch v-model="form.is_enabled" inline-prompt active-text="启用" inactive-text="停用" />
      </div>

      <el-alert :closable="false" type="info" show-icon :title="triggerHint" />

      <el-form label-width="118px" class="rule-form">
        <el-form-item label="规则名称">
          <el-input v-model="form.name" placeholder="例如：上游余额低于 5 告警" />
        </el-form-item>
        <el-form-item label="触发类型">
          <el-select v-model="form.trigger_type">
            <el-option
              v-for="item in triggerOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="严重级别">
          <el-select v-model="form.severity">
            <el-option label="critical" value="critical" />
            <el-option label="high" value="high" />
            <el-option label="warning" value="warning" />
            <el-option label="medium" value="medium" />
            <el-option label="low" value="low" />
          </el-select>
        </el-form-item>
        <el-form-item label="冷却分钟">
          <el-input-number v-model="form.cooldown_minutes" :min="1" :max="10080" />
        </el-form-item>

        <el-form-item v-if="isUpstreamLowBalance || isFixedThreshold" label="余额阈值">
          <el-input-number v-model="form.threshold" :min="0" :step="1" />
        </el-form-item>

        <template v-if="isPredictedDepletion">
          <el-form-item label="预测天数">
            <el-select v-model="form.prediction_days">
              <el-option label="近 1 天" :value="1" />
              <el-option label="近 3 天" :value="3" />
              <el-option label="近 7 天" :value="7" />
            </el-select>
          </el-form-item>
          <el-form-item label="剩余天数阈值">
            <el-input-number v-model="form.remain_days_threshold" :min="0" :step="0.5" />
          </el-form-item>
        </template>

        <el-form-item label="通知方式">
          <el-radio-group v-model="form.channel_type">
            <el-radio label="in_app">站内告警</el-radio>
            <el-radio label="webhook">Webhook</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="isWebhook" label="Webhook URL">
          <el-input v-model="form.webhook_url" placeholder="https://example.com/webhook" />
        </el-form-item>
      </el-form>
    </div>

    <template #footer>
      <div class="drawer-footer">
        <el-button @click="emit('update:modelValue', false)">取消</el-button>
        <el-button type="primary" @click="onSubmit">保存规则</el-button>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.alert-rule-shell {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.alert-rule-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 18px;
  border: 1px solid rgba(59, 130, 246, 0.15);
  border-radius: 18px;
  background:
    radial-gradient(circle at 12% 8%, rgba(14, 165, 233, 0.14), transparent 36%),
    linear-gradient(135deg, #f8fbff, #f2fff8);
}

.eyebrow {
  margin: 0 0 6px;
  color: #0284c7;
  font-size: 12px;
  font-weight: 900;
  letter-spacing: 0.14em;
}

.alert-rule-hero strong {
  color: #0f172a;
  font-size: 20px;
}

.rule-form :deep(.el-select),
.rule-form :deep(.el-input-number) {
  width: 100%;
}
</style>
