<script setup lang="ts">
import { computed, reactive, watch } from "vue";
import { ElMessage } from "element-plus";

import {
  createDefaultPoolDispatchWeights,
  normalizePoolDispatchWeights,
  type PoolDispatchPolicy,
  type PoolDispatchWeights,
  type PoolSource,
  type PoolSourcePayload,
} from "../api/pool";

type DrawerForm = {
  name: string;
  platform: string;
  host: string;
  port: number;
  dbname: string;
  username: string;
  password: string;
  sslmode: string;
  connect_timeout_seconds: number;
  is_enabled: boolean;
  default_policy: PoolDispatchPolicy;
};

const props = defineProps<{
  modelValue: boolean;
  initialValue?: Partial<PoolSource> | null;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "submit", value: PoolSourcePayload): void;
}>();

const createDefaultPolicy = (): PoolDispatchPolicy => ({
  auto_circuit_enabled: true,
  recover_after_minutes: 10,
  slow_alert_threshold_ms: 20000,
  slow_alert_count_threshold: 4,
  circuit_threshold_ms: 50000,
  is_weight_override_enabled: false,
  ...createDefaultPoolDispatchWeights(),
});

const createDefaultForm = (): DrawerForm => ({
  name: "",
  platform: "sub2api_db",
  host: "",
  port: 5432,
  dbname: "sub2api",
  username: "postgres",
  password: "",
  sslmode: "disable",
  connect_timeout_seconds: 8,
  is_enabled: true,
  default_policy: createDefaultPolicy(),
});

const form = reactive<DrawerForm>(createDefaultForm());

const defaultWeightFields: Array<{
  key: keyof PoolDispatchWeights;
  label: string;
  hint: string;
  min: number;
  max: number;
  step: number;
}> = [
  { key: "speed_weight", label: "速度权重", hint: "首 Token 快慢", min: 0, max: 100, step: 1 },
  { key: "stability_weight", label: "稳定权重", hint: "慢请求与错误率", min: 0, max: 100, step: 1 },
  { key: "capacity_weight", label: "容量权重", hint: "并发与负载余量", min: 0, max: 100, step: 1 },
  { key: "cost_weight", label: "成本权重", hint: "倍率越低越占优", min: 0, max: 100, step: 1 },
  { key: "priority_weight", label: "优先级权重", hint: "人工业务倾斜", min: 0, max: 100, step: 1 },
  { key: "maturity_weight", label: "成熟度权重", hint: "近 1 天跑量成熟度", min: 0, max: 100, step: 1 },
  { key: "manual_weight_bias", label: "人工偏置", hint: "整体加权倍率", min: 0, max: 5, step: 0.05 },
];

const weightTotal = computed(
  () =>
    Number(form.default_policy.speed_weight || 0) +
    Number(form.default_policy.stability_weight || 0) +
    Number(form.default_policy.capacity_weight || 0) +
    Number(form.default_policy.cost_weight || 0) +
    Number(form.default_policy.priority_weight || 0) +
    Number(form.default_policy.maturity_weight || 0),
);

watch(
  () => props.initialValue,
  (value) => {
    const base = createDefaultForm();
    if (!value) {
      Object.assign(form, base);
      form.default_policy = createDefaultPolicy();
      return;
    }

    const weightValues = normalizePoolDispatchWeights(value);
    const initialDefaultPolicy = value.default_policy || {};
    Object.assign(form, base, value, {
      password: "",
      default_policy: {
        ...createDefaultPolicy(),
        ...initialDefaultPolicy,
        ...weightValues,
      },
    });
  },
  { immediate: true },
);

const onSubmit = () => {
  if (!form.name.trim()) {
    ElMessage.error("请填写号池源名称");
    return;
  }
  if (!form.host.trim()) {
    ElMessage.error("请填写数据库 Host");
    return;
  }
  if (!form.dbname.trim()) {
    ElMessage.error("请填写数据库名");
    return;
  }
  if (!form.username.trim()) {
    ElMessage.error("请填写数据库账号");
    return;
  }
  if (!props.initialValue?.id && !String(form.password || "").trim()) {
    ElMessage.error("新建号池源时请填写数据库密码");
    return;
  }
  if (weightTotal.value <= 0) {
    ElMessage.error("六个默认权重之和必须大于 0");
    return;
  }

  const payload: PoolSourcePayload = {
    name: form.name.trim(),
    platform: form.platform,
    host: form.host.trim(),
    port: Number(form.port),
    dbname: form.dbname.trim(),
    username: form.username.trim(),
    password: String(form.password || "").trim() || undefined,
    sslmode: form.sslmode,
    connect_timeout_seconds: Number(form.connect_timeout_seconds),
    is_enabled: !!form.is_enabled,
    default_policy: {
      ...form.default_policy,
    },
  };

  emit("submit", payload);
};

const resetWeights = () => {
  form.default_policy = {
    ...form.default_policy,
    ...createDefaultPoolDispatchWeights(),
  };
};
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    title="号池 PostgreSQL 数据源"
    size="620px"
    @close="emit('update:modelValue', false)"
  >
    <div class="drawer-layout">
      <section class="drawer-section">
        <div class="section-head">
          <div>
            <h3>连接信息</h3>
            <p>连接远端号池数据库的基础参数。</p>
          </div>
          <el-tag type="info">{{ form.platform }}</el-tag>
        </div>
        <el-form label-width="120px">
          <el-form-item label="名称">
            <el-input v-model="form.name" />
          </el-form-item>
          <el-form-item label="Host">
            <el-input v-model="form.host" />
          </el-form-item>
          <el-form-item label="端口">
            <el-input-number v-model="form.port" :min="1" :max="65535" />
          </el-form-item>
          <el-form-item label="数据库名">
            <el-input v-model="form.dbname" />
          </el-form-item>
          <el-form-item label="账号">
            <el-input v-model="form.username" />
          </el-form-item>
          <el-form-item label="密码">
            <el-input
              v-model="form.password"
              type="password"
              show-password
              placeholder="编辑时留空表示不修改"
            />
          </el-form-item>
          <el-form-item label="SSL 模式">
            <el-select v-model="form.sslmode">
              <el-option label="disable" value="disable" />
              <el-option label="require" value="require" />
            </el-select>
          </el-form-item>
          <el-form-item label="连接超时(秒)">
            <el-input-number v-model="form.connect_timeout_seconds" :min="3" :max="60" />
          </el-form-item>
          <el-form-item label="启用">
            <el-switch v-model="form.is_enabled" />
          </el-form-item>
        </el-form>
      </section>

      <section class="drawer-section weights-section">
        <div class="section-head">
          <div>
            <h3>默认权重策略</h3>
            <p>该号池源内账号的默认综合调度权重，后端支持后会直接生效。</p>
          </div>
          <div class="weight-actions">
            <span class="weight-total">权重和 {{ weightTotal }}</span>
            <el-button link type="primary" @click="resetWeights">恢复默认</el-button>
          </div>
        </div>

        <div class="policy-quick-row">
          <el-tag type="success">自动熔断 {{ form.default_policy.auto_circuit_enabled ? "开启" : "关闭" }}</el-tag>
          <span>恢复 {{ form.default_policy.recover_after_minutes }} 分钟</span>
          <span>慢请求阈值 {{ form.default_policy.slow_alert_threshold_ms }}ms</span>
          <span>熔断阈值 {{ form.default_policy.circuit_threshold_ms }}ms</span>
        </div>

        <div class="weights-grid">
          <div v-for="field in defaultWeightFields" :key="field.key" class="weight-card">
            <div class="weight-card-title">
              <strong>{{ field.label }}</strong>
              <span>{{ field.hint }}</span>
            </div>
            <el-input-number
              v-model="form.default_policy[field.key]"
              :min="field.min"
              :max="field.max"
              :step="field.step"
              :precision="field.step < 1 ? 2 : 0"
              controls-position="right"
            />
          </div>
        </div>
      </section>
    </div>

    <template #footer>
      <div class="drawer-footer">
        <el-button @click="emit('update:modelValue', false)">取消</el-button>
        <el-button type="primary" @click="onSubmit">保存</el-button>
      </div>
    </template>
  </el-drawer>
</template>

<style scoped>
.drawer-layout {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.drawer-section {
  padding: 18px;
  border: 1px solid #d9e5f2;
  border-radius: 20px;
  background:
    radial-gradient(circle at 100% 0%, rgba(20, 184, 166, 0.08), transparent 36%),
    rgba(255, 255, 255, 0.92);
}

.section-head {
  display: flex;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 16px;
}

.section-head h3 {
  margin: 0;
  color: var(--pool-text-title, #e5f1ff);
  font-size: 18px;
}

.section-head p {
  margin: 6px 0 0;
  color: var(--pool-text-body, #c7d9eb);
  font-size: 13px;
  line-height: 1.6;
}

.weights-section {
  background:
    radial-gradient(circle at 0% 0%, rgba(14, 165, 233, 0.08), transparent 34%),
    linear-gradient(180deg, rgba(248, 252, 255, 0.96), rgba(255, 255, 255, 0.96));
}

.weight-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.weight-total {
  color: var(--pool-text-accent, #92ecff);
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
}

.policy-quick-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin-bottom: 14px;
  color: var(--pool-text-subtle, #a5bed7);
  font-size: 12px;
}

.weights-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.weight-card {
  padding: 14px;
  border: 1px solid #dbe8f3;
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.94);
}

.weight-card-title {
  margin-bottom: 12px;
}

.weight-card-title strong {
  display: block;
  color: var(--pool-text-title, #e5f1ff);
  font-size: 14px;
}

.weight-card-title span {
  display: block;
  margin-top: 4px;
  color: var(--pool-text-body, #c7d9eb);
  font-size: 12px;
  line-height: 1.5;
}

.drawer-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

@media (max-width: 720px) {
  .weights-grid {
    grid-template-columns: 1fr;
  }

  .section-head {
    flex-direction: column;
  }

  .weight-actions {
    justify-content: space-between;
  }
}
</style>
