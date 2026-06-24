import http from "./http";

export const listDataSources = async () => (await http.get("/data-sources")).data;
export const createDataSource = async (payload: Record<string, unknown>) =>
  (await http.post("/data-sources", payload)).data;
export const updateDataSource = async (id: number, payload: Record<string, unknown>) =>
  (await http.put(`/data-sources/${id}`, payload)).data;
export const testDataSourceLogin = async (id: number) =>
  (await http.post(`/data-sources/${id}/test-login`)).data;
export const syncDataSourceNow = async (id: number) =>
  (await http.post(`/data-sources/${id}/sync-now`)).data;
export const fetchDataSourceBalances = async (sourceIds: number[], forceRefresh = false) =>
  (
    await http.post(
      "/data-sources/balances",
      { source_ids: sourceIds, force_refresh: forceRefresh },
      { timeout: 45000 },
    )
  ).data;
export const refreshDataSourceBalance = async (id: number) =>
  (await http.post(`/data-sources/${id}/balance`, null, { timeout: 45000 })).data;
