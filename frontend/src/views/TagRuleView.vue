<script setup lang="ts">
import { computed, onMounted, ref } from "vue";

import { listTagRules, listTags } from "../api/tags";

const tags = ref<Array<Record<string, unknown>>>([]);
const rules = ref<Array<Record<string, unknown>>>([]);
const loading = ref(false);

const load = async () => {
  loading.value = true;
  try {
    tags.value = await listTags();
    rules.value = await listTagRules();
  } finally {
    loading.value = false;
  }
};

const enabledTagCount = computed(() => tags.value.filter((item) => Boolean(item.is_enabled)).length);
const enabledRuleCount = computed(() => rules.value.filter((item) => Boolean(item.is_enabled)).length);
const manualTagCount = computed(() => tags.value.filter((item) => item.tag_source === "manual").length);
const autoRuleCount = computed(() => rules.value.filter((item) => Boolean(item.description)).length);

onMounted(load);
</script>

<template>
  <div class="tag-rule-page">
    <section class="page-header ops-hero tag-rule-hero">
      <div class="ops-hero__main">
        <span class="ops-hero__eyebrow">Tag Logic Control</span>
        <div>
          <h2>标签规则</h2>
          <p>统一维护客户标签定义与自动规则，方便把“大客户、充值多、消费多、中转站客户”等识别逻辑沉淀成策略。</p>
        </div>
        <div class="ops-inline-pills">
          <span class="ops-mini-pill">标签 {{ tags.length }}</span>
          <span class="ops-mini-pill">规则 {{ rules.length }}</span>
          <span class="ops-mini-pill">启用标签 {{ enabledTagCount }}</span>
          <span class="ops-mini-pill">启用规则 {{ enabledRuleCount }}</span>
        </div>
      </div>
      <div class="ops-hero__aside">
        <div class="ops-hero__metric">
          <strong>{{ enabledTagCount }}</strong>
          <span>生效标签</span>
          <small>当前可参与展示与标记的标签数</small>
        </div>
        <div class="ops-hero__metric">
          <strong>{{ enabledRuleCount }}</strong>
          <span>生效规则</span>
          <small>当前自动命中与释放所依赖的规则数</small>
        </div>
      </div>
    </section>

    <section class="card-grid ops-kpi-grid tag-rule-summary-grid">
      <div class="stat-card ops-kpi-card tone-accent">
        <span class="stat-label">标签定义</span>
        <div class="stat-value">{{ tags.length }}</div>
        <p class="ops-kpi-card__hint">系统标签与自定义标签的总量。</p>
      </div>
      <div class="stat-card ops-kpi-card tone-good">
        <span class="stat-label">已启用标签</span>
        <div class="stat-value">{{ enabledTagCount }}</div>
        <p class="ops-kpi-card__hint">这些标签会参与客户展示和命中结果。</p>
      </div>
      <div class="stat-card ops-kpi-card tone-warning">
        <span class="stat-label">手动来源标签</span>
        <div class="stat-value">{{ manualTagCount }}</div>
        <p class="ops-kpi-card__hint">人工补充与临时操作常用标签数量。</p>
      </div>
      <div class="stat-card ops-kpi-card tone-danger">
        <span class="stat-label">规则条目</span>
        <div class="stat-value">{{ rules.length }}</div>
        <p class="ops-kpi-card__hint">自动识别、释放与优先级判断的总规则数。</p>
      </div>
      <div class="stat-card ops-kpi-card tone-subtle">
        <span class="stat-label">带说明规则</span>
        <div class="stat-value">{{ autoRuleCount }}</div>
        <p class="ops-kpi-card__hint">便于排查 DSL 配置意图与覆盖范围。</p>
      </div>
    </section>

    <section class="split-grid split-grid--wide tag-rule-grid">
      <section class="panel-card panel-card--accent tag-board">
        <div class="ops-board__head">
          <div class="ops-board__title">
            <h3>标签定义清单</h3>
            <p>查看标签代码、名称、来源与启用状态，作为所有客户标记的基础字典。</p>
          </div>
          <div class="ops-board__meta">
            <span class="ops-mini-pill">总数 {{ tags.length }}</span>
            <span class="ops-mini-pill">启用 {{ enabledTagCount }}</span>
          </div>
        </div>

        <div class="table-shell table-shell--flush">
          <el-table v-loading="loading" :data="tags" border>
            <el-table-column prop="code" label="代码" min-width="160" />
            <el-table-column prop="name" label="名称" min-width="140" />
            <el-table-column prop="tag_source" label="来源" width="120" />
            <el-table-column label="启用" width="100">
              <template #default="{ row }">
                <el-tag :type="row.is_enabled ? 'success' : 'info'">
                  {{ row.is_enabled ? "启用" : "停用" }}
                </el-tag>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </section>

      <section class="panel-card panel-card--accent tag-board">
        <div class="ops-board__head">
          <div class="ops-board__title">
            <h3>规则列表</h3>
            <p>查看规则优先级、启用状态与说明，确认 DSL 是否覆盖到当前标签判定需求。</p>
          </div>
          <div class="ops-board__meta">
            <span class="ops-mini-pill">总数 {{ rules.length }}</span>
            <span class="ops-mini-pill">启用 {{ enabledRuleCount }}</span>
          </div>
        </div>

        <div class="table-shell table-shell--flush">
          <el-table v-loading="loading" :data="rules" border>
            <el-table-column prop="tag_definition_id" label="标签 ID" width="100" />
            <el-table-column prop="priority" label="优先级" width="100" />
            <el-table-column label="启用" width="100">
              <template #default="{ row }">
                <el-tag :type="row.is_enabled ? 'success' : 'info'">
                  {{ row.is_enabled ? "启用" : "停用" }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="description" label="说明" min-width="220" show-overflow-tooltip />
          </el-table>
        </div>
      </section>
    </section>
  </div>
</template>

<style scoped>
.tag-rule-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.tag-rule-grid {
  align-items: stretch;
}

.tag-board {
  padding: 18px;
}

.split-grid--wide {
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.05fr);
}

@media (max-width: 960px) {
  .split-grid--wide {
    grid-template-columns: 1fr;
  }
}
</style>
