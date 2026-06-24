import { defineStore } from "pinia";

import http from "../api/http";

export const useAuthStore = defineStore("auth", {
  state: () => ({
    token: localStorage.getItem("admin_token") || "",
    username: "admin",
  }),
  actions: {
    async login(username: string, password: string) {
      const response = await http.post("/auth/login", { username, password });
      this.token = response.data.access_token;
      localStorage.setItem("admin_token", this.token);
    },
    logout() {
      this.token = "";
      localStorage.removeItem("admin_token");
    },
  },
});
