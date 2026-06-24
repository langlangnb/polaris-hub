import axios from "axios";
import { ElMessage } from "element-plus";

const baseUrl = import.meta.env.VITE_API_BASE_URL || "/api";

const http = axios.create({
  baseURL: baseUrl,
  timeout: 15000,
});

let authExpiredRedirecting = false;

http.interceptors.request.use((config) => {
  config.baseURL = baseUrl;
  const token = localStorage.getItem("admin_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

http.interceptors.response.use(
  (response) => response,
  async (error) => {
    const status = error?.response?.status;
    const requestUrl = String(error?.config?.url || "");
    const isLoginRequest = requestUrl.includes("/auth/login");
    const isTimeoutError =
      error?.code === "ECONNABORTED" ||
      String(error?.message || "").toLowerCase().includes("timeout");

    if (isTimeoutError && !error?.response) {
      error.message = "本地等待后端响应超时，请稍后重试；当前已保留缓存数据";
    }

    if (status === 401 && !isLoginRequest) {
      localStorage.removeItem("admin_token");
      if (!authExpiredRedirecting) {
        authExpiredRedirecting = true;
        ElMessage.warning("登录状态已失效，请重新登录");
        if (window.location.pathname !== "/login") {
          window.location.replace("/login");
        }
        window.setTimeout(() => {
          authExpiredRedirecting = false;
        }, 1500);
      }
    }

    return Promise.reject(error);
  },
);

export default http;
