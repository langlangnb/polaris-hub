import http from "./http";

export const listAlerts = async (params: Record<string, unknown>) =>
  (await http.get("/alerts", { params })).data;

export const getAlertSummary = async () => (await http.get("/alerts/summary")).data;

export const resolveAlert = async (id: number) => (await http.post(`/alerts/${id}/resolve`)).data;

export const resendAlert = async (id: number) => (await http.post(`/alerts/${id}/resend`)).data;

export const listAlertRules = async () => (await http.get("/alert-rules")).data;

export const createAlertRule = async (payload: Record<string, unknown>) =>
  (await http.post("/alert-rules", payload)).data;

export const updateAlertRule = async (id: number, payload: Record<string, unknown>) =>
  (await http.put(`/alert-rules/${id}`, payload)).data;

export const deleteAlertRule = async (id: number) => (await http.delete(`/alert-rules/${id}`)).data;
