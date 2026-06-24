import http from "./http";

const GROUP_RATE_TIMEOUT_MS = 45_000;

export const listCurrentGroupRates = async () =>
  (await http.get("/group-rates/current", { timeout: GROUP_RATE_TIMEOUT_MS })).data;
export const listGroupRateHistory = async () =>
  (await http.get("/group-rates/history", { timeout: GROUP_RATE_TIMEOUT_MS })).data;
export const getGroupRateDiff = async (sourceId: number) =>
  (await http.get(`/group-rates/sources/${sourceId}/diff`, { timeout: GROUP_RATE_TIMEOUT_MS })).data;
export const syncAllGroupRates = async (force = false) =>
  (await http.post("/group-rates/sync-now", null, { params: { force }, timeout: GROUP_RATE_TIMEOUT_MS })).data;
