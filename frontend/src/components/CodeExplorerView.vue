<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { api, type Commit, type DrawerFocus, type MaintenanceNote, type RepoRefs, type Source, type Tree } from '../api'
import MarkdownPreview from './MarkdownPreview.vue'
import HtmlFilePreview from './HtmlFilePreview.vue'
import PdfFilePreview from './PdfFilePreview.vue'

const props = defineProps<{
  projectId: number
  repoName: string
  refs: RepoRefs | null
  latestCommit: Commit | null
  totalCommits: number
  initialRef?: string
  initialFile?: string
  targetFile?: string
  targetLine?: number | null
  notes?: MaintenanceNote[]
  canManageNotes?: boolean
  highlightRange?: [number, number] | null
}>()

const emit = defineEmits<{
  openCommits: []
  error: [err: unknown]
  inspect: [focus: DrawerFocus]
  revisionChanged: [revision: string]
}>()

const activeRef = ref(props.initialRef || props.refs?.current_branch || 'HEAD')
const currentDir = ref('')
const filterText = ref('')
const treeData = shallowRef<Tree | null>(null)
const activeSource = ref<Source | null>(null)
const activePdf = ref<{ path: string; revision: string } | null>(null)
const readmeSource = ref<Source | null>(null)
const sourcePreview = ref(false)
const markdownFragment = ref('')
const isMarkdown = (path: string) => /\.md$/i.test(path)
const isHtml = (path: string) => /\.html?$/i.test(path)
const busy = ref(false)
const copied = ref(false)
const activeHighlight = ref<[number, number] | null>(props.highlightRange || null)
const sourcePanel = ref<HTMLElement | null>(null)
let treeRequest = 0
let fileRequest = 0
let readmeRequest = 0
onBeforeUnmount(() => { treeRequest++; fileRequest++; readmeRequest++ })

function closeFile() {
  fileRequest += 1
  busy.value = false
  activeSource.value = null
  activePdf.value = null
  activeHighlight.value = null
  markdownFragment.value = ''
}

async function loadTree(refName: string, openFilePath?: string, range?: [number, number] | null) {
  const request = ++treeRequest
  readmeRequest++
  closeFile()
  busy.value = true
  treeData.value = null
  const projectId = props.projectId
  try {
    activeRef.value = refName
    emit('revisionChanged', refName)
    readmeSource.value = null
    const t = await api<Tree>(`/projects/${projectId}/files?revision=${encodeURIComponent(refName)}&limit=3500`)
    if (request !== treeRequest || projectId !== props.projectId || refName !== activeRef.value) return
    treeData.value = t
    busy.value = false
    if (t.revision && t.revision !== refName) emit('revisionChanged', t.revision)
    if (openFilePath) {
      const idx = openFilePath.lastIndexOf('/')
      currentDir.value = idx > 0 ? openFilePath.slice(0, idx) : ''
      void openFile(openFilePath, range || null)
    } else {
      void loadReadme(t)
    }
  } catch (err) {
    if (request === treeRequest) { busy.value = false; emit('error', err) }
  }
}

async function loadReadme(t: Tree) {
  const request = ++readmeRequest
  const dir = currentDir.value
  const prefix = dir ? `${dir}/` : ''
  const readme = t.files.find(f => f.path.startsWith(prefix) && /^readme\.md$/i.test(f.path.slice(prefix.length)))
  readmeSource.value = null
  if (!readme) return
  try {
    const response = await api<Source>(
      `/projects/${props.projectId}/source?revision=${encodeURIComponent(t.revision)}&file=${encodeURIComponent(readme.path)}`,
    )
    if (request === readmeRequest) readmeSource.value = response
  } catch {
    // The directory tree is still available when its README cannot be read.
  }
}

async function openFile(path: string, range: [number, number] | null = null) {
  const request = ++fileRequest
  const revision = treeData.value?.revision || activeRef.value
  activeSource.value = null
  activePdf.value = null
  activeHighlight.value = range
  sourcePreview.value = false
  markdownFragment.value = ''
  if (/\.pdf$/i.test(path)) {
    activePdf.value = { path, revision }
    busy.value = false
    return
  }
  busy.value = true
  try {
    const source = await api<Source>(
      `/projects/${props.projectId}/source?revision=${encodeURIComponent(revision)}&file=${encodeURIComponent(path)}`,
    )
    if (request !== fileRequest) return
    activeSource.value = source
    sourcePreview.value = !range && isHtml(path)
    if (range) {
      await nextTick()
      if (request === fileRequest) sourcePanel.value?.querySelector('.highlighted')?.scrollIntoView?.({ block: 'center' })
    }
  } catch (err) {
    if (request === fileRequest) emit('error', err)
  } finally {
    if (request === fileRequest) busy.value = false
  }
}

function enterDir(dir: string) {
  currentDir.value = dir
  closeFile()
  filterText.value = ''
  if (treeData.value) loadReadme(treeData.value)
}

async function followMarkdownLink(destination: string, sourcePath: string) {
  const match = /^([^?#]*)(?:\?[^#]*)?(?:#(.*))?$/.exec(destination)
  if (!match?.[1]) return
  let linkedPath: string
  try {
    linkedPath = decodeURIComponent(match[1])
  } catch {
    return
  }
  if (/[\\\x00-\x1f]/.test(linkedPath)) return
  const parts = linkedPath.startsWith('/') ? [] : sourcePath.split('/').slice(0, -1)
  for (const part of linkedPath.split('/')) {
    if (!part || part === '.') continue
    if (part === '..') {
      if (!parts.length) return
      parts.pop()
    } else {
      parts.push(part)
    }
  }
  const path = parts.join('/')
  const files = treeData.value?.files ?? []
  if (!path || (!files.some(file => file.path === path) && files.some(file => file.path.startsWith(`${path}/`)))) {
    enterDir(path)
    markdownFragment.value = match[2] || ''
    return
  }
  currentDir.value = parts.slice(0, -1).join('/')
  const range = /^L(\d+)(?:-L?(\d+))?$/i.exec(match[2] || '')
  await openFile(path, range ? [Number(range[1]), Number(range[2] || range[1])] : null)
  if (activeSource.value?.path === path && isMarkdown(path)) {
    sourcePreview.value = true
    markdownFragment.value = match[2] || ''
  }
}

watch(
  () => [props.projectId, props.initialRef, props.targetFile || props.initialFile, props.highlightRange, props.targetLine] as const,
  ([project, refVal, fileVal, rangeVal, line], previous) => {
    const targetRef = refVal || props.refs?.current_branch || 'HEAD'
    const range = rangeVal ?? (line ? [line, line] as [number, number] : null)
    if (fileVal && treeData.value && project === previous?.[0] && targetRef === activeRef.value) {
      currentDir.value = fileVal.split('/').slice(0, -1).join('/')
      void openFile(fileVal, range)
    } else {
      currentDir.value = ''
      filterText.value = ''
      void loadTree(targetRef, fileVal, range)
    }
  },
  { immediate: true },
)

interface DirEntry {
  kind: 'dir' | 'file'
  name: string
  path: string
}

// GitHub-style compact single-child folder collapsing (e.g. src/main/kotlin/com/...)
const entries = computed<DirEntry[]>(() => {
  const all = treeData.value?.files || []
  const q = filterText.value.trim().toLowerCase()
  if (q) {
    return all
      .filter(f => f.path.toLowerCase().includes(q))
      .slice(0, 80)
      .map(f => ({ kind: 'file' as const, name: f.path, path: f.path }))
  }

  const prefix = currentDir.value ? `${currentDir.value}/` : ''
  const childrenMap = new Map<string, string[]>()
  const directFiles: DirEntry[] = []

  for (const f of all) {
    if (!f.path.startsWith(prefix)) continue
    const rest = f.path.slice(prefix.length)
    const slash = rest.indexOf('/')
    if (slash === -1) {
      directFiles.push({ kind: 'file', name: rest, path: f.path })
    } else {
      const seg = rest.slice(0, slash)
      const list = childrenMap.get(seg)
      if (list) list.push(rest.slice(slash + 1))
      else childrenMap.set(seg, [rest.slice(slash + 1)])
    }
  }

  const dirs: DirEntry[] = []
  for (const [seg, subPaths] of childrenMap.entries()) {
    let display = seg
    let fullDir = prefix + seg
    let currentSubs = subPaths
    // Collapse chains where every path shares a single subfolder and zero direct files
    while (currentSubs.length > 0 && currentSubs.every(s => s.includes('/'))) {
      const nextSegs = new Set(currentSubs.map(s => s.slice(0, s.indexOf('/'))))
      if (nextSegs.size !== 1) break
      const only = [...nextSegs][0]
      display += `/${only}`
      fullDir += `/${only}`
      currentSubs = currentSubs.map(s => s.slice(only.length + 1))
    }
    dirs.push({ kind: 'dir', name: display, path: fullDir })
  }

  dirs.sort((a, b) => a.name.localeCompare(b.name))
  directFiles.sort((a, b) => a.name.localeCompare(b.name))
  return [...dirs, ...directFiles]
})

const breadcrumbs = computed(() => {
  const target = activePdf.value?.path || activeSource.value?.path || currentDir.value
  if (!target) return []
  const parts = target.split('/')
  return parts.map((part, idx) => ({
    label: part,
    path: parts.slice(0, idx + 1).join('/'),
    isLast: idx === parts.length - 1,
  }))
})

const sourceLines = computed(() => (activeSource.value?.content || '').split('\n'))
const lineNotes = computed(() => {
  const counts = new Map<number, number>()
  for (const note of props.notes ?? []) {
    if (!note.resolved && note.file_path === activeSource.value?.path && note.line_number) {
      counts.set(note.line_number, (counts.get(note.line_number) ?? 0) + 1)
    }
  }
  return counts
})

function inspectLine(line: number) {
  const source = activeSource.value
  if (!source) return
  emit('inspect', {
    title: `${source.path} · 第 ${line} 行`, subtitle: '源码行批注', howPlain: '',
    targetType: 'line', targetKey: `${source.path}::${line}`, revision: source.revision || activeRef.value,
    filePath: source.path, lineNumber: line, anchors: [{ path: source.path, line, label: source.path }],
  })
}

async function copyCode() {
  if (!activeSource.value || !navigator.clipboard) return
  await navigator.clipboard.writeText(activeSource.value.content)
  copied.value = true
  setTimeout(() => { copied.value = false }, 1500)
}
</script>

<template>
  <div class="stack-md">
    <p v-if="treeData?.truncated" class="alert-bar" role="status">文件树已截断，仅展示部分文件。请使用路径筛选定位已加载的文件。</p>
    <div class="code-toolbar">
      <div class="toolbar-left">
        <div class="ref-select-wrap">
          <svg viewBox="0 0 16 16" width="14" height="14" fill="currentColor"><path d="M9.5 3.25a2.25 2.25 0 1 1 3 2.122V6A2.5 2.5 0 0 1 10 8.5H6a1 1 0 0 0-1 1v1.128a2.251 2.251 0 1 1-1.5 0V5.372a2.25 2.25 0 1 1 1.5 0v1.836A2.493 2.493 0 0 1 6 7h4a1 1 0 0 0 1-1v-.628A2.25 2.25 0 0 1 9.5 3.25Z"/></svg>
          <select :value="activeRef" name="codeRefSelect" aria-label="切换分支或版本" @change="loadTree(($event.target as HTMLSelectElement).value)">
            <option value="WORKTREE">工作区（含未提交改动）</option>
            <optgroup v-if="refs?.branches?.length" label="分支">
              <option v-for="b in refs.branches" :key="b.name" :value="b.name">
                {{ b.name }}{{ b.current ? ' • 当前' : '' }}
              </option>
            </optgroup>
            <optgroup v-if="refs?.tags?.length" label="标签">
              <option v-for="t in refs.tags" :key="t.name" :value="t.name">{{ t.name }}</option>
            </optgroup>
            <option v-if="activeRef !== 'WORKTREE' && !refs?.branches?.some(b => b.name === activeRef) && !refs?.tags?.some(t => t.name === activeRef)" :value="activeRef">
              {{ activeRef.slice(0, 10) }}
            </option>
          </select>
        </div>

        <nav class="repo-crumbs" aria-label="路径导航">
          <button type="button" class="crumb-root" @click="enterDir('')">{{ repoName }}</button>
          <template v-for="bc in breadcrumbs" :key="bc.path">
            <span class="crumb-sep">/</span>
            <span v-if="bc.isLast && (activeSource || activePdf)" class="crumb-current">{{ bc.label }}</span>
            <button v-else type="button" class="crumb-btn" @click="enterDir(bc.path)">{{ bc.label }}</button>
          </template>
        </nav>
      </div>

      <div class="toolbar-right">
        <input
          v-model="filterText"
          name="fileSearch"
          class="compact-input"
          placeholder="查找文件…"
          @input="closeFile"
        />
        <button type="button" class="btn" @click="emit('openCommits')">
          <svg viewBox="0 0 16 16" width="14" height="14" fill="currentColor"><path d="M11.93 8.5a4.002 4.002 0 0 1-7.86 0H.75a.75.75 0 0 1 0-1.5h3.32a4.002 4.002 0 0 1 7.86 0h3.32a.75.75 0 0 1 0 1.5Zm-1.43-.75a2.5 2.5 0 1 0-5 0 2.5 2.5 0 0 0 5 0Z"/></svg>
          <strong>{{ totalCommits }}</strong> 次提交
        </button>
      </div>
    </div>

    <div v-if="activePdf" class="card code-box">
      <div class="code-box-head">
        <div class="row-gap">
          <button type="button" class="btn btn-sm" @click="enterDir(currentDir)">← 返回目录</button>
          <code class="mono-path">{{ activePdf.path }}</code>
        </div>
      </div>
      <PdfFilePreview :project-id="projectId" :revision="activePdf.revision" :path="activePdf.path" />
    </div>

    <div v-else-if="activeSource" class="card code-box">
      <div class="code-box-head">
        <div class="row-gap">
          <button type="button" class="btn btn-sm" @click="enterDir(currentDir)">← 返回目录</button>
          <code class="mono-path">{{ activeSource.path }}</code>
          <span class="muted">{{ sourceLines.length }} 行</span>
          <span v-if="activeHighlight" class="badge badge-blue">L{{ activeHighlight[0] }}–{{ activeHighlight[1] }}</span>
        </div>
        <div class="row-gap">
          <button v-if="isMarkdown(activeSource.path) || isHtml(activeSource.path)" type="button" class="btn btn-sm" @click="sourcePreview = !sourcePreview">
            {{ sourcePreview ? '查看源码' : isHtml(activeSource.path) ? '预览 HTML' : '预览 Markdown' }}
          </button>
          <button type="button" class="btn btn-sm" @click="copyCode">{{ copied ? '已复制' : '复制' }}</button>
        </div>
      </div>
      <HtmlFilePreview v-if="sourcePreview && isHtml(activeSource.path)" :content="activeSource.content" />
      <MarkdownPreview v-else-if="sourcePreview" :content="activeSource.content" :fragment="markdownFragment" @follow="followMarkdownLink($event, activeSource.path)" />
      <div v-else ref="sourcePanel" class="code-scroll">
        <pre class="code-table"><code><div
          v-for="(ln, idx) in sourceLines"
          :key="idx"
          class="code-line-row"
          :class="{ highlighted: activeHighlight && idx + 1 >= activeHighlight[0] && idx + 1 <= activeHighlight[1] }"
        ><span v-if="canManageNotes || lineNotes.size" class="line-actions">
            <button v-if="canManageNotes" type="button" class="line-add" :aria-label="`标注第 ${idx + 1} 行`" @click="inspectLine(idx + 1)">+</button>
            <button v-if="lineNotes.has(idx + 1)" type="button" class="badge badge-red line-note" :aria-label="`查看第 ${idx + 1} 行的 ${lineNotes.get(idx + 1)} 处批注`" @click="inspectLine(idx + 1)">{{ lineNotes.get(idx + 1) }}</button>
          </span><span class="gutter-ln">{{ idx + 1 }}</span><span class="code-cell">{{ ln }}</span></div></code></pre>
      </div>
    </div>

    <template v-else>
      <div class="card tree-box">
        <div v-if="latestCommit" class="commit-banner">
          <div class="row-gap">
            <span class="commit-author">{{ latestCommit.author || 'Git' }}</span>
            <span class="commit-msg">{{ latestCommit.subject }}</span>
          </div>
          <div class="row-gap">
            <code class="sha-chip">{{ latestCommit.short_sha }}</code>
            <span class="muted">{{ latestCommit.date }}</span>
          </div>
        </div>

        <button v-if="currentDir && !filterText" type="button" class="tree-row up-row" @click="enterDir(currentDir.includes('/') ? currentDir.slice(0, currentDir.lastIndexOf('/')) : '')">
          <span class="tree-icon">..</span>
          <span class="tree-name">返回上级</span>
        </button>

        <div v-if="busy && !entries.length" class="empty-box">读取目录中…</div>
        <div v-else-if="!entries.length" class="empty-box">未找到匹配文件</div>

        <button
          v-for="item in entries"
          :key="item.path"
          type="button"
          class="tree-row"
          @click="item.kind === 'dir' ? enterDir(item.path) : openFile(item.path)"
        >
          <svg v-if="item.kind === 'dir'" class="icon-dir" viewBox="0 0 16 16" width="16" height="16" fill="currentColor">
            <path d="M1.75 1A1.75 1.75 0 0 0 0 2.75v10.5C0 14.216.784 15 1.75 15h12.5A1.75 1.75 0 0 0 16 13.25v-8.5A1.75 1.75 0 0 0 14.25 3H7.5a.25.25 0 0 1-.2-.1l-.9-1.2C6.07 1.26 5.55 1 5 1H1.75Z"/>
          </svg>
          <svg v-else class="icon-file" viewBox="0 0 16 16" width="16" height="16" fill="currentColor">
            <path d="M2 1.75C2 .784 2.784 0 3.75 0h6.586c.464 0 .909.184 1.237.513l2.914 2.914c.329.328.513.773.513 1.237v9.586A1.75 1.75 0 0 1 13.25 16h-9.5A1.75 1.75 0 0 1 2 14.25Zm1.75-.25a.25.25 0 0 0-.25.25v12.5c0 .138.112.25.25.25h9.5a.25.25 0 0 0 .25-.25V6h-2.75A1.75 1.75 0 0 1 9 4.25V1.5Zm6.75.062V4.25c0 .138.112.25.25.25h2.688l-.011-.013-2.914-2.914-.013-.011Z"/>
          </svg>
          <span class="tree-name" :class="{ bold: item.kind === 'dir' }">{{ item.name }}</span>
        </button>
      </div>

      <div v-if="readmeSource && !filterText" class="card readme-box">
        <div class="card-head">
          <span class="card-title">{{ readmeSource.path.split('/').at(-1) }}</span>
        </div>
        <MarkdownPreview :content="readmeSource.content" :fragment="markdownFragment" @follow="followMarkdownLink($event, readmeSource.path)" />
      </div>
    </template>
  </div>
</template>
