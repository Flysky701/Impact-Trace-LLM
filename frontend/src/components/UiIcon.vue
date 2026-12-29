<script lang="ts">
const paths = {
  moon: 'M20.8 14.1A9 9 0 0 1 9.9 3.2a9 9 0 1 0 10.9 10.9Z',
  sun: 'M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
  alert: 'M10.4 4.3a1.85 1.85 0 0 1 3.2 0l8 13.8a1.85 1.85 0 0 1-1.6 2.8H4a1.85 1.85 0 0 1-1.6-2.8ZM12 9v4.5m0 3.5v.1',
  close: 'M6 6l12 12M18 6 6 18',
  'panel-left': 'M5 3.5h14a2 2 0 0 1 2 2v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2ZM9 3.5v17',
  'panel-left-close': 'M5 3.5h14a2 2 0 0 1 2 2v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2ZM9 3.5v17M16.5 9l-3 3 3 3',
  logout: 'M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5M9 12h12m-4-4 4 4-4 4',
  repo: 'M4 18.5v-13A2.5 2.5 0 0 1 6.5 3H20v18H6.5a2.5 2.5 0 0 1 0-5H20M9 3v8l2.5-2 2.5 2V3',
  folder: 'M2.5 6a2 2 0 0 1 2-2H9l2.5 3h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2ZM3 10h18',
  'file-code': 'M13.5 2.5H6a2 2 0 0 0-2 2v15a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9Zm0 0V9H20M10 12l-2.5 2.5L10 17m4-5 2.5 2.5L14 17',
  'arrow-up-left': 'M6 6h11M6 6v11M6 6l13 13',
  'git-branch': 'M6 3v12.5m2.5 2.5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Zm12-12a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0ZM18 8.5c0 6.5-9 2-10.5 7.5',
  'git-pull-request': 'M8 6a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Zm0 12a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0ZM5.5 8.5v7M21 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Zm-2.5-2.5V10a4 4 0 0 0-4-4H11m3-3-3 3 3 3',
  'git-commit': 'M2 12h6m8 0h6M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0Z',
  github: 'M9 21v-3c-3.5 1.2-4.2-1-4.8-2-.3-.6-.8-1-1.7-1.3M15 21v-3.5c0-1-.3-1.8-1-2.4 3.7-.5 6.5-1.8 6.5-6.1 0-1.3-.5-2.5-1.5-3.5.3-1 .3-2.3-.2-3.3-1.3 0-2.8.8-3.8 1.5a12 12 0 0 0-6 0C8 3 6.5 2.2 5.2 2.2c-.5 1-.5 2.3-.2 3.3A4.9 4.9 0 0 0 3.5 9c0 4.3 2.8 5.6 6.5 6.1-.7.6-1 1.4-1 2.4v.5',
  'hard-drive': 'M2.5 14 5.8 5.5a2 2 0 0 1 1.9-1.3h8.6a2 2 0 0 1 1.9 1.3l3.3 8.5M4.5 12.5h15a2 2 0 0 1 2 2V18a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2v-3.5a2 2 0 0 1 2-2ZM6 16.2h.1m3.4 0h.1',
  message: 'M6 4h12a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3H9l-6 3V7a3 3 0 0 1 3-3ZM7.5 9h9m-9 4h6',
  sparkles: 'M10 4.5c.9 5.8 2.2 7.1 8 8-5.8.9-7.1 2.2-8 8-.9-5.8-2.2-7.1-8-8 5.8-.9 7.1-2.2 8-8ZM18.5 2v6m-3-3h6M19 17.5v4m-2-2h4',
  send: 'm21 3-6.7 18-3.6-7.7L3 9.7ZM10.7 13.3 21 3',
  plus: 'M5 12h14M12 5v14',
  minus: 'M5 12h14',
  trash: 'M3.5 6h17M9 6V3h6v3M5.5 6l1 13a2 2 0 0 0 2 2h7a2 2 0 0 0 2-2l1-13M10 10v7m4-7v7',
  layers: 'm12 2 10 5-10 5L2 7Zm-10 10 10 5 10-5M2 17l10 5 10-5',
  workflow: 'M4.5 3.5h5a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1v-5a1 1 0 0 1 1-1Zm10 10h5a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1v-5a1 1 0 0 1 1-1ZM7 10.5V14a3 3 0 0 0 3 3h3.5',
  database: 'M20 6a8 3.5 0 1 1-16 0 8 3.5 0 1 1 16 0ZM4 6v12a8 3.5 0 0 0 16 0V6M4 12a8 3.5 0 0 0 16 0',
  'chevron-right': 'm9 5 7 7-7 7',
  'arrow-left': 'M20 12H4m7-7-7 7 7 7',
  'arrow-right': 'M4 12h16m-7-7 7 7-7 7',
  'arrow-up': 'M12 20V4m-7 7 7-7 7 7',
  'arrow-down': 'M12 4v16m-7-7 7 7 7-7',
  maximize: 'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',
  download: 'M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
  refresh: 'M20.5 4v5h-5m-12 11v-5h5M4 9a8.5 8.5 0 0 1 16.5 0M20 15a8.5 8.5 0 0 1-16.5 0',
  'shield-check': 'M12 2.5c2.5 1.7 5.4 2.7 8 3v5c0 5.2-3.2 8.7-8 11-4.8-2.3-8-5.8-8-11v-5c2.6-.3 5.5-1.3 8-3ZM8.5 12l2.4 2.4 4.8-5',
  settings: 'M10 2.5h4l.6 2.5 2.2 1.3 2.5-.8 2 3.5-1.9 1.7v2.6l1.9 1.7-2 3.5-2.5-.8-2.2 1.3-.6 2.5h-4L9.4 19l-2.2-1.3-2.5.8-2-3.5 1.9-1.7v-2.6L2.7 9l2-3.5 2.5.8L9.4 5ZM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0Z',
  users: 'M12.5 7.5a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0ZM2.5 20v-1a5 5 0 0 1 5-5h3a5 5 0 0 1 5 5v1M16 4a3.5 3.5 0 0 1 0 7m1.5 3a5 5 0 0 1 4 5v1',
  diff: 'M12 3v18M2 9h6M5 6v6m11 3h6',
  play: 'M6 4v16l14-8Z',
  square: 'M6 4h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z',
}

export type IconName = keyof typeof paths
</script>

<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(defineProps<{
  name: IconName
  size?: number
  strokeWidth?: number
}>(), { size: 15, strokeWidth: 1.65 })

const path = computed(() => paths[props.name])
</script>

<template>
  <svg class="ui-icon" :data-icon="name" :width="size" :height="size" viewBox="0 0 24 24"
    fill="none" stroke="currentColor" :stroke-width="strokeWidth" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path :d="path" />
  </svg>
</template>

<style scoped>
.ui-icon { display: inline-block; flex: none; vertical-align: middle; }
</style>
