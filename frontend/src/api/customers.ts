import http from "./http";

export type CustomerRecord = {
  id: number;
  data_source_id: number;
  external_user_id: number;
  email: string;
  username: string | null;
  role: string;
  status: string;
  balance: number;
  total_recharged: number;
  concurrency_limit: number;
  current_concurrency: number;
  allowed_groups_json: unknown[] | Record<string, unknown> | null;
  last_active_at: string | null;
  last_used_at: string | null;
  today_actual_cost: number | null;
  total_actual_cost: number | null;
  avg_daily_cost_3d: number | null;
  predicted_remain_days: number | null;
  balance_health: string | null;
  created_at: string;
  updated_at: string;
};

export type CustomerListSummary = {
  healthy: number;
  low: number;
  warning: number;
  empty: number;
  active_today: number;
};

export type CustomerListResponse = {
  items: CustomerRecord[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  summary: CustomerListSummary;
};

export type CustomerBalanceSnapshot = {
  id: number;
  balance: number;
  total_recharged: number;
  captured_at: string;
};

export type CustomerUsageSnapshot = {
  id: number;
  today_actual_cost: number;
  total_actual_cost: number;
  by_platform_json: unknown[] | Record<string, unknown> | null;
  captured_at: string;
};

export type CustomerBalanceHistory = {
  id: number;
  external_record_id: number;
  code: string | null;
  type: string;
  value: number;
  status: string;
  used_by: number | null;
  used_at: string | null;
  created_at_remote: string | null;
  notes: string | null;
  captured_at: string;
};

export const listCustomers = async (params: Record<string, unknown>) =>
  (await http.get<CustomerListResponse>("/customers", { params })).data;

export const syncCustomersNow = async () => (await http.post("/customers/sync-now")).data;

export const getCustomer = async (id: number) =>
  (await http.get<CustomerRecord>(`/customers/${id}`)).data;

export const getCustomerBalanceSnapshots = async (id: number) =>
  (await http.get<CustomerBalanceSnapshot[]>(`/customers/${id}/balance-snapshots`)).data;

export const getCustomerUsageSnapshots = async (id: number) =>
  (await http.get<CustomerUsageSnapshot[]>(`/customers/${id}/usage-snapshots`)).data;

export const getCustomerBalanceHistory = async (id: number) =>
  (await http.get<CustomerBalanceHistory[]>(`/customers/${id}/balance-history`)).data;
