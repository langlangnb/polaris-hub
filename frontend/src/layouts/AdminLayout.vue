<template>
  <div class="app-shell">
    <aside class="sidebar">
      <div class="brand">Sub2API 管理系统</div>
      <el-menu :default-active="$route.path" router class="menu">
        <el-menu-item index="/dashboard">仪表盘</el-menu-item>
        <el-menu-item index="/data-sources">数据源管理</el-menu-item>
        <el-menu-item index="/customers">客户列表</el-menu-item>
        <el-menu-item index="/tags">标签规则</el-menu-item>
        <el-menu-item index="/alerts">告警中心</el-menu-item>
        <el-menu-item index="/group-rates">倍率监控</el-menu-item>
        <el-menu-item index="/pool-dashboard">号池总览</el-menu-item>
        <el-menu-item index="/pool-accounts">号池账号</el-menu-item>
        <el-menu-item index="/pool-rankings">首Token排行</el-menu-item>
        <el-menu-item index="/pool-events">调度事件</el-menu-item>
        <el-menu-item index="/sync-logs">同步日志</el-menu-item>
      </el-menu>
    </aside>
    <main class="main-panel">
      <header class="topbar">
        <div>{{ $route.meta?.title || "管理后台" }}</div>
      </header>
      <section class="content">
        <router-view />
      </section>
    </main>
  </div>
</template>
