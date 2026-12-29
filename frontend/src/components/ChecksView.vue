<script lang="ts">
export interface CoverageReportItem {
  id: number
  project_id: number
  revision: string
  source_name: string
  format: 'cobertura_xml' | 'coverage_json'
  scope: string
  collected_at: string
  line_rate: number | null
  branch_rate: number | null
  lines_covered: number
  lines_valid: number
  branches_covered: number
  branches_valid: number
  file_count: number
  created_at: number
}

export interface UncoveredChangedFile {
  path: string
  changedExecutableLines: number[]
  coveredChangedLines: number[]
  uncoveredChangedLines: number[]
  changedLineRate: number | null
}

export interface CoverageEvaluation {
  status: 'not_imported' | 'revision_mismatch' | 'not_applicable' | 'partial' | 'matched'
  statusLabel: string
  reason: string
  report: CoverageReportItem | null
  overallLineRate: number | null
  overallBranchRate: number | null
  changedLineRate: number | null
  changedExecutableCount: number
  changedCoveredCount: number
  uncoveredFiles: UncoveredChangedFile[]
  missingFiles: string[]
}

export interface ExistingTestItem {
  symbolName: string
  path: string
  line: number
  revision: 'base' | 'head'
  source: 'changed_test' | 'static_call' | 'manual'
  status: 'not_run'
}

export interface ChecksPayload {
  task_id: number
  base_sha: string
  head_sha: string
  diagnostics: {
    changedFileCount: number
    changedFlowCount: number
    impactCount: number
    parseErrorFiles: number
    parseErrorFilePaths: string[]
    skippedFiles: { path: string; reason: string }[]
    unresolvedCallCount: number
    unresolvedCalls: { caller: string; target: string; path: string; line: number; revision?: 'base' | 'head' }[]
    truncated: boolean
    truncationReason?: string
  }
  existingTests: ExistingTestItem[]
  suggestedTests: string[]
  coverage: CoverageEvaluation
}
</script>

<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import UiIcon from './UiIcon.vue'

const props = defineProps<{
  checks: ChecksPayload | null
  taskStatus?: 'completed' | 'partial' | 'failed'
  loading?: boolean
  canImportCoverage?: boolean
  importing?: boolean
  importError?: string
  defaultRevision?: string
}>()

type ImportFormat = 'auto' | CoverageReportItem['format']
const emit = defineEmits<{
  importCoverage: [payload: { revision: string; source_name: string; scope: string; content: string; format: ImportFormat }]
  openSource: [payload: { path: string; line: number; revision: 'base' | 'head'; label: string }]
}>()

const statuses = {
  not_imported: { label: '未导入', badge: '' },
  revision_mismatch: { label: '版本不匹配', badge: 'badge-red' },
  not_applicable: { label: '无可执行变更行', badge: 'badge-blue' },
  partial: { label: '部分范围', badge: 'badge-amber' },
  matched: { label: '版本与范围已对齐', badge: 'badge-green' },
}
const testSources = { changed_test: '变更测试', static_call: '静态调用', manual: '人工关联' }
const coverage = computed(() => props.checks?.coverage)
const report = computed(() => coverage.value?.report)
const diagnostics = computed(() => props.checks?.diagnostics)
const canEvaluateChanges = computed(() => coverage.value?.status === 'matched' || coverage.value?.status === 'partial')
const uncoveredFiles = computed(() => coverage.value?.uncoveredFiles.filter(file => file.uncoveredChangedLines.length) ?? [])

function formatRate(value: number | null | undefined) {
  return value == null ? '—' : `${value.toFixed(1)}%`
}

const metrics = computed(() => {
  const c = coverage.value
  if (!c) return []
  const aligned = canEvaluateChanges.value || c.status === 'not_applicable'
  const source = aligned ? c.report : null
  const changed = canEvaluateChanges.value && c.changedExecutableCount > 0

  return [
    {
      label: '变更可执行行覆盖率',
      value: c.status === 'not_applicable' ? '不适用' : formatRate(changed ? c.changedLineRate : null),
      detail: changed ? `${c.changedCoveredCount} / ${c.changedExecutableCount} 行` : '',
    },
    {
      label: '整体行覆盖率', value: formatRate(aligned ? c.overallLineRate : null),
      detail: source ? `${source.lines_covered} / ${source.lines_valid} 行` : '',
    },
    {
      label: '整体分支覆盖率', value: formatRate(aligned ? c.overallBranchRate : null),
      detail: aligned && c.overallBranchRate === null ? '无分支数据'
        : source ? `${source.branches_covered} / ${source.branches_valid} 个分支` : '',
    },
  ]
})

const counts = computed(() => {
  const d = diagnostics.value
  return d ? [
    { label: '变更文件', value: d.changedFileCount },
    { label: '变更流程', value: d.changedFlowCount },
    { label: '影响候选', value: d.impactCount },
    { label: '解析失败文件', value: d.parseErrorFiles },
    { label: '跳过文件', value: d.skippedFiles.length },
    { label: '未解析动态调用', value: d.unresolvedCallCount },
  ] : []
})

const callsOpen = ref(false)
const importOpen = ref(false)
const worktree = computed(() => [props.checks?.head_sha, props.defaultRevision].some(sha => sha?.trim().toUpperCase() === 'WORKTREE'))
const mayImport = computed(() => props.canImportCoverage && !worktree.value)
const defaultSha = computed(() => worktree.value ? '' : props.defaultRevision || props.checks?.head_sha || '')
const form = reactive({ revision: defaultSha.value, source_name: '', scope: '', format: 'auto' as ImportFormat, content: '' })
const loadedFile = ref('')
const reading = ref(false)
const formError = ref('')

watch(defaultSha, (next, previous) => {
  if (form.revision === previous) form.revision = next
})
watch([() => props.checks?.task_id, () => coverage.value?.status], ([, status]) => {
  importOpen.value = status === 'not_imported' || status === 'revision_mismatch'
}, { immediate: true })

function readFile(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  if (!file) return
  const reader = new FileReader()
  formError.value = ''
  reading.value = true
  reader.onload = () => {
    form.content = String(reader.result)
    if (!form.source_name.trim() || form.source_name === loadedFile.value) form.source_name = file.name
    loadedFile.value = file.name
  }
  reader.onerror = () => { formError.value = '无法读取报告文件，请重新选择文件或粘贴报告内容。' }
  reader.onloadend = () => { reading.value = false }
  reader.readAsText(file)
}

function submitCoverage() {
  if (!mayImport.value || props.importing || reading.value) return
  const revision = form.revision.trim()
  const content = form.content.trim()
  if (!revision || !content) {
    formError.value = !revision ? '请填写绑定提交 SHA。' : '请选择本地文件或粘贴报告内容。'
    return
  }
  formError.value = ''
  emit('importCoverage', {
    revision, source_name: form.source_name.trim() || '覆盖率报告', scope: form.scope.trim() || 'repository',
    content, format: form.format,
  })
}
</script>

<template>
  <section class="checks-view stack-md" aria-label="检查与覆盖率">
    <p v-if="loading && !checks" class="card empty-box" role="status">正在加载检查结果…</p>
    <p v-else-if="!checks" class="card empty-box">尚未选择比较任务。请选择一次比较，查看检查结果。</p>
    <template v-else-if="coverage && diagnostics">
      <header class="card row-between comparison" aria-label="当前比较">
        <div class="row-gap">
          <h2 class="card-title icon-label"><UiIcon name="shield-check" :size="17" />任务 #{{ checks.task_id }}</h2>
          <code class="sha-chip" :title="checks.base_sha">{{ checks.base_sha.slice(0, 7) }}</code>
          <span class="muted" aria-label="比较至"><UiIcon name="arrow-right" /></span>
          <code class="sha-chip" :title="checks.head_sha">{{ worktree ? 'WORKTREE' : checks.head_sha.slice(0, 7) }}</code>
        </div>
        <div class="row-gap muted">
          <span v-for="count in counts.slice(0, 3)" :key="count.label">{{ count.label }} <strong>{{ count.value }}</strong></span>
        </div>
      </header>

      <section class="card" aria-label="覆盖率">
        <header class="card-head">
          <div class="row-gap">
            <h3 class="card-title">覆盖率</h3>
            <span v-if="worktree" class="badge badge-blue">不适用</span>
            <span v-else class="badge" :class="statuses[coverage.status].badge">
              {{ coverage.statusLabel.trim() || statuses[coverage.status].label }}
            </span>
          </div>
          <button v-if="mayImport" type="button" class="btn btn-sm" :aria-expanded="importOpen" @click="importOpen = !importOpen">
            <UiIcon :name="importOpen ? 'close' : 'plus'" />{{ importOpen ? '收起导入表单' : '导入覆盖率报告' }}
          </button>
        </header>
        <div class="pad-md stack-md">
          <div class="stack-sm">
            <p v-if="!worktree && coverage.reason">{{ coverage.reason }}</p>
            <p v-if="worktree" class="muted">工作区预审快照不支持绑定覆盖率报告，请基于固定提交 SHA 或 PR 导入。</p>
            <p v-else-if="coverage.status === 'not_imported'" class="muted">
              尚未导入覆盖率报告。请导入目标提交的 Cobertura XML 或 Coverage.py / Vitest JSON 报告。
            </p>
            <div v-else-if="coverage.status === 'revision_mismatch'" class="alert-bar danger stack-sm" role="alert">
              <strong>报告版本与目标提交不匹配，无法用于当前比较。</strong>
              <div class="grid-2">
                <div>报告 SHA <code>{{ report?.revision || '—' }}</code></div>
                <div>目标 SHA <code>{{ checks.head_sha }}</code></div>
              </div>
            </div>
            <p v-else-if="coverage.status === 'not_applicable'" class="muted">本次比较没有可执行的变更行，变更行覆盖率不适用。</p>
            <div v-else-if="coverage.status === 'partial'" class="alert-bar warning stack-sm">
              <strong>仅统计报告范围内的变更行。以下变更文件未纳入导入报告</strong>
              <ul v-if="coverage.missingFiles.length">
                <li v-for="path in coverage.missingFiles" :key="path"><code>{{ path }}</code></li>
              </ul>
            </div>
          </div>

          <template v-if="mayImport">
            <p v-if="importError" class="alert-bar danger" role="alert">{{ importError }}</p>
            <form v-if="importOpen" class="stack-sm import-form" aria-label="导入覆盖率报告" @submit.prevent="submitCoverage">
              <div class="grid-4">
                <label>绑定提交 SHA
                  <input v-model="form.revision" name="revision" type="text" spellcheck="false" />
                </label>
                <label>报告来源
                  <input v-model="form.source_name" name="source_name" type="text" placeholder="pytest-cov XML / coverage.py JSON" />
                </label>
                <label>统计范围
                  <input v-model="form.scope" name="scope" type="text" placeholder="tinydb/ 或全仓库" />
                </label>
                <label>报告格式
                  <select v-model="form.format" name="format">
                    <option value="auto">自动识别</option>
                    <option value="cobertura_xml">Cobertura XML</option>
                    <option value="coverage_json">Coverage JSON</option>
                  </select>
                </label>
              </div>
              <label>选择本地文件
                <input type="file" accept=".xml,.json" :disabled="reading || importing" @change="readFile" />
              </label>
              <p v-if="reading || loadedFile" class="muted" role="status">{{ reading ? '正在读取报告…' : `已加载 ${loadedFile}` }}</p>
              <label>或直接粘贴报告内容
                <textarea v-model="form.content" name="content" rows="5" spellcheck="false" :disabled="reading" placeholder="XML / JSON"></textarea>
              </label>
              <p v-if="formError" role="alert" class="alert-bar danger">{{ formError }}</p>
              <div class="row-end">
                <button type="submit" class="btn btn-primary" :disabled="importing || reading">
                  <UiIcon v-if="importError" name="refresh" />{{ importing ? '正在导入…' : importError ? '重试导入' : '导入覆盖率报告' }}
                </button>
              </div>
            </form>
          </template>

          <dl class="metrics">
            <div v-for="metric in metrics" :key="metric.label">
              <dt>{{ metric.label }}</dt>
              <dd class="row-gap">
                <strong>{{ metric.value }}</strong>
                <span v-if="metric.detail" class="muted">{{ metric.detail }}</span>
              </dd>
            </div>
          </dl>
          <dl v-if="report" class="report-meta">
            <div><dt>报告来源</dt><dd>{{ report.source_name || '—' }}</dd></div>
            <div><dt>统计范围</dt><dd>{{ report.scope || '—' }}</dd></div>
            <div><dt>格式</dt><dd>{{ report.format }}</dd></div>
            <div><dt>采集时间</dt><dd>{{ report.collected_at || '—' }}</dd></div>
            <div><dt>绑定 SHA</dt><dd><code>{{ report.revision }}</code></dd></div>
            <div><dt>报告文件数</dt><dd>{{ report.file_count }}</dd></div>
          </dl>
          <p class="muted">覆盖率来自导入的目标仓库覆盖率报告，与 ImpactTrace 平台自身测试覆盖率区分统计。</p>

          <section v-if="canEvaluateChanges" class="uncovered stack-sm" aria-label="未覆盖的变更行">
            <h4 class="card-title">未覆盖的变更行</h4>
            <p v-if="!uncoveredFiles.length" class="muted">报告范围内未发现未覆盖的变更行。</p>
            <div v-for="file in uncoveredFiles" :key="file.path" class="row-between">
              <div class="row-gap">
                <code>{{ file.path }}</code>
                <span class="muted">已覆盖 {{ file.coveredChangedLines.length }} / {{ file.changedExecutableLines.length }} 行 · {{ formatRate(file.changedLineRate) }}</span>
              </div>
              <div class="row-gap">
                <button v-for="line in file.uncoveredChangedLines" :key="line" type="button" class="code-chip" :title="`${file.path}:L${line}`"
                  @click="emit('openSource', { path: file.path, line, revision: 'head', label: `${file.path}:L${line}` })">L{{ line }}</button>
              </div>
            </div>
          </section>
        </div>
      </section>

      <div class="split-2">
        <section class="card" aria-label="仓库已有测试线索">
          <header class="card-head">
            <h3 class="card-title">仓库已有测试线索</h3>
            <span class="badge badge-amber">未执行 · 静态关联</span>
          </header>
          <p v-if="!checks.existingTests.length" class="empty-box">未找到与本次变更关联的仓库测试。</p>
          <ul v-else class="test-list">
            <li v-for="item in checks.existingTests" :key="`${item.revision}:${item.path}:${item.line}:${item.symbolName}`">
              <button type="button" class="row-between test-link"
                @click="emit('openSource', { path: item.path, line: item.line, revision: item.revision, label: item.symbolName })">
                <span class="test-location">
                  <strong>{{ item.symbolName }}</strong>
                  <code class="muted">{{ item.path }}:{{ item.line }}</code>
                </span>
                <span class="row-gap">
                  <span class="badge">{{ testSources[item.source] }}</span>
                  <code class="sha-chip">{{ item.revision }}</code>
                  <span class="badge badge-amber">未执行</span>
                </span>
              </button>
            </li>
          </ul>
        </section>

        <section class="card" aria-label="模型建议新增/补充测试">
          <header class="card-head">
            <h3 class="card-title icon-label"><UiIcon name="sparkles" />模型建议新增/补充测试</h3>
            <span class="badge badge-blue">建议项 · 非仓库已有测试</span>
          </header>
          <p v-if="!checks.suggestedTests.length" class="empty-box">暂无新增或补充测试建议。</p>
          <ol v-else class="suggestions stack-sm">
            <li v-for="(suggestion, index) in checks.suggestedTests" :key="index">{{ suggestion }}</li>
          </ol>
        </section>
      </div>

      <section class="card" aria-label="静态解析与传播诊断">
        <header class="card-head"><h3 class="card-title">静态解析与传播诊断</h3></header>
        <div class="pad-md stack-md">
          <dl class="diagnostic-counts">
            <div v-for="count in counts" :key="count.label">
              <dt>{{ count.label }}</dt>
              <dd>{{ count.value }}</dd>
            </div>
          </dl>
          <p v-if="taskStatus === 'failed'" class="alert-bar danger" role="alert">分析失败，静态分析未完成，请重新分析。</p>
          <p v-if="diagnostics.truncated" class="alert-bar warning" role="alert">
            影响传播已截断。{{ diagnostics.truncationReason || '已达到传播深度或条目数量上限。' }}
          </p>
          <div v-if="diagnostics.parseErrorFiles || diagnostics.parseErrorFilePaths.length" class="alert-bar danger stack-sm" role="alert">
            <strong>解析失败文件</strong>
            <ul v-if="diagnostics.parseErrorFilePaths.length">
              <li v-for="path in diagnostics.parseErrorFilePaths" :key="path"><code>{{ path }}</code></li>
            </ul>
            <p v-else>有 {{ diagnostics.parseErrorFiles }} 个文件解析失败，未提供路径。</p>
          </div>
          <div v-if="diagnostics.skippedFiles.length" class="stack-sm">
            <h4 class="card-title">跳过文件</h4>
            <ul>
              <li v-for="file in diagnostics.skippedFiles" :key="file.path">
                <code>{{ file.path }}</code> <span class="muted">{{ file.reason }}</span>
              </li>
            </ul>
          </div>
          <div v-if="diagnostics.unresolvedCallCount || diagnostics.unresolvedCalls.length" class="stack-sm calls">
            <button type="button" class="btn btn-sm" :aria-expanded="callsOpen" @click="callsOpen = !callsOpen">
              <UiIcon name="chevron-right" class="calls-chevron" />{{ callsOpen ? '收起' : '展开' }}未解析动态调用 <span class="badge">{{ diagnostics.unresolvedCallCount }}</span>
            </button>
            <template v-if="callsOpen">
              <p v-if="!diagnostics.unresolvedCalls.length" class="muted">未提供调用位置。</p>
              <div v-for="(call, index) in diagnostics.unresolvedCalls" :key="index" class="row-between">
                <code class="icon-label" :aria-label="`${call.caller} 调用 ${call.target}`">
                  <span>{{ call.caller }}</span><UiIcon name="arrow-right" :size="14" /><span>{{ call.target }}</span>
                </code>
                <span class="badge">{{ call.revision === 'base' ? '旧版' : '新版' }}</span>
                <button type="button" class="code-chip"
                  @click="emit('openSource', { path: call.path, line: call.line, revision: call.revision || 'head', label: `${call.caller} -> ${call.target}` })">
                  {{ call.path }}:L{{ call.line }}
                </button>
              </div>
            </template>
          </div>
          <p v-else-if="taskStatus !== 'failed' && !diagnostics.parseErrorFiles && !diagnostics.parseErrorFilePaths.length && !diagnostics.skippedFiles.length && !diagnostics.truncated" class="muted">
            静态分析已完成，无解析失败、跳过文件、未解析动态调用或传播截断。
          </p>
        </div>
      </section>
    </template>
  </section>
</template>

<style scoped>
.checks-view { min-width: 0; overflow-wrap: anywhere; }
.comparison { padding: 10px 16px; }
.comparison .muted { column-gap: 14px; }
.comparison strong { color: var(--primary); }
dl, ul, ol, dd { margin: 0; }
ul { padding-inline-start: 18px; }
dt { color: var(--muted); font-size: 12px; }
dd, .comparison strong { font-variant-numeric: tabular-nums; }
.metrics, .report-meta, .diagnostic-counts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.metrics { padding-block: 10px; border-block: 1px solid var(--border-soft); }
.metrics > div + div { padding-inline-start: 16px; border-inline-start: 1px solid var(--border-soft); }
.metrics strong { font-size: 1.45rem; font-weight: 600; }
.metrics dd { align-items: baseline; gap: 2px 10px; }
.report-meta { font-size: 12px; color: var(--secondary); }
.report-meta dd { margin-top: 2px; }
.diagnostic-counts { grid-template-columns: repeat(6, minmax(0, 1fr)); }
.diagnostic-counts dd { font-size: 1.2rem; font-weight: 600; }
.alert-bar.stack-sm { align-items: stretch; }
.warning { color: var(--amber-fg); background: var(--amber-bg); border-color: var(--amber-border); }
.danger { color: var(--red-fg); background: var(--red-bg); border-color: var(--red-border); }
.import-form { padding: 12px; background: var(--subtle); border: 1px solid var(--border-soft); border-radius: 6px; }
.import-form label { min-width: 0; }
.import-form input[name="revision"], .import-form textarea { font: 12px/1.5 var(--mono); }
.import-form textarea { resize: vertical; }
.uncovered { padding-top: 12px; border-top: 1px solid var(--border-soft); }
.code-chip { max-width: 100%; overflow-wrap: anywhere; text-align: left; }
.test-list { list-style: none; padding: 0; }
.test-list li + li { border-top: 1px solid var(--border-soft); }
.test-link { width: 100%; padding: 10px 16px; background: var(--surface); border: 0; text-align: left; overflow-wrap: anywhere; }
.test-link:hover { background: var(--subtle); }
.test-location { display: grid; gap: 3px; color: var(--accent); }
.suggestions { padding: 12px 16px 12px 36px; white-space: pre-wrap; }
.suggestions li::marker { color: var(--blue-fg); font-weight: 600; }
.calls [aria-expanded="true"] .calls-chevron { transform: rotate(90deg); }
.calls .btn { align-self: flex-start; }
@media (max-width: 960px) {
  .split-2 { grid-template-columns: minmax(0, 1fr); }
  .report-meta, .import-form .grid-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .diagnostic-counts { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 640px) {
  .metrics, .report-meta, .import-form .grid-4, .danger .grid-2 { grid-template-columns: minmax(0, 1fr); }
  .metrics > div + div { padding: 0; border: 0; }
  .metrics > div { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px; }
  .report-meta > div { display: grid; grid-template-columns: 6em minmax(0, 1fr); }
  .report-meta dd { margin: 0; }
  .diagnostic-counts { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
