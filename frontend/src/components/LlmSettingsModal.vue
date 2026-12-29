<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { api, type LlmPreset, type LlmSettings } from '../api'
import UiIcon from './UiIcon.vue'

const props = defineProps<{
  settings: LlmSettings | null
  isAdmin: boolean
}>()

const emit = defineEmits<{
  close: []
  updated: [settings: LlmSettings]
}>()

function closeOnEscape(event: KeyboardEvent) {
  if (event.key === 'Escape') emit('close')
}
onMounted(() => window.addEventListener('keydown', closeOnEscape))
onBeforeUnmount(() => window.removeEventListener('keydown', closeOnEscape))

const form = reactive({
  provider: props.settings?.provider || 'openai_compatible',
  base_url: props.settings?.base_url || 'https://api.deepseek.com/v1',
  model: props.settings?.model || 'deepseek-chat',
  api_key: '',
  clear_key: false,
})

watch(() => props.settings, val => {
  if (!val) return
  form.provider = val.provider
  form.base_url = val.base_url
  form.model = val.model
  form.api_key = ''
  form.clear_key = false
}, { immediate: true })

const busy = ref(false)
const readingModels = ref(false)
const feedback = ref('')
const feedbackError = ref(false)
const models = ref<{ id: string; label: string }[]>([])
const selectedModel = computed(() => models.value.some(model => model.id === form.model) ? form.model : '')

let serviceVersion = 0
watch(() => [form.provider, form.base_url, form.api_key, form.clear_key], () => {
  serviceVersion += 1
  models.value = []
  feedback.value = ''
}, { flush: 'sync' })

function applyPreset(preset: LlmPreset) {
  form.api_key = ''
  form.clear_key = false
  form.provider = preset.provider
  form.base_url = preset.base_url
  form.model = preset.model
  feedback.value = `已切换至 ${preset.label}`
  feedbackError.value = false
}

async function readModels() {
  const version = serviceVersion
  const { provider, base_url, api_key, clear_key } = form
  busy.value = true
  readingModels.value = true
  feedback.value = ''
  feedbackError.value = false
  models.value = []
  try {
    const result = await api<{ models: typeof models.value }>(
      '/settings/llm/models', 'POST', { provider, base_url, api_key, clear_key },
    )
    if (version !== serviceVersion) return
    models.value = result.models
    if (!models.value.length) {
      feedback.value = '服务未返回可选模型，可手动填写模型名称。'
    }
  } catch (err) {
    if (version !== serviceVersion) return
    feedbackError.value = true
    feedback.value = err instanceof Error ? err.message : '读取模型列表失败，可手动填写模型名称。'
  } finally {
    readingModels.value = false
    busy.value = false
  }
}

async function testConnection() {
  busy.value = true; feedback.value = ''; feedbackError.value = false
  try {
    const res = await api<{ ok: boolean; model: string; latency_ms: number; reply: string }>(
      '/settings/llm/test', 'POST', form,
    )
    feedback.value = `连接正常 (${res.model} · ${res.latency_ms}ms)`
  } catch (err) {
    feedbackError.value = true
    feedback.value = err instanceof Error ? err.message : '连接失败'
  } finally {
    busy.value = false
  }
}

async function save() {
  busy.value = true; feedback.value = ''; feedbackError.value = false
  try {
    const updated = await api<LlmSettings>('/settings/llm', 'PUT', form)
    form.api_key = ''
    form.clear_key = false
    emit('updated', updated)
    feedback.value = '配置已保存'
  } catch (err) {
    feedbackError.value = true
    feedback.value = err instanceof Error ? err.message : '保存失败'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="modal-mask" role="dialog" aria-modal="true" aria-label="AI 设置" @click.self="emit('close')">
    <div class="card modal-panel">
      <div class="card-head">
        <span class="card-title icon-label"><UiIcon name="sparkles" :size="17" />AI 模型接口</span>
        <button type="button" class="icon-close" aria-label="关闭模型设置" @click="emit('close')"><UiIcon name="close" /></button>
      </div>

      <div class="pad-md stack-md model-body">
        <div class="row-between">
          <span class="badge" :class="settings?.configured ? 'badge-green' : ''">
            {{ settings?.configured ? `已配置 (${settings.masked_key})` : '未配置密钥 · 静态模式' }}
          </span>
          <span class="muted">{{ settings?.model || 'deepseek-chat' }}</span>
        </div>
        <div v-if="settings?.lifetime_limit_usd" class="muted">
          本工作台累计额度 · {{ settings.lifetime_limit_usd }} 美元
        </div>

        <template v-if="isAdmin">
          <div v-if="settings?.presets?.length" class="prompt-chips">
            <button
              v-for="preset in settings.presets"
              :key="preset.id"
              type="button"
              class="chip-btn"
              :disabled="busy"
              @click="applyPreset(preset)"
            >
              {{ preset.label }}
            </button>
          </div>

          <form class="grid-2" @submit.prevent="save">
            <label class="span-all">
              协议
              <select v-model="form.provider" name="llmProvider" :disabled="busy">
                <option value="openai_compatible">OpenAI 兼容</option>
                <option value="gemini">Google Gemini</option>
                <option value="anthropic">Anthropic Claude</option>
              </select>
            </label>
            <label class="span-all">
              Base URL
              <input v-model="form.base_url" name="llmBaseUrl" :disabled="busy" required />
            </label>
            <label class="span-all">
              API Key
              <input
                v-model="form.api_key"
                name="llmApiKey"
                type="password"
                autocomplete="off"
                :disabled="busy || form.clear_key"
                :placeholder="settings?.configured ? '相同服务留空可沿用已存密钥' : '服务需要时输入 API Key'"
              />
            </label>
            <label v-if="settings?.configured" class="span-all check-inline">
              <input v-model="form.clear_key" type="checkbox" name="clearKey" :disabled="busy" />
              <span>清除已存密钥</span>
            </label>

            <div class="span-all model-controls">
              <label>
                模型名称
                <input v-model="form.model" name="llmModel" :disabled="busy" required />
              </label>
              <button type="button" class="btn" :disabled="busy || !form.base_url.trim()" @click="readModels">
                <UiIcon name="refresh" />{{ readingModels ? '正在读取…' : '读取模型列表' }}
              </button>
            </div>

            <label v-if="models.length" class="span-all">
              从服务返回的模型中选择
              <select
                :value="selectedModel"
                :disabled="busy"
                name="detectedModel"
                @change="form.model = ($event.target as HTMLSelectElement).value"
              >
                <option disabled value="">请选择模型</option>
                <option v-for="model in models" :key="model.id" :value="model.id">
                  {{ model.label === model.id ? model.id : `${model.label} (${model.id})` }}
                </option>
              </select>
            </label>

            <div v-if="feedback" class="span-all alert-bar" :class="{ err: feedbackError }" role="status">
              {{ feedback }}
            </div>

            <div class="span-all row-end">
              <button type="button" class="btn" :disabled="busy || !form.model.trim() || !form.base_url.trim()" @click="testConnection"><UiIcon name="shield-check" />测试连接</button>
              <button type="submit" class="btn btn-primary" :disabled="busy">保存</button>
            </div>
          </form>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.model-body { min-height: 0; overflow-y: auto; overscroll-behavior: contain; }
.model-body :is(label, .badge, .chip-btn, select) { min-width: 0; max-width: 100%; white-space: normal; }
@media (max-width: 540px) {
  .model-body .grid-2 { grid-template-columns: minmax(0, 1fr); }
}
.model-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: .55rem;
}

.model-controls label {
  flex: 1 1 12rem;
  min-width: 0;
}
</style>
