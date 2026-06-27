<script setup lang="ts">
const navGroups = [
  {
    title: "运营总览",
    items: [
      { path: "/dashboard", label: "仪表盘" },
      { path: "/data-sources", label: "数据源管理" },
      { path: "/customers", label: "客户列表" },
      { path: "/alerts", label: "告警中心" },
    ],
  },
  {
    title: "倍率与规则",
    items: [
      { path: "/group-rates", label: "倍率监控" },
      { path: "/tags", label: "标签规则" },
      { path: "/sync-logs", label: "同步日志" },
    ],
  },
  {
    title: "号池调度",
    items: [
      { path: "/pool-dashboard", label: "号池总览" },
      { path: "/pool-accounts", label: "号池账号" },
      { path: "/pool-rankings", label: "首Token排行" },
      { path: "/pool-events", label: "调度事件" },
    ],
  },
];
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <div class="brand">Sub2API Control Deck</div>
      <el-scrollbar height="calc(100vh - 110px)">
        <div v-for="group in navGroups" :key="group.title" class="nav-group">
          <div class="nav-group-title">{{ group.title }}</div>
          <el-menu :default-active="$route.path" router class="menu">
            <el-menu-item v-for="item in group.items" :key="item.path" :index="item.path">
              {{ item.label }}
            </el-menu-item>
          </el-menu>
        </div>
      </el-scrollbar>
    </aside>
    <main class="main-panel">
      <header class="topbar">
        <div>
          <div class="topbar-title">{{ $route.meta?.title || "管理后台" }}</div>
          <div class="topbar-subtitle">深色科技风控制台 · 实时同步 · 高效响应</div>
        </div>
        <div class="topbar-actions">
          <span class="topbar-pill">页面：{{ $route.meta?.title || "管理后台" }}</span>
        </div>
      </header>
      <section class="content">
        <router-view />
      </section>
    </main>
  </div>
</template>
