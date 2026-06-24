import http from "./http";

export const listSyncLogs = async (params: Record<string, unknown>) =>
  (await http.get("/sync-logs", { params })).data;
