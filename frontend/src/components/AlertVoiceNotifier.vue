<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { listAlerts } from "../api/alerts";
import { useAuthStore } from "../stores/auth";
import { formatDateTimeToShanghai } from "../utils/datetime";

type AlertSeverity = "critical" | "high" | "warning" | "medium" | "low";

type AlertVoiceRow = {
  id: number;
  title: string;
  message: string;
  severity: AlertSeverity | string;
  triggered_at?: string | null;
  rule_name?: string | null;
};

const authStore = useAuthStore();

const STORAGE_ENABLED_KEY = "alert_voice_enabled";
const STORAGE_SEVERITIES_KEY = "alert_voice_severities";
const DEFAULT_SEVERITIES: AlertSeverity[] = ["critical", "high"];
const POLL_INTERVAL_MS = 10000;
const MAX_QUEUE_SIZE = 20;

const panelOpen = ref(false);
const voiceEnabled = ref(true);
const selectedSeverities = ref<string[]>([...DEFAULT_SEVERITIES]);
const queue = ref<AlertVoiceRow[]>([]);
const currentItem = ref<AlertVoiceRow | null>(null);
const isPolling = ref(false);
const isSpeaking = ref(false);
const lastSpokenText = ref("");
const lastSpokenAt = ref("");
const initialized = ref(false);

let pollTimer: number | null = null;
let knownNewIds = new Set<number>();

const supported =
  typeof window !== "undefined" &&
  "speechSynthesis" in window &&
  typeof SpeechSynthesisUtterance !== "undefined";

const severityOptions: Array<{ label: string; value: AlertSeverity }> = [
  { label: "critical", value: "critical" },
  { label: "high", value: "high" },
  { label: "warning", value: "warning" },
  { label: "medium", value: "medium" },
  { label: "low", value: "low" },
];

const statusLabel = computed(() => {
  if (!supported) return "当前浏览器不支持语音播报";
  if (!voiceEnabled.value) return "语音提醒已关闭";
  if (isSpeaking.value) return "正在播报新告警";
  return "正在监听新告警";
});

const supportedLabel = computed(() => {
  if (!supported) return "不可用";
  if (!voiceEnabled.value) return "静音中";
  return isSpeaking.value ? "播报中" : "监听中";
});

const queuePreview = computed(() => queue.value.slice(0, 5));

const loadSettings = () => {
  const enabled = localStorage.getItem(STORAGE_ENABLED_KEY);
  if (enabled !== null) {
    voiceEnabled.value = enabled === "true";
  }

  const severities = localStorage.getItem(STORAGE_SEVERITIES_KEY);
  if (!severities) {
    selectedSeverities.value = [...DEFAULT_SEVERITIES];
    return;
  }

  try {
    const parsed = JSON.parse(severities);
    if (Array.isArray(parsed) && parsed.length) {
      selectedSeverities.value = parsed.filter((value) => typeof value === "string");
    }
  } catch {
    selectedSeverities.value = [...DEFAULT_SEVERITIES];
  }
};

const saveSettings = () => {
  localStorage.setItem(STORAGE_ENABLED_KEY, String(voiceEnabled.value));
  localStorage.setItem(STORAGE_SEVERITIES_KEY, JSON.stringify(selectedSeverities.value));
};

const clearPolling = () => {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer);
    pollTimer = null;
  }
};

const clearQueue = () => {
  queue.value = [];
  currentItem.value = null;
  isSpeaking.value = false;
  if (supported) {
    window.speechSynthesis.cancel();
  }
};

const resetState = () => {
  initialized.value = false;
  isPolling.value = false;
  knownNewIds = new Set<number>();
  lastSpokenText.value = "";
  lastSpokenAt.value = "";
  clearQueue();
};

const normalizeRows = (rows: unknown): AlertVoiceRow[] => {
  if (!Array.isArray(rows)) return [];
  return rows
    .map((row) => row as Partial<AlertVoiceRow>)
    .filter((row) => typeof row?.id === "number")
    .map((row) => ({
      id: Number(row.id),
      title: String(row.title || "").trim(),
      message: String(row.message || "").trim(),
      severity: String(row.severity || "warning"),
      triggered_at: row.triggered_at ?? "",
      rule_name: row.rule_name ?? "",
    }));
};

const buildSpeechText = (row: AlertVoiceRow) => {
  return [row.title, row.message].filter(Boolean).join("，");
};

const isSeverityEnabled = (severity: string) => {
  return selectedSeverities.value.includes(severity);
};

const queueContains = (alertId: number) => {
  return currentItem.value?.id === alertId || queue.value.some((item) => item.id === alertId);
};

const speakOnce = (text: string) =>
  new Promise<void>((resolve) => {
    if (!supported || !text || !voiceEnabled.value) {
      resolve();
      return;
    }

    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "zh-CN";
    utterance.rate = 1;
    utterance.pitch = 1;

    const voices = window.speechSynthesis.getVoices();
    const zhVoice = voices.find((voice) => voice.lang.toLowerCase().includes("zh"));
    if (zhVoice) {
      utterance.voice = zhVoice;
    }

    utterance.onend = () => resolve();
    utterance.onerror = () => resolve();
    window.speechSynthesis.speak(utterance);
  });

const flushSpeechQueue = async () => {
  if (!supported || !voiceEnabled.value || isSpeaking.value || !queue.value.length) {
    return;
  }

  isSpeaking.value = true;
  try {
    while (queue.value.length && authStore.token && voiceEnabled.value) {
      const next = queue.value.shift() || null;
      currentItem.value = next;
      if (!next) {
        continue;
      }

      const text = buildSpeechText(next);
      lastSpokenText.value = text;
      lastSpokenAt.value = next.triggered_at || new Date().toISOString();

      for (let repeat = 0; repeat < 3; repeat += 1) {
        if (!voiceEnabled.value) {
          break;
        }
        await speakOnce(text);
      }
    }
  } finally {
    currentItem.value = null;
    isSpeaking.value = false;
  }
};

const enqueueAlerts = (rows: AlertVoiceRow[]) => {
  for (const row of rows) {
    if (!isSeverityEnabled(String(row.severity)) || queueContains(row.id)) {
      continue;
    }
    queue.value.push(row);
  }

  if (queue.value.length > MAX_QUEUE_SIZE) {
    queue.value = queue.value.slice(-MAX_QUEUE_SIZE);
  }

  void flushSpeechQueue();
};

const pollAlerts = async () => {
  if (!authStore.token || isPolling.value) {
    return;
  }

  isPolling.value = true;
  try {
    const rows = normalizeRows(
      await listAlerts({
        status: "new",
        limit: 50,
      }),
    );

    const currentIds = new Set(rows.map((row) => row.id));
    if (!initialized.value) {
      knownNewIds = currentIds;
      initialized.value = true;
      return;
    }

    const newcomers = rows
      .filter((row) => !knownNewIds.has(row.id))
      .sort((left, right) => String(left.triggered_at || "").localeCompare(String(right.triggered_at || "")));

    knownNewIds = currentIds;
    if (voiceEnabled.value && newcomers.length) {
      enqueueAlerts(newcomers);
    }
  } catch {
    // 保持静默，避免打断主界面操作。
  } finally {
    isPolling.value = false;
  }
};

const startPolling = () => {
  clearPolling();
  resetState();
  if (!authStore.token) {
    return;
  }

  void pollAlerts();
  pollTimer = window.setInterval(() => {
    void pollAlerts();
  }, POLL_INTERVAL_MS);
};

const handleToggleEnabled = () => {
  saveSettings();
  if (!voiceEnabled.value) {
    clearQueue();
  } else {
    void flushSpeechQueue();
  }
};

const handleSeverityChange = (values: string[]) => {
  selectedSeverities.value = values.length ? values : [...DEFAULT_SEVERITIES];
  saveSettings();
  queue.value = queue.value.filter((item) => isSeverityEnabled(String(item.severity)));
};

const testVoice = async () => {
  if (!supported || !voiceEnabled.value) {
    return;
  }

  const sample: AlertVoiceRow = {
    id: Date.now(),
    title: "测试告警",
    message: "这是本站告警语音提醒测试。",
    severity: "high",
    triggered_at: new Date().toISOString(),
    rule_name: "voice_test",
  };
  enqueueAlerts([sample]);
};

watch(
  () => authStore.token,
  (token) => {
    if (token) {
      startPolling();
      return;
    }
    clearPolling();
    resetState();
  },
  { immediate: true },
);

watch(voiceEnabled, handleToggleEnabled);

onMounted(() => {
  loadSettings();
  if (supported) {
    window.speechSynthesis.getVoices();
  }
});

onBeforeUnmount(() => {
  clearPolling();
  resetState();
});
</script>

<template>
  <div v-if="authStore.token" class="voice-panel-wrap">
    <transition name="voice-float">
      <section v-if="panelOpen" class="voice-panel">
        <div class="voice-panel__header">
          <div>
            <p class="voice-panel__eyebrow">ALERT VOICE</p>
            <h3>语音告警台</h3>
          </div>
          <el-tag :type="voiceEnabled && supported ? 'success' : 'info'" effect="dark" round>
            {{ supportedLabel }}
          </el-tag>
        </div>

        <p class="voice-panel__status">{{ statusLabel }}</p>

        <div class="voice-panel__controls">
          <div class="voice-panel__switch">
            <span>语音提醒</span>
            <el-switch v-model="voiceEnabled" />
          </div>
          <el-button plain @click="testVoice">测试播报</el-button>
          <el-button plain @click="clearQueue">清空队列</el-button>
        </div>

        <div class="voice-panel__block">
          <span class="voice-panel__label">播报级别</span>
          <el-select
            :model-value="selectedSeverities"
            multiple
            collapse-tags
            collapse-tags-tooltip
            placeholder="选择需要播报的级别"
            class="voice-panel__select"
            @update:model-value="handleSeverityChange"
          >
            <el-option
              v-for="option in severityOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
        </div>

        <div class="voice-panel__stats">
          <article>
            <span>排队中</span>
            <strong>{{ queue.length }}</strong>
          </article>
          <article>
            <span>轮询状态</span>
            <strong>{{ isPolling ? "同步中" : "空闲" }}</strong>
          </article>
        </div>

        <div class="voice-panel__block">
          <span class="voice-panel__label">当前播报</span>
          <div class="voice-panel__current">
            <template v-if="currentItem">
              <strong>{{ currentItem.title }}</strong>
              <p>{{ currentItem.message }}</p>
              <small>{{ formatDateTimeToShanghai(currentItem.triggered_at) }}</small>
            </template>
            <template v-else>
              <strong>暂无正在播报的告警</strong>
              <p>新告警进来后会自动排队并重复播报三次。</p>
            </template>
          </div>
        </div>

        <div class="voice-panel__block">
          <div class="voice-panel__queue-head">
            <span class="voice-panel__label">待播队列</span>
            <small v-if="queue.length">最多展示 5 条</small>
          </div>
          <div v-if="queuePreview.length" class="voice-panel__queue">
            <article v-for="item in queuePreview" :key="item.id" class="voice-panel__queue-item">
              <div>
                <strong>{{ item.title }}</strong>
                <p>{{ item.message }}</p>
              </div>
              <el-tag size="small" effect="plain">{{ item.severity }}</el-tag>
            </article>
          </div>
          <div v-else class="voice-panel__empty">当前没有待播告警。</div>
        </div>

        <div class="voice-panel__footer">
          <span>上次播报</span>
          <small>
            {{ lastSpokenText ? `${lastSpokenText} · ${formatDateTimeToShanghai(lastSpokenAt)}` : "暂无" }}
          </small>
        </div>
      </section>
    </transition>

    <button class="voice-fab" type="button" @click="panelOpen = !panelOpen">
      <span class="voice-fab__dot" :class="{ muted: !voiceEnabled || !supported, live: isSpeaking }" />
      <div class="voice-fab__text">
        <strong>语音告警</strong>
        <small>{{ queue.length ? `${queue.length} 条待播` : supportedLabel }}</small>
      </div>
    </button>
  </div>
</template>

<style scoped>
.voice-panel-wrap {
  position: fixed;
  right: 24px;
  bottom: 24px;
  z-index: 2400;
}

.voice-fab {
  display: inline-flex;
  align-items: center;
  gap: 12px;
  min-width: 188px;
  padding: 14px 16px;
  border: 1px solid rgba(14, 165, 233, 0.22);
  border-radius: 18px;
  background:
    radial-gradient(circle at 0 0, rgba(34, 197, 94, 0.16), transparent 28%),
    linear-gradient(135deg, rgba(15, 23, 42, 0.96), rgba(30, 41, 59, 0.94));
  box-shadow: 0 22px 48px rgba(15, 23, 42, 0.28);
  color: #f8fafc;
  cursor: pointer;
}

.voice-fab__dot {
  width: 12px;
  height: 12px;
  border-radius: 999px;
  background: #22c55e;
  box-shadow: 0 0 0 0 rgba(34, 197, 94, 0.55);
}

.voice-fab__dot.live {
  animation: voice-pulse 1.2s infinite;
}

.voice-fab__dot.muted {
  background: #94a3b8;
  box-shadow: none;
}

.voice-fab__text {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}

.voice-fab__text strong {
  font-size: 14px;
  line-height: 1.1;
}

.voice-fab__text small {
  margin-top: 4px;
  color: rgba(226, 232, 240, 0.86);
}

.voice-panel {
  width: 360px;
  margin-bottom: 14px;
  padding: 18px;
  border: 1px solid rgba(148, 163, 184, 0.18);
  border-radius: 24px;
  background:
    radial-gradient(circle at top right, rgba(14, 165, 233, 0.14), transparent 32%),
    linear-gradient(180deg, rgba(255, 255, 255, 0.96), rgba(248, 250, 252, 0.95));
  box-shadow: 0 28px 60px rgba(15, 23, 42, 0.18);
  backdrop-filter: blur(18px);
}

.voice-panel__header,
.voice-panel__controls,
.voice-panel__switch,
.voice-panel__queue-head,
.voice-panel__queue-item,
.voice-panel__footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.voice-panel__eyebrow {
  margin: 0 0 6px;
  color: #0284c7;
  font-size: 11px;
  font-weight: 900;
  letter-spacing: 0.16em;
}

.voice-panel__header h3 {
  margin: 0;
  color: #0f172a;
  font-size: 22px;
}

.voice-panel__status {
  margin: 10px 0 14px;
  color: #52667d;
  line-height: 1.6;
}

.voice-panel__controls {
  flex-wrap: wrap;
}

.voice-panel__switch {
  min-width: 140px;
  padding: 10px 12px;
  border-radius: 14px;
  background: rgba(241, 245, 249, 0.9);
}

.voice-panel__switch span,
.voice-panel__label,
.voice-panel__queue-head small,
.voice-panel__footer span {
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.05em;
}

.voice-panel__block {
  margin-top: 14px;
}

.voice-panel__select {
  width: 100%;
  margin-top: 8px;
}

.voice-panel__stats {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 14px;
}

.voice-panel__stats article,
.voice-panel__current,
.voice-panel__empty {
  padding: 14px;
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.88);
  border: 1px solid rgba(148, 163, 184, 0.14);
}

.voice-panel__stats span,
.voice-panel__current small {
  display: block;
  color: #64748b;
}

.voice-panel__stats strong {
  display: block;
  margin-top: 6px;
  color: #0f172a;
  font-size: 18px;
}

.voice-panel__current {
  margin-top: 8px;
}

.voice-panel__current strong,
.voice-panel__queue-item strong {
  color: #0f172a;
}

.voice-panel__current p,
.voice-panel__queue-item p {
  margin: 8px 0;
  color: #334155;
  line-height: 1.6;
}

.voice-panel__queue {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 8px;
}

.voice-panel__queue-item {
  align-items: flex-start;
  padding: 12px 14px;
  border-radius: 16px;
  background: rgba(248, 250, 252, 0.92);
  border: 1px solid rgba(148, 163, 184, 0.14);
}

.voice-panel__empty {
  margin-top: 8px;
  color: #64748b;
}

.voice-panel__footer {
  align-items: flex-start;
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px dashed rgba(148, 163, 184, 0.32);
}

.voice-panel__footer small {
  flex: 1;
  color: #334155;
  line-height: 1.5;
  text-align: right;
}

.voice-float-enter-active,
.voice-float-leave-active {
  transition: all 0.24s ease;
}

.voice-float-enter-from,
.voice-float-leave-to {
  opacity: 0;
  transform: translateY(16px) scale(0.98);
}

@keyframes voice-pulse {
  0% {
    box-shadow: 0 0 0 0 rgba(34, 197, 94, 0.55);
  }
  70% {
    box-shadow: 0 0 0 10px rgba(34, 197, 94, 0);
  }
  100% {
    box-shadow: 0 0 0 0 rgba(34, 197, 94, 0);
  }
}

@media (max-width: 760px) {
  .voice-panel-wrap {
    right: 14px;
    left: 14px;
    bottom: 14px;
  }

  .voice-panel,
  .voice-fab {
    width: 100%;
  }
}
</style>
