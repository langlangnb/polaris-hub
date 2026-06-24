<script setup lang="ts">
import { computed, reactive, watch } from "vue";
import { ElMessage } from "element-plus";

const ACCOUNT_PASSWORD_AUTH_MODE = "account_password";
const MANUAL_TOKEN_AUTH_MODE = "manual_token";

const props = defineProps<{
  modelValue: boolean;
  initialValue?: Record<string, unknown> | null;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "submit", value: Record<string, unknown>): void;
}>();

const createDefaultForm = () => ({
  name: "",
  source_kind: "upstream_rate",
  platform: "sub2api",
  base_url: "",
  auth_input_mode: ACCOUNT_PASSWORD_AUTH_MODE,
  username: "",
  password: "",
  manual_access_token: "",
  manual_session_cookie: "",
  manual_new_api_user: "",
  login_path_override: "",
  group_path_override: "",
  extra_login_payload_text: "",
  timezone: "Asia/Shanghai",
});

const form = reactive(createDefaultForm());

const isManualAuth = computed(() => form.auth_input_mode === MANUAL_TOKEN_AUTH_MODE);
const isSub2Api = computed(() => form.platform === "sub2api");
const isEditing = computed(() => Boolean(props.initialValue?.id));

const manualHint = computed(() => {
  if (isSub2Api.value) {
    return "sub2api 手动认证需要填写 Bearer Token，格式直接填 token 本体，不要带 Bearer 前缀。";
  }
  return "newapi 手动认证需要填写 session Cookie，建议同时填写 New-Api-User；如果 session 失效且没有可用账号密码，系统无法自动续期。";
});

watch(
  () => props.initialValue,
  (value) => {
    if (!value) {
      Object.assign(form, createDefaultForm());
      return;
    }
    Object.assign(form, createDefaultForm(), value, {
      extra_login_payload_text: value.extra_login_payload_json
        ? JSON.stringify(value.extra_login_payload_json, null, 2)
        : "",
      password: "",
      manual_access_token: "",
      manual_session_cookie: "",
      manual_new_api_user: "",
      auth_input_mode:
        typeof value.auth_input_mode === "string" ? value.auth_input_mode : ACCOUNT_PASSWORD_AUTH_MODE,
    });
  },
  { immediate: true },
);

watch(
  () => form.platform,
  () => {
    form.manual_access_token = "";
    form.manual_session_cookie = "";
    form.manual_new_api_user = "";
  },
);

const onSubmit = () => {
  let extraLoginPayloadJson: Record<string, unknown> | null = null;
  if (form.extra_login_payload_text.trim()) {
    try {
      extraLoginPayloadJson = JSON.parse(form.extra_login_payload_text);
    } catch {
      ElMessage.error("附加参数必须是合法 JSON");
      return;
    }
  }

  if (form.auth_input_mode === ACCOUNT_PASSWORD_AUTH_MODE) {
    if (!form.username.trim()) {
      ElMessage.error("请填写账号");
      return;
    }
    if (!isEditing.value && !form.password.trim()) {
      ElMessage.error("请填写密码");
      return;
    }
  } else if (isSub2Api.value) {
    if (!form.manual_access_token.trim()) {
      ElMessage.error("请填写 sub2api 的 Bearer Token");
      return;
    }
  } else if (!form.manual_session_cookie.trim()) {
    ElMessage.error("请填写 newapi 的 session Cookie");
    return;
  }

  const payload: Record<string, unknown> = {
    ...form,
    extra_login_payload_json: extraLoginPayloadJson,
  };
  delete payload.extra_login_payload_text;

  if (!String(form.password).trim()) {
    delete payload.password;
  }
  if (form.auth_input_mode !== MANUAL_TOKEN_AUTH_MODE) {
    delete payload.manual_access_token;
    delete payload.manual_session_cookie;
    delete payload.manual_new_api_user;
  } else if (isSub2Api.value) {
    delete payload.manual_session_cookie;
    delete payload.manual_new_api_user;
  } else {
    delete payload.manual_access_token;
  }

  emit("submit", payload);
};
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    title="数据源配置"
    size="560px"
    @close="emit('update:modelValue', false)"
  >
    <el-form label-width="120px">
      <el-form-item label="名称"><el-input v-model="form.name" /></el-form-item>
      <el-form-item label="类型">
        <el-select v-model="form.source_kind">
          <el-option label="自有客户源" value="own_customer" />
          <el-option label="上游倍率源" value="upstream_rate" />
        </el-select>
      </el-form-item>
      <el-form-item label="平台">
        <el-select v-model="form.platform">
          <el-option label="sub2api" value="sub2api" />
          <el-option label="newapi" value="newapi" />
        </el-select>
      </el-form-item>
      <el-form-item label="Base URL"><el-input v-model="form.base_url" /></el-form-item>
      <el-form-item label="认证方式">
        <el-radio-group v-model="form.auth_input_mode">
          <el-radio :label="ACCOUNT_PASSWORD_AUTH_MODE">账号密码</el-radio>
          <el-radio :label="MANUAL_TOKEN_AUTH_MODE">手动认证</el-radio>
        </el-radio-group>
      </el-form-item>

      <template v-if="!isManualAuth">
        <el-form-item label="账号">
          <el-input
            v-model="form.username"
            :placeholder="isSub2Api ? 'sub2api 通常填邮箱' : 'newapi 通常填用户名'"
          />
        </el-form-item>
        <el-form-item :label="isEditing ? '密码（留空不改）' : '密码'">
          <el-input v-model="form.password" type="password" show-password />
        </el-form-item>
      </template>

      <template v-else>
        <el-alert :closable="false" type="info" show-icon :title="manualHint" style="margin-bottom: 16px;" />
        <el-form-item v-if="isSub2Api" label="Bearer Token">
          <el-input
            v-model="form.manual_access_token"
            type="textarea"
            :rows="4"
            placeholder="填写 access_token，不要带 Bearer 前缀"
          />
        </el-form-item>
        <template v-else>
          <el-form-item label="session Cookie">
            <el-input
              v-model="form.manual_session_cookie"
              type="textarea"
              :rows="4"
              placeholder="填写 session 的值，不需要带 Cookie: 前缀"
            />
          </el-form-item>
          <el-form-item label="New-Api-User">
            <el-input
              v-model="form.manual_new_api_user"
              placeholder="建议填写，例如 194"
            />
          </el-form-item>
        </template>
        <el-form-item label="账号（可选）">
          <el-input
            v-model="form.username"
            placeholder="仅用于展示或后续切回账号密码登录"
          />
        </el-form-item>
      </template>

      <el-form-item label="登录路径">
        <el-input v-model="form.login_path_override" placeholder="可选，非标准登录接口时填写" />
      </el-form-item>
      <el-form-item label="倍率路径">
        <el-input v-model="form.group_path_override" placeholder="可选，非标准分组接口时填写" />
      </el-form-item>
      <el-form-item label="附加参数 JSON">
        <el-input
          v-model="form.extra_login_payload_text"
          type="textarea"
          :rows="5"
          placeholder='例如：{"turnstile": ""}'
        />
      </el-form-item>
      <el-form-item label="时区"><el-input v-model="form.timezone" /></el-form-item>
    </el-form>
    <template #footer>
      <div class="drawer-footer">
        <el-button @click="emit('update:modelValue', false)">取消</el-button>
        <el-button type="primary" @click="onSubmit">保存</el-button>
      </div>
    </template>
  </el-drawer>
</template>
