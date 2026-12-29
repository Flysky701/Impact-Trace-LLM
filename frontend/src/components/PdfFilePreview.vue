<script setup lang="ts">
import { ref, watch } from 'vue'
import { readPdf } from '../api'
import UiIcon from './UiIcon.vue'

const props = defineProps<{ projectId: number; revision: string; path: string }>()
const url = ref('')
const error = ref('')
const supportsPdf = navigator.pdfViewerEnabled !== false

watch(() => [props.projectId, props.revision, props.path] as const, async ([id, revision, path], _, onCleanup) => {
  let active = true
  let objectUrl = ''
  onCleanup(() => {
    active = false
    if (objectUrl) URL.revokeObjectURL(objectUrl)
  })
  url.value = ''
  error.value = ''
  try {
    const query = new URLSearchParams({ revision, file: path })
    const blob = await readPdf(`/projects/${id}/source/pdf?${query}`)
    if (!active) return
    objectUrl = URL.createObjectURL(blob)
    url.value = objectUrl
  } catch (err) {
    if (active) error.value = err instanceof Error ? err.message : '读取 PDF 失败。'
  }
}, { immediate: true })
</script>

<template>
  <div class="file-preview">
    <p v-if="error" role="alert">{{ error }}</p>
    <template v-else-if="url">
      <p v-if="!supportsPdf">此浏览器无法内嵌显示 PDF，请下载查看。</p>
      <p v-else>如果预览未显示，可下载查看。</p>
      <a class="btn btn-sm" :href="url" :download="path.split('/').at(-1)"><UiIcon name="download" />下载 PDF</a>
      <iframe v-if="supportsPdf" title="PDF 预览" :src="url" referrerpolicy="no-referrer" />
    </template>
    <p v-else role="status">正在读取 PDF…</p>
  </div>
</template>

<style scoped>
.file-preview { padding: 12px; }
.file-preview p { color: var(--muted); margin-bottom: 8px; }
.file-preview iframe { display: block; width: 100%; height: min(68vh, 750px); margin-top: 12px; border: 1px solid var(--border); }
</style>
