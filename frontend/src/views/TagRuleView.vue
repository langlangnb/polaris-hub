<script setup lang="ts">
import { onMounted, ref } from "vue";

import { listTagRules, listTags } from "../api/tags";

const tags = ref<Array<Record<string, unknown>>>([]);
const rules = ref<Array<Record<string, unknown>>>([]);

onMounted(async () => {
  tags.value = await listTags();
  rules.value = await listTagRules();
});
</script>

<template>
  <div class="split-grid">
    <section>
      <div class="page-header">
        <h2>标签定义</h2>
        <p>预置系统标签与自定义标签。</p>
      </div>
      <el-table :data="tags" border>
        <el-table-column prop="code" label="代码" />
        <el-table-column prop="name" label="名称" />
        <el-table-column prop="tag_source" label="来源" />
        <el-table-column prop="is_enabled" label="启用" />
      </el-table>
    </section>
    <section>
      <div class="page-header">
        <h2>规则列表</h2>
        <p>自动标签规则 DSL。</p>
      </div>
      <el-table :data="rules" border>
        <el-table-column prop="tag_definition_id" label="标签 ID" />
        <el-table-column prop="priority" label="优先级" />
        <el-table-column prop="is_enabled" label="启用" />
        <el-table-column prop="description" label="说明" />
      </el-table>
    </section>
  </div>
</template>
