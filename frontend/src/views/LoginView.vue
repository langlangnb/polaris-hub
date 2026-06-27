<script setup lang="ts">
import { reactive } from "vue";
import { useRouter } from "vue-router";

import { useAuthStore } from "../stores/auth";

const router = useRouter();
const authStore = useAuthStore();
const form = reactive({
  username: "admin",
  password: "ChangeMe123!",
});

const submit = async () => {
  await authStore.login(form.username, form.password);
  router.push("/dashboard");
};
</script>

<template>
  <div class="login-page">
    <div class="login-card">
      <p class="login-kicker">SUB2API CONTROL DECK</p>
      <h1>Sub2API 管理系统</h1>
      <p class="login-copy">统一管理客户、倍率、告警与号池调度。深色科技风控制台，登录后即可进入实时面板。</p>
      <el-form label-position="top">
        <el-form-item label="用户名">
          <el-input v-model="form.username" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="form.password" type="password" show-password />
        </el-form-item>
        <el-button type="primary" class="w-full" @click="submit">登录</el-button>
      </el-form>
    </div>
  </div>
</template>
