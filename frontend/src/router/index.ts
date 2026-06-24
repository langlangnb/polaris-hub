import { createRouter, createWebHistory } from "vue-router";

import AdminLayout from "../layouts/AdminLayout.vue";
import AlertCenterView from "../views/AlertCenterView.vue";
import CustomerDetailView from "../views/CustomerDetailView.vue";
import CustomerListView from "../views/CustomerListView.vue";
import DashboardView from "../views/DashboardView.vue";
import DataSourceListView from "../views/DataSourceListView.vue";
import GroupRateMonitorView from "../views/GroupRateMonitorView.vue";
import LoginView from "../views/LoginView.vue";
import PoolAccountsView from "../views/PoolAccountsView.vue";
import PoolDashboardView from "../views/PoolDashboardView.vue";
import PoolEventsView from "../views/PoolEventsView.vue";
import PoolRankingsView from "../views/PoolRankingsView.vue";
import SyncLogView from "../views/SyncLogView.vue";
import TagRuleView from "../views/TagRuleView.vue";

const routes = [
  {
    path: "/login",
    component: LoginView,
  },
  {
    path: "/",
    component: AdminLayout,
    children: [
      { path: "", redirect: "/dashboard" },
      { path: "/dashboard", component: DashboardView },
      { path: "/data-sources", component: DataSourceListView },
      { path: "/customers", component: CustomerListView },
      { path: "/customers/:id", component: CustomerDetailView },
      { path: "/tags", component: TagRuleView },
      { path: "/alerts", component: AlertCenterView },
      { path: "/group-rates", component: GroupRateMonitorView },
      { path: "/pool-dashboard", component: PoolDashboardView },
      { path: "/pool-accounts", component: PoolAccountsView },
      { path: "/pool-rankings", component: PoolRankingsView },
      { path: "/pool-events", component: PoolEventsView },
      { path: "/sync-logs", component: SyncLogView },
    ],
  },
];

const router = createRouter({
  history: createWebHistory(),
  routes,
});

router.beforeEach((to) => {
  const token = localStorage.getItem("admin_token");
  if (to.path !== "/login" && !token) {
    return "/login";
  }
  if (to.path === "/login" && token) {
    return "/dashboard";
  }
  return true;
});

export default router;
