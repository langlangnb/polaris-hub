<script setup lang="ts">
defineProps<{
  tags: Array<Record<string, unknown>>;
}>();
</script>

<template>
  <div class="tag-list">
    <el-tag v-for="(tag, index) in tags" :key="index" class="tag-item">
      {{ tag.name || tag.code || "标签" }}
    </el-tag>
  </div>
</template>
