<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import {
  api, ApiError, exportAnalysis, type AnalysisDetail, type AnalysisResult, type AnalysisSummary, type Anchor,
  type ChecksPayload, type Commit, type DrawerFocus, type User,
  type FileChange, type FlowComparison, type FlowStep, type MaintenanceNote, type RepoRefs, type RepoTopology, type ReviewRecord,
} from '../api'
import TopologyCanvas from './TopologyCanvas.vue'
import FlowDiffCanvas from './FlowDiffCanvas.vue'
import ChecksView from './ChecksView.vue'
import UiIcon from './UiIcon.vue'

const props = withDefaults(defineProps<{
  projectId: number
  canWrite: boolean
  canManageNotes?: boolean
  canReview?: boolean
  currentUser?: User
  currentUserId?: number
  memberCount?: number
  notes?: MaintenanceNote[]
  llmConfigured: boolean
  commits: Commit[]
  refsData?: RepoRefs | null
  canFetch?: boolean
  analyses: AnalysisSummary[]
  presetCompare?: { base: string; head: string; title: string; taskType?: 'commit_compare' | 'pull_request' } | null
  initialTaskId?: number | null
}>(), { canReview: undefined, canManageNotes: undefined })

const emit = defineEmits<{
  inspect: [focus: DrawerFocus]
  openAnchor: [anchor: Anchor, revision: string]
  analysesChanged: [task: AnalysisSummary]
  refsUpdated: [value: RepoRefs]
  notesChanged: []
  openArchitecture: [detail: AnalysisDetail]
  presetConsumed: []
  selectTask: [id: number | null]
  revisionChanged: [revision: string]
}>()

const verdictLabel = { approved: '通过', attention: '需关注', needs_work: '需修改' }
const testLabel = { not_run: '未执行', passed: '测试通过', failed: '未通过', blocked: '受阻' }
const testNotes = {
  not_run: ['未执行原因', '说明尚未执行测试的原因'],
  passed: ['测试通过说明', '填写检查对象、命令或步骤与通过结果摘要'],
  failed: ['测试失败说明', '填写检查对象、命令或步骤与失败结果摘要'],
  blocked: ['测试受阻原因', '说明受阻原因及缺少的条件'],
}
const typeLabels = { pull_request: '站内 PR', commit_compare: '历史双提交对比', ai_change: 'AI 修改记录' }
const modes = { pull_request: 'Pull Request', commit_compare: '固定双提交对比', ai_change: 'AI 修改记录' }
const statusLabels = { completed: '完成', partial: '部分完成', failed: '失败' }
const llmLabels = { not_requested: '未请求', generated: '已生成', failed: '失败', not_configured: '未配置' }
const refFields = ['base_ref', 'head_ref'] as const
const formats = { markdown: 'Markdown', json: 'JSON' }
const fileLabel = { added: '新增', modified: '修改', deleted: '删除', renamed: '重命名', untracked: '未跟踪' }
const commitHash = /^(?:[a-f0-9]{40}|[a-f0-9]{64})$/i

const screen = ref<'list' | 'create' | 'detail'>('list')
const tab = ref<'impact' | 'flows' | 'checks' | 'files' | 'reviews'>('impact')
const current = ref<AnalysisDetail | null>(null)
const selectedId = ref<number | null>(null)
const loading = ref(false)
const saving = ref(false)
const explaining = ref(false)
const retrying = ref(false)
const exporting = ref<keyof typeof formats | null>(null)
const checks = ref<ChecksPayload | null>(null)
const checksLoading = ref(false)
const checksError = ref('')
const importing = ref(false)
const importError = ref('')
const fetching = ref(false)
const fetchNote = ref('')
const error = ref('')
const reviewing = ref(false)
const draftType = ref<AnalysisSummary['task_type']>('pull_request')
const converted = ref<number[]>([])
const expandedFile = ref('')
watch(() => props.notes, () => { converted.value = [] })
let requestVersion = 0
let checksVersion = 0
onBeforeUnmount(() => { requestVersion++; checksVersion++ })

const emptyDraft = {
  title: '', base_ref: '', head_ref: '', user_prompt: '', raw_log: '', raw_log_source: '', missing_stages: '', use_llm: false,
}
const form = reactive({ ...emptyDraft })
const reviewForm = reactive({
  verdict: 'approved' as ReviewRecord['verdict'],
  comment: '',
  test_status: 'not_run' as ReviewRecord['test_status'],
  test_notes: '',
})

const mayAnalyze = computed(() => props.canWrite && props.currentUser?.role !== 'reviewer')
const mayManageNotes = computed(() => props.canManageNotes ?? props.canWrite)
const coverageRevision = computed(() => current.value?.head_sha.trim().toUpperCase() === 'WORKTREE' ? '' : current.value?.head_sha)
const mayImportCoverage = computed(() => mayAnalyze.value && Boolean(coverageRevision.value))
const isPr = computed(() => current.value?.task_type === 'pull_request')
const requiresPeer = computed(() => isPr.value && current.value?.created_by === (props.currentUser?.id ?? props.currentUserId) && (props.memberCount ?? 0) >= 2)
const mayReview = computed(() => (props.canReview ?? props.canWrite) && props.currentUser?.role !== 'developer'
  && !requiresPeer.value && current.value?.status !== 'failed')
const frozen = computed(() => Boolean(current.value?.reviews?.length || current.value?.review_count))
const summary = computed(() => current.value?.result?.plainSummary)
const llmError = computed(() => current.value?.llm_meta?.llmError || summary.value?.llmError)
const staticGaps = computed(() => {
  const diagnostics = current.value?.result?.diagnostics ?? current.value?.diagnostics
  return Boolean(diagnostics?.parseErrorFiles || diagnostics?.skippedFiles?.length || diagnostics?.truncated)
})
const missingStages = computed(() => {
  const stages = current.value?.missing_stages || current.value?.result?.rawLogMeta?.missingStages
  return Array.isArray(stages) ? stages.join('、') : stages
})
const flows = computed(() => current.value?.result?.flowComparisons ?? [])
const worktree = computed(() => draftType.value === 'commit_compare' && form.base_ref === 'HEAD' && form.head_ref === 'WORKTREE')
const branches = computed(() => props.refsData?.branches.filter(branch => branch.name !== 'WORKTREE') ?? [])
const remoteBranches = computed(() => props.refsData?.remote_branches ?? [])
const revisions = computed(() => new Map([
  ...branches.value.map(branch => [branch.name, branch.sha] as const),
  ...remoteBranches.value.map(branch => [branch.name, branch.sha] as const),
  ...(props.refsData?.tags ?? []).map(tag => [tag.name, tag.short_sha] as const),
  ...props.commits.map(commit => [commit.sha, commit.sha] as const),
]))
const extraRevisions = computed(() => {
  const listed = draftType.value === 'pull_request' ? revisions.value : new Set(revisions.value.values())
  return [...new Set([form.base_ref, form.head_ref])].filter(value => value && !listed.has(value))
})
const invalidSha = computed(() => draftType.value !== 'pull_request' && !worktree.value &&
  refFields.some(key => form[key] && !/^[0-9a-f]{4,64}$/i.test(form[key])))
const sameRevision = computed(() => Boolean(form.base_ref && form.head_ref &&
  (revisions.value.get(form.base_ref) ?? form.base_ref) === (revisions.value.get(form.head_ref) ?? form.head_ref)))
const canCreate = computed(() => mayAnalyze.value && !invalidSha.value && Boolean(form.title.trim() && form.base_ref.trim() && form.head_ref.trim())
  && (draftType.value !== 'pull_request' || !sameRevision.value)
  && (draftType.value !== 'ai_change' || Boolean(form.user_prompt.trim())))
const files = computed(() => current.value?.result?.fileChanges ?? [])
const filesByPath = computed(() => new Map(files.value.map(file => [file.path, file])))
const architecture = computed(() => {
  const impact = current.value?.result?.architectureImpact
  return Array.isArray(impact) ? impact : []
})
const callers = computed(() => {
  const radius = current.value?.result?.impactRadius
  return radius?.length ? radius : architecture.value.flatMap(module => module.callers)
})
const impact = computed(() => {
  const result = current.value?.result
  const legacy = result?.architectureImpact
  return result?.impactTopology ?? (legacy && !Array.isArray(legacy) ? {
    changedL1: legacy.changedModules, affectedL1: legacy.affectedModules,
    changedL2: [], affectedL2: [], changedFiles: files.value.map(file => file.path),
  } : undefined)
})
const hasImpact = computed(() => Boolean(impact.value &&
  (impact.value.changedL1.length || impact.value.affectedL1.length || impact.value.changedL2.length || impact.value.affectedL2.length)))
const impactLevel = ref<'L1' | 'L2'>('L1')
const impactSelection = ref('')
const topologies = ref<{ snapshot: RepoTopology; side: 'head' | 'base' }[]>([])
watch([() => props.projectId, () => current.value?.head_sha, () => current.value?.base_sha, hasImpact],
  async ([project, head, base, visible], _, onCleanup) => {
    let active = true
    onCleanup(() => { active = false })
    topologies.value = []
    if (!visible || !head) return
    const snapshots = await Promise.all([...new Set([head, base].filter(Boolean))].map(async revision => {
      const snapshot = await api<RepoTopology>(`/projects/${project}/topology?revision=${encodeURIComponent(revision!)}`).catch(() => null)
      const side: 'head' | 'base' = revision === head ? 'head' : 'base'
      return snapshot ? [{ snapshot, side }] : []
    }))
    if (active) topologies.value = snapshots.flat()
  })

const impactGraph = computed(() => {
  const change = impact.value
  if (!change) return { nodes: [], edges: [] }
  const l1 = impactLevel.value === 'L1'
  const changed = new Set(l1 ? change.changedL1 : change.changedL2)
  const affected = new Set(l1 ? change.affectedL1 : change.affectedL2)
  const details = new Map<string, { title: string; description: string; paths: Set<string> }>()
  const edges = new Map<string, RepoTopology['l1']['edges'][number]>()
  for (const { snapshot, side } of topologies.value) {
    const graphs = l1 ? [snapshot.l1] : Object.values(snapshot.l2)
    for (const graph of graphs) {
      for (const edge of graph.semanticEdges?.length ? graph.semanticEdges : graph.edges) {
        const key = JSON.stringify([edge.from, edge.to, edge.kind])
        const existing = edges.get(key)
        if (existing && (existing.anchors?.length || !edge.anchors?.length)) continue
        edges.set(key, { ...edge, anchors: edge.anchors?.map(anchor => ({ ...anchor, revision: side })) })
      }
      for (const node of graph.nodes) {
        const item = details.get(node.id) ?? { title: node.title, description: node.description, paths: new Set<string>() }
        const paths = 'filePaths' in node ? node.filePaths : snapshot.l2[node.id]?.nodes.flatMap(sub => sub.filePaths) ?? []
        for (const path of paths) item.paths.add(path)
        details.set(node.id, item)
      }
    }
  }
  return {
    nodes: [...new Set([...changed, ...affected])].map(id => {
      const node = details.get(id)
      const related = files.value.filter(file => node?.paths.has(file.path) || Boolean(file.oldPath && node?.paths.has(file.oldPath)))
      return {
        id, title: node?.title || id, subtitle: node?.description || '', related,
        status: changed.has(id) ? 'changed' as const : 'affected' as const,
        metricsText: `${related.length} 个改动文件`,
      }
    }),
    edges: [...edges.values()],
  }
})
const relatedFiles = computed(() => impactGraph.value.nodes.find(node => node.id === impactSelection.value)?.related ?? [])
const reviewFormValid = computed(() => Boolean(reviewForm.comment.trim() && reviewForm.test_notes.trim()))

function badges(item: AnalysisSummary) {
  const verdict = item.latest_verdict
  return [
    { text: typeLabels[item.task_type], color: 'blue' },
    { text: '分析 · ' + statusLabels[item.status], color: { completed: 'green', partial: 'amber', failed: 'red' }[item.status] },
    { text: '模型 · ' + llmLabels[item.llm_status], color: { generated: 'green', not_configured: 'amber', failed: 'red', not_requested: '' }[item.llm_status] },
    { text: '审阅 · ' + (verdict ? verdictLabel[verdict] : '待审核'), color: verdict ? { approved: 'green', attention: 'amber', needs_work: 'red' }[verdict] : '' },
  ]
}

function fixedRefs(item: AnalysisSummary) {
  const pr = item.task_type === 'pull_request'
  return [
    ...(pr ? [{ label: '目标分支顶端 base_tip', sha: item.base_tip_sha }] : []),
    { label: pr ? '共同祖先 merge-base' : '基准', sha: item.base_sha },
    { label: item.head_sha === 'WORKTREE' || item.head_ref === 'WORKTREE' ? '采集时工作区快照' : '来源提交 head', sha: item.head_sha },
  ]
}

function dateLabel(time: number) {
  return new Date(time * 1000).toLocaleDateString('zh-CN')
}

function refLabel(revision: string) {
  return commitHash.test(revision) ? revision.slice(0, 7) : revision
}

function resetReview() {
  reviewing.value = false
  Object.assign(reviewForm, { verdict: 'approved', comment: '', test_status: 'not_run', test_notes: '' })
}

function navigate(next: typeof screen.value, id: number | null, notify = true) {
  requestVersion++
  screen.value = next
  selectedId.value = id
  current.value = null
  emit('revisionChanged', '')
  checksVersion++
  checks.value = null; checksLoading.value = false; checksError.value = ''
  importing.value = false; importError.value = ''
  explaining.value = false; retrying.value = false; exporting.value = null
  loading.value = false
  saving.value = false
  fetching.value = false
  fetchNote.value = ''
  error.value = ''
  resetReview()
  converted.value = []
  expandedFile.value = ''
  impactLevel.value = 'L1'; impactSelection.value = ''
  if (notify) emit('selectTask', id)
}

function startDraft(preset?: NonNullable<typeof props.presetCompare>) {
  if (!mayAnalyze.value) return
  navigate('create', null)
  draftType.value = preset?.taskType ?? 'pull_request'
  Object.assign(form, emptyDraft, { base_ref: preset?.base ?? '', head_ref: preset?.head ?? '', title: preset?.title ?? '' })
  fillDefaultBase()
}

function changeMode(mode: typeof draftType.value) {
  if (mode === draftType.value) return
  if (worktree.value) {
    form.base_ref = ''; form.head_ref = ''
    if (form.title === '工作区变动预审') form.title = ''
  }
  draftType.value = mode
  error.value = ''
  if (mode === 'pull_request') {
    for (const key of refFields) if (form[key] === 'WORKTREE') form[key] = ''
    fillDefaultBase()
  } else {
    for (const key of refFields) {
      form[key] = revisions.value.get(form[key]) ?? form[key]
    }
  }
}

function previewWorktree() {
  form.base_ref = 'HEAD'
  form.head_ref = 'WORKTREE'
  if (!form.title.trim()) form.title = '工作区变动预审'
}

async function fetchOrigin() {
  if (!props.canFetch || !mayAnalyze.value || props.refsData?.has_origin === false || fetching.value) return
  const request = requestVersion
  fetching.value = true
  fetchNote.value = ''
  error.value = ''
  try {
    const result = await api<RepoRefs>(`/projects/${props.projectId}/git/fetch`, 'POST')
    if (request !== requestVersion) return
    emit('refsUpdated', result)
    const fetched = new Set(result.remote_branches?.map(branch => branch.name))
    if (remoteBranches.value.some(b => b.name === form.head_ref) && !fetched.has(form.head_ref)) form.head_ref = ''
    if (remoteBranches.value.some(b => b.name === form.base_ref) && !fetched.has(form.base_ref)) form.base_ref = ''
    fetchNote.value = `已读取 ${fetched.size} 个远端分支。`
  } catch (err) {
    if (request === requestVersion) error.value = err instanceof Error ? err.message : '同步远端分支失败'
  } finally {
    if (request === requestVersion) fetching.value = false
  }
}

function fillDefaultBase() {
  if (screen.value !== 'create' || draftType.value !== 'pull_request' || form.base_ref) return
  if (props.canFetch && !form.head_ref) {
    const target = remoteBranches.value.find(branch => ['origin/main', 'origin/master'].includes(branch.name))
    if (target) { form.base_ref = target.name; return }
  }
  const head = form.head_ref || props.refsData?.current_branch
  const headSha = revisions.value.get(head ?? '') ?? head
  const candidates = branches.value.filter(branch => branch.name !== head && branch.sha !== headSha)
  form.base_ref = (candidates.find(branch => branch.name === 'main' || branch.name === 'master') ?? candidates[0])?.name || ''
}

watch(() => props.refsData, fillDefaultBase)

async function openAnalysis(taskId: number, notify = true) {
  if (screen.value !== 'detail') tab.value = 'impact'
  navigate('detail', taskId, notify)
  const request = requestVersion
  loading.value = true
  try {
    const detail = await api<AnalysisDetail>(`/projects/${props.projectId}/analyses/${taskId}`)
    if (request === requestVersion) current.value = detail
  } catch (err) {
    if (request === requestVersion) error.value = err instanceof Error ? err.message : '读取失败'
  } finally {
    if (request === requestVersion) loading.value = false
  }
}

watch([() => props.projectId, () => props.initialTaskId], ([project, task], previous) => {
  if (previous?.[0] !== project || task !== selectedId.value) {
    if (task != null) void openAnalysis(task, false)
    else navigate('list', null, false)
  }
}, { immediate: true })

watch(() => props.presetCompare, preset => {
  if (!preset) return
  startDraft(preset)
  emit('presetConsumed')
}, { immediate: true })

function showCreated(created: AnalysisDetail) {
  if (screen.value === 'create') tab.value = 'impact'
  navigate('detail', created.id)
  current.value = created
  emit('analysesChanged', created)
}

async function createAnalysis() {
  if (!canCreate.value || saving.value || fetching.value) return
  const request = requestVersion
  saving.value = true
  error.value = ''
  try {
    const created = await api<AnalysisDetail>(`/projects/${props.projectId}/analyses`, 'POST', {
      task_type: draftType.value,
      title: form.title.trim(),
      base_ref: form.base_ref.trim(),
      head_ref: form.head_ref.trim(),
      user_prompt: form.user_prompt.trim(),
      use_llm: form.use_llm,
      ...(draftType.value === 'ai_change' && {
        raw_log: form.raw_log, raw_log_source: form.raw_log_source.trim(), missing_stages: form.missing_stages.trim(),
      }),
    })
    if (request !== requestVersion) return
    showCreated(created)
  } catch (err) {
    if (request === requestVersion) error.value = err instanceof Error ? err.message : '创建审阅任务失败。'
  } finally {
    if (request === requestVersion) saving.value = false
  }
}

async function retryAnalysis() {
  if (!current.value || !mayAnalyze.value || retrying.value) return
  const request = requestVersion
  retrying.value = true
  error.value = ''
  try {
    const created = await api<AnalysisDetail>(`/projects/${props.projectId}/analyses/${current.value.id}/retry`, 'POST')
    if (request === requestVersion) showCreated(created)
  } catch (err) {
    if (request === requestVersion) error.value = err instanceof Error ? err.message : '重新分析失败'
  } finally {
    if (request === requestVersion) retrying.value = false
  }
}

async function download(format: keyof typeof formats) {
  if (!current.value || exporting.value) return
  const request = requestVersion
  exporting.value = format
  error.value = ''
  try {
    await exportAnalysis(props.projectId, current.value.id, format)
  } catch (err) {
    if (request === requestVersion) error.value = err instanceof Error ? err.message : '导出失败'
  } finally {
    if (request === requestVersion) exporting.value = null
  }
}

async function loadChecks() {
  if (!current.value) return
  const request = ++checksVersion
  checksLoading.value = true
  checksError.value = ''
  try {
    const payload = await api<ChecksPayload>(`/projects/${props.projectId}/analyses/${current.value.id}/checks`)
    if (request === checksVersion) checks.value = payload
  } catch (err) {
    if (request === checksVersion) checksError.value = err instanceof Error ? err.message : '读取检查结果失败'
  } finally {
    if (request === checksVersion) checksLoading.value = false
  }
}

watch(current, task => { if (task) emit('revisionChanged', task.head_sha) })
watch([tab, () => current.value?.id], ([next, id]) => {
  if (next === 'checks' && id != null) void loadChecks()
})

type CoverageImport = Parameters<NonNullable<InstanceType<typeof ChecksView>['$props']['onImportCoverage']>>[0]
async function importCoverage(payload: CoverageImport) {
  if (!mayImportCoverage.value || importing.value || !current.value) return
  const request = requestVersion
  importing.value = true
  importError.value = ''
  try {
    await api(`/projects/${props.projectId}/coverage`, 'POST', payload)
    if (request === requestVersion) await loadChecks()
  } catch (err) {
    if (request === requestVersion) importError.value = err instanceof Error ? err.message : '覆盖率导入失败'
  } finally {
    if (request === requestVersion) importing.value = false
  }
}

async function explainWithAi() {
  if (!current.value || current.value.status === 'failed' || explaining.value || frozen.value ||
      !mayAnalyze.value || !props.llmConfigured || saving.value) return
  const request = requestVersion
  explaining.value = true
  error.value = ''
  try {
    const updated = await api<AnalysisDetail>(`/projects/${props.projectId}/analyses/${current.value.id}/explain`, 'POST')
    if (request !== requestVersion) return
    current.value = updated
    converted.value = []
    emit('analysesChanged', updated)
    if (checks.value || tab.value === 'checks') await loadChecks()
  } catch (err) {
    if (request === requestVersion) error.value = err instanceof Error ? err.message : 'AI 解读失败'
  } finally {
    if (request === requestVersion) explaining.value = false
  }
}

async function submitReview() {
  const detail = current.value
  if (!detail || !mayReview.value || !reviewFormValid.value || saving.value || explaining.value) return
  const request = requestVersion
  saving.value = true
  error.value = ''
  try {
    const record = await api<ReviewRecord>(`/projects/${props.projectId}/analyses/${detail.id}/reviews`, 'POST', {
      ...reviewForm,
      comment: reviewForm.comment.trim(),
      test_notes: reviewForm.test_notes.trim(),
    })
    if (request !== requestVersion) return
    current.value = {
      ...detail,
      latest_verdict: record.verdict,
      review_count: detail.review_count + 1,
      reviews: [record, ...detail.reviews],
    }
    resetReview()
    emit('analysesChanged', current.value)
  } catch (err) {
    if (request === requestVersion) {
      error.value = err instanceof ApiError && err.status === 403 ? `无法签署。 ${err.message}`
        : err instanceof Error ? err.message : '提交审阅失败。'
    }
  } finally {
    if (request === requestVersion) saving.value = false
  }
}

function openSource(anchor: Anchor, side?: 'base' | 'head') {
  if (!current.value) return
  const revision = (side ?? anchor.revision) === 'base' ? current.value.base_sha : current.value.head_sha
  emit('openAnchor', anchor, revision)
}

function firstDiffLine(diff: string, side: 'base' | 'head') {
  const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/m.exec(diff)
  return Math.max(1, Number(hunk?.[side === 'base' ? 1 : 2] ?? 1))
}

function openFile(file: FileChange, side: 'base' | 'head' = file.status === 'deleted' ? 'base' : 'head') {
  const path = side === 'base' ? file.oldPath || file.path : file.path
  openSource({ path, line: firstDiffLine(file.diff, side), label: path }, side)
}

function inspectFlowStep(flow: FlowComparison, step: FlowStep, side: 'base' | 'head') {
  if (!current.value) return
  emit('inspect', {
    title: `${flow.plainTitle} · ${side === 'base' ? '旧版' : '新版'}步骤 ${step.stepNo}`,
    subtitle: step.what,
    howPlain: `${step.why}\n\n${step.howPlain}`,
    targetType: 'flow',
    targetKey: flow.path,
    revision: side === 'base' ? current.value.base_sha : current.value.head_sha,
    anchors: step.anchors,
    filePath: step.anchors[0]?.path || flow.path, taskId: current.value.id,
  })
}

function inspectTask() {
  if (!current.value) return
  emit('inspect', {
    title: current.value.title, subtitle: '审阅任务批注', howPlain: '',
    targetType: 'pr', targetKey: `task-${current.value.id}`, revision: current.value.head_sha, anchors: [], taskId: current.value.id,
  })
}

function inspectDiff(file: FileChange, side: 'base' | 'head' = file.status === 'deleted' ? 'base' : 'head', line?: number) {
  if (!current.value) return
  const path = side === 'base' ? file.oldPath || file.path : file.path
  emit('inspect', {
    title: line ? `${path} · 第 ${line} 行` : path, subtitle: '文件差异批注', howPlain: '',
    targetType: line ? 'line' : 'file', targetKey: line ? `${path}::${line}` : path,
    revision: side === 'base' ? current.value.base_sha : current.value.head_sha,
    anchors: file.binary ? [] : [{ path, line: line ?? firstDiffLine(file.diff, side), label: path }],
    filePath: path, lineNumber: line ?? 0, taskId: current.value.id,
  })
}

function diffRows(diff: string) {
  let base = 0, head = 0
  return diff.replace(/\r?\n$/, '').split('\n').map(text => {
    const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(text)
    if (hunk) {
      base = Number(hunk[1]); head = Number(hunk[2])
      return { text, kind: 'hunk' }
    }
    if (base && text.startsWith('-')) return { text, kind: 'del', side: 'base' as const, line: base++ }
    if (head && text.startsWith('+')) return { text, kind: 'add', side: 'head' as const, line: head++ }
    if (base && head && text.startsWith(' ')) {
      base++
      return { text, kind: '', side: 'head' as const, line: head++ }
    }
    return { text, kind: 'meta' }
  })
}

type Risk = AnalysisResult['plainSummary']['riskPoints'][number]
function riskAlreadyNoted(point: Risk, index: number) {
  const anchor = point.anchors[0]
  return converted.value.includes(index) || props.notes?.some(note => note.task_id === current.value?.id &&
    note.kind === 'issue' && note.title === point.title.slice(0, 200) &&
    (note.file_path || '') === (anchor?.path || '') && (note.line_number || 0) === (anchor?.line || 0))
}

async function noteRisk(point: Risk, index: number) {
  if (!mayManageNotes.value || !current.value || saving.value || riskAlreadyNoted(point, index)) return
  const request = requestVersion
  const anchor = point.anchors[0]
  saving.value = true; error.value = ''
  try {
    await api(`/projects/${props.projectId}/notes`, 'POST', {
      kind: 'issue', target_type: anchor ? 'line' : 'symbol',
      target_key: anchor ? `${anchor.path}::${anchor.line}`.slice(0, 300) : `task-${current.value.id}`,
      target_label: point.title.slice(0, 200), title: point.title.slice(0, 200), content: (point.detail || point.title).slice(0, 4000),
      file_path: anchor?.path ?? '', line_number: anchor?.line ?? 0, task_id: current.value.id,
    })
    emit('notesChanged')
    if (request === requestVersion) converted.value.push(index)
  } catch (cause) {
    if (request === requestVersion) error.value = cause instanceof Error ? cause.message : '转换批注失败。'
  } finally {
    if (request === requestVersion) saving.value = false
  }
}
</script>

<template>
  <div class="pr-view">
    <div v-if="error" class="alert-bar err" role="alert">
      <span class="icon-label"><UiIcon name="alert" />{{ error }}</span>
      <button type="button" class="icon-close" aria-label="关闭提示" @click="error = ''"><UiIcon name="close" /></button>
    </div>

    <template v-if="screen === 'list'">
      <header class="row-between pr-heading">
        <h2 class="icon-label"><UiIcon name="git-pull-request" :size="21" />合并请求与分析记录</h2>
        <button v-if="mayAnalyze" type="button" class="btn btn-primary" @click="startDraft()"><UiIcon name="plus" />新建分析</button>
      </header>
      <section class="pr-inbox" aria-label="分析任务列表">
        <div class="pr-inbox-heading row-gap">
          <strong>{{ analyses.length }} 个任务</strong>
          <span class="muted">{{ analyses.filter(item => !item.latest_verdict && item.status !== 'failed').length }} 个待审核</span>
        </div>
        <div v-if="!analyses.length" class="empty-box">
          {{ mayAnalyze ? '可发起站内 PR、对比历史提交或记录 AI 修改。' : '暂无分析记录' }}
        </div>
        <ul v-else class="pr-list">
          <li v-for="item in analyses" :key="item.id">
            <button type="button" class="pr-list-item" @click="openAnalysis(item.id)">
              <span class="row-gap">
                <strong>{{ item.title }}</strong><span class="muted">#{{ item.id }} · {{ dateLabel(item.created_at) }}</span>
                <span v-if="item.parent_task_id" class="badge">重试自 #{{ item.parent_task_id }}</span>
              </span>
              <span class="pr-meta">
                <span v-for="badge in badges(item)" :key="badge.text" class="badge" :class="'badge-' + badge.color">{{ badge.text }}</span>
              </span>
              <span class="pr-meta">
                <span v-for="point in fixedRefs(item)" :key="point.label">{{ point.label }}
                  <code :title="point.sha">{{ refLabel(point.sha || '未记录') }}</code>
                </span>
              </span>
            </button>
          </li>
        </ul>
      </section>
    </template>

    <template v-else-if="screen === 'create' && mayAnalyze">
      <button type="button" class="pr-back" :disabled="saving" @click="navigate('list', null)"><UiIcon name="arrow-left" />返回合并请求</button>
      <header class="pr-heading"><h2>新建分析</h2></header>
      <form class="pr-form stack-md" @submit.prevent="createAnalysis">
        <nav class="pr-tabs" aria-label="分析类型">
          <button v-for="(label, mode) in modes" :key="mode" type="button" :aria-pressed="draftType === mode"
            :disabled="saving || fetching" @click="changeMode(mode)">
            <UiIcon :name="mode === 'pull_request' ? 'git-pull-request' : mode === 'commit_compare' ? 'diff' : 'sparkles'" />{{ label }}
          </button>
        </nav>
        <template v-if="draftType === 'pull_request'">
          <p class="muted">选择合入目标和待审代码。报告将记录两个分支的顶端提交及共同祖先。</p>
          <p v-if="refsData?.has_origin === false" class="muted">当前仓库未配置远端 origin，可选择本地版本。</p>
          <div v-else-if="canFetch" class="row-gap">
            <button type="button" class="btn btn-sm" :disabled="saving || fetching" @click="fetchOrigin"><UiIcon name="refresh" />{{ fetching ? '正在同步…' : '同步远端分支' }}</button>
            <span class="muted" role="status">{{ fetchNote || '已推送到 origin 的提交可以在这里同步。' }}</span>
          </div>
        </template>
        <template v-else>
          <div class="row-between">
            <p class="muted">从列表选择版本，或粘贴完整或短 SHA。报告会固定到选定的提交。</p>
            <button v-if="draftType === 'commit_compare'" type="button" class="btn btn-sm" :disabled="saving" @click="previewWorktree">工作区预审（HEAD <UiIcon name="arrow-right" :size="14" /> WORKTREE）</button>
          </div>
          <p v-if="worktree" class="pr-meta">对比最新提交 <code>HEAD</code> 与当前工作区快照 <code>WORKTREE</code>，包含未提交的改动。</p>
        </template>
        <div class="pr-form-refs">
          <div v-for="key in refFields" :key="key" class="stack-sm">
            <label>
              {{ draftType === 'pull_request' ? (key === 'base_ref' ? '合入目标' : '待审代码') : (key === 'base_ref' ? '基准版本' : '目标版本') }}
              <select v-model="form[key]" :name="(key === 'base_ref' ? 'baseRef' : 'headRef') + (draftType === 'pull_request' ? '' : 'Select')"
                :required="draftType === 'pull_request'" :disabled="saving || fetching">
                <option value="" disabled>选择分支、标签或提交</option>
                <optgroup v-if="remoteBranches.length" label="远端分支">
                  <option v-for="branch in remoteBranches" :key="branch.name" :value="draftType === 'pull_request' ? branch.name : branch.sha">{{ branch.name }} · {{ branch.short_sha }}</option>
                </optgroup>
                <optgroup v-if="branches.length" label="分支">
                  <option v-for="branch in branches" :key="branch.name" :value="draftType === 'pull_request' ? branch.name : branch.sha">{{ branch.name }} · {{ branch.short_sha }}</option>
                </optgroup>
                <optgroup v-if="refsData?.tags.length" label="标签">
                  <option v-for="tag in refsData.tags" :key="tag.name" :value="draftType === 'pull_request' ? tag.name : tag.short_sha">{{ tag.name }} · {{ tag.short_sha }}</option>
                </optgroup>
                <optgroup label="提交">
                  <option v-for="commit in commits" :key="commit.sha" :value="commit.sha">{{ commit.short_sha }} · {{ commit.subject }}</option>
                  <option v-for="revision in extraRevisions" :key="revision" :value="revision">{{ revision.slice(0, 12) }}</option>
                </optgroup>
              </select>
            </label>
            <input v-if="draftType !== 'pull_request'" v-model.trim="form[key]" :name="key === 'base_ref' ? 'baseRef' : 'headRef'"
              :aria-label="key === 'base_ref' ? '基准 SHA' : '目标 SHA'" required maxlength="200" spellcheck="false" placeholder="输入完整或短 SHA" :disabled="saving" />
          </div>
        </div>
        <p v-if="invalidSha" class="muted">请选择提交或填写完整或短 SHA（至少 4 位十六进制字符）。</p>
        <p v-else-if="sameRevision" class="muted">{{ draftType === 'pull_request' ? '目标与来源指向同一提交，请调整其中一项。' : '两个版本相同，将生成无变更报告。' }}</p>
        <label>任务标题
          <input v-model="form.title" name="analysisTitle" required maxlength="200" :disabled="saving" />
        </label>
        <label>{{ draftType === 'ai_change' ? '用户原始修改要求（必填）' : '变更说明（可选）' }}
          <textarea v-model="form.user_prompt" name="userPrompt" rows="3" maxlength="4000" :required="draftType === 'ai_change'" :disabled="saving"></textarea>
        </label>
        <template v-if="draftType === 'ai_change'">
          <label>原始操作或对话记录（可选）
            <textarea v-model="form.raw_log" name="rawLog" rows="6" maxlength="12000" :disabled="saving"></textarea>
          </label>
          <div class="pr-form-refs">
            <label>记录来源<input v-model="form.raw_log_source" name="rawLogSource" placeholder="Codex CLI / 人工粘贴" :disabled="saving" /></label>
            <label>缺失阶段说明<input v-model="form.missing_stages" name="missingStages" placeholder="未保留修改前对话" :disabled="saving" /></label>
          </div>
        </template>
        <div class="row-between">
          <label class="check-inline"><input v-model="form.use_llm" type="checkbox" name="useLlm" :disabled="saving" />创建时立即生成 AI 解读</label>
          <button type="submit" class="btn btn-primary" :disabled="saving || fetching || !canCreate">
            {{ saving ? '正在分析…' : draftType === 'pull_request' ? '创建合并请求' : worktree ? '开始工作区预审' : '创建分析' }}
          </button>
        </div>
        <p v-if="form.use_llm && !llmConfigured" class="muted">当前未配置模型，报告将保留静态分析结果。</p>
      </form>
    </template>

    <template v-else>
      <button type="button" class="pr-back" :disabled="saving" @click="navigate('list', null)"><UiIcon name="arrow-left" />返回合并请求</button>
      <p v-if="loading" class="muted" role="status">正在加载…</p>
      <button v-if="!loading && !current && selectedId != null" type="button" class="btn btn-sm" @click="openAnalysis(selectedId)"><UiIcon name="refresh" />重新加载</button>
      <template v-if="current">
        <header class="pr-heading pr-detail-heading">
          <div class="row-between">
            <h2>{{ current.title }} <span class="muted">#{{ current.id }}</span></h2>
            <span class="muted">{{ dateLabel(current.created_at) }}</span>
          </div>
          <div class="pr-meta">
            <span v-for="badge in badges(current)" :key="badge.text" class="badge" :class="'badge-' + badge.color">{{ badge.text }}</span>
            <button v-if="current.parent_task_id" type="button" class="btn btn-sm" @click="openAnalysis(current.parent_task_id)">重试自 #{{ current.parent_task_id }}</button>
          </div>
          <div class="pr-versions">
            <div v-for="point in fixedRefs(current)" :key="point.label">
              <span>{{ point.label }}</span>
              <code :title="point.sha">{{ point.sha || '未记录' }}</code>
            </div>
          </div>
          <div class="pr-meta">
            <code>{{ refLabel(isPr ? current.head_ref : current.base_ref) }}</code>
            <UiIcon name="arrow-right" />
            <code>{{ refLabel(isPr ? current.base_ref : current.head_ref) }}</code>
          </div>
          <p v-if="current.task_type !== 'ai_change' && current.user_prompt" class="pr-description">{{ current.user_prompt }}</p>
          <div class="row-gap">
            <button v-for="(label, format) in formats" :key="format" type="button" class="btn btn-sm"
              :disabled="!!exporting" @click="download(format)"><UiIcon name="download" />{{ exporting === format ? '正在导出…' : '导出 ' + label }}</button>
            <button v-if="mayAnalyze" type="button" class="btn btn-sm" :disabled="retrying || saving || explaining"
              @click="retryAnalysis"><UiIcon name="refresh" />{{ retrying ? '正在重新分析…' : '基于此任务重新分析（重试）' }}</button>
            <button v-if="mayAnalyze && current.status !== 'failed'" type="button" class="btn btn-sm"
              :disabled="!llmConfigured || explaining || frozen || saving || retrying" @click="explainWithAi"><UiIcon name="sparkles" />{{ explaining ? '正在生成解读…' : 'AI 解读' }}</button>
            <button type="button" class="btn btn-sm" @click="inspectTask"><UiIcon name="message" />任务批注</button>
            <button v-if="mayReview" type="button" class="btn btn-primary btn-sm pr-review-action" @click="tab = 'reviews'; reviewing = true"><UiIcon name="shield-check" />审阅签署</button>
          </div>
          <p v-if="frozen && mayAnalyze" class="muted">报告已审核冻结，请点击重新分析生成新任务</p>
          <p v-else-if="mayAnalyze && !llmConfigured && current.status !== 'failed'" class="muted">请联系系统管理员配置 AI</p>
          <p v-if="requiresPeer" class="alert-bar">多人协作仓库需由其他协作者审阅签署</p>
        </header>

        <section v-if="current.task_type === 'ai_change'" class="card pad-md stack-sm pr-log" aria-label="AI 修改原始记录">
          <h3>AI 修改记录</h3>
          <p class="muted">以下为任务创建时提供的原始材料。模型事后解读单独展示在「影响与总览」。</p>
          <div class="pr-form-refs">
            <div><strong>用户原始修改要求</strong><p class="pr-description">{{ current.user_prompt || '未提供' }}</p></div>
            <div><strong>原始操作记录</strong><p class="pr-description">{{ current.raw_log?.trim() ? current.raw_log : '未提供' }}</p></div>
            <div><strong>记录来源</strong><p>{{ current.raw_log_source || current.result?.rawLogMeta?.source || '未提供' }}</p></div>
            <div><strong>缺失阶段</strong><p>{{ missingStages || '未提供' }}</p></div>
          </div>
        </section>
        <section v-if="current.status === 'failed'" role="alert" class="alert-bar pr-failure">
          <strong>分析失败</strong><span>{{ current.error_message || '未返回失败原因，请核对版本及仓库状态。' }}</span>
        </section>
        <section v-if="current.llm_status === 'failed' || llmError" role="alert" class="alert-bar pr-failure">
          <strong v-if="current.status === 'partial' && current.llm_status === 'failed' && !staticGaps">AI 解读失败，已完整保留静态分析结果</strong>
          <strong v-else>模型解读失败</strong>
          <span>{{ llmError || '模型未返回有效结果' }}</span>
          <span v-if="current.status === 'completed' && !staticGaps">基础静态结果已完整保留</span>
        </section>
        <div v-if="current.llm_meta" class="pr-meta">
          <span v-if="current.llm_meta.model">模型 {{ current.llm_meta.model }}</span>
          <span v-if="current.llm_meta.promptVersion">提示词版本 {{ current.llm_meta.promptVersion }}</span>
          <span v-if="current.llm_meta.latencyMs != null">耗时 {{ current.llm_meta.latencyMs }} ms</span>
          <span v-if="current.llm_meta.droppedAnchorsCount != null">已过滤 {{ current.llm_meta.droppedAnchorsCount }} 个锚点</span>
        </div>
        <nav class="pr-tabs" aria-label="变更详情">
          <button type="button" :aria-pressed="tab === 'impact'" @click="tab = 'impact'"><UiIcon name="layers" />影响与总览</button>
          <button type="button" :aria-pressed="tab === 'flows'" @click="tab = 'flows'"><UiIcon name="workflow" />前后流程图 Diff</button>
          <button type="button" :aria-pressed="tab === 'checks'" @click="tab = 'checks'"><UiIcon name="shield-check" />检查与覆盖率</button>
          <button type="button" :aria-pressed="tab === 'files'" @click="tab = 'files'"><UiIcon name="diff" />文件差异 <span>{{ files.length }}</span></button>
          <button type="button" :aria-pressed="tab === 'reviews'" @click="tab = 'reviews'; reviewing = mayReview"><UiIcon name="users" />审核与测试 <span>{{ current.reviews?.length || 0 }}</span></button>
        </nav>

        <section v-if="tab === 'impact'" class="pr-section stack-md">
          <div class="row-between">
            <h3>{{ summary?.headline || current.headline || '暂无摘要' }}</h3>
            <button v-if="isPr && current.status !== 'failed'" type="button" class="btn btn-sm" @click="emit('openArchitecture', current)"><UiIcon name="layers" />在整体架构中查看</button>
          </div>
          <p v-if="summary" class="muted">{{ summary.mode === 'llm' ? 'AI 解读' : '启发式摘要' }}</p>
          <p class="pr-description">{{ summary?.beforeVsAfter }}</p>
          <p v-if="staticGaps" class="muted">
            部分文件无法纳入静态分析，请结合文件差异核对影响。
          </p>
          <section v-if="hasImpact" class="stack-sm" aria-label="变更影响拓扑">
            <div class="row-between">
              <h4>变更影响拓扑</h4>
              <div class="row-gap">
                <button type="button" class="btn btn-sm" :aria-pressed="impactLevel === 'L1'" @click="impactLevel = 'L1'; impactSelection = ''">模块层级 L1</button>
                <button type="button" class="btn btn-sm" :aria-pressed="impactLevel === 'L2'" @click="impactLevel = 'L2'; impactSelection = ''">子域层级 L2</button>
              </div>
            </div>
            <TopologyCanvas :nodes="impactGraph.nodes" :edges="impactGraph.edges" :selected-id="impactSelection" @select="impactSelection = $event" @open-source="openSource" />
            <div v-if="impactSelection" class="row-gap">
              <strong>关联改动文件</strong>
              <button v-for="file in relatedFiles" :key="file.path" type="button" class="code-chip"
                @click="tab = 'files'; expandedFile = file.path">{{ file.path }}</button>
              <span v-if="!relatedFiles.length" class="muted">当前节点无对应的文件差异。</span>
            </div>
          </section>
          <div v-if="architecture.length" class="pr-module-list">
            <article v-for="module in architecture" :key="module.moduleId" class="pr-module">
              <h4>{{ module.title }}</h4>
              <div v-if="module.files.length" class="row-gap">
                <template v-for="path in module.files" :key="path">
                  <button v-if="filesByPath.has(path) && !filesByPath.get(path)?.binary" type="button" class="code-chip" @click="openFile(filesByPath.get(path)!)">
                    {{ path }}<span v-if="filesByPath.get(path)?.status === 'deleted'"> · 旧版</span>
                  </button>
                  <code v-else>{{ path }}</code>
                </template>
              </div>
            </article>
          </div>
          <p v-else-if="isPr && current.status !== 'failed' && !hasImpact" class="muted">静态分析未识别到可归入架构的模块变更，可在「文件差异」中查看改动。</p>
          <div v-if="callers.length" class="pr-callers">
            <h4>静态分析找到的调用候选</h4>
            <div v-for="caller in callers" :key="caller.id" class="pr-caller">
              <strong>{{ caller.plainName }}</strong> <span v-if="caller.alsoChanged" class="badge badge-amber">自身也有改动</span>
              <span class="muted">{{ caller.chain }}</span>
              <button type="button" class="code-chip" @click="openSource(caller.anchor)">
                {{ caller.anchor.path }}:{{ caller.anchor.line }} · {{ caller.anchor.revision === 'base' ? '旧版' : '新版' }}
              </button>
            </div>
          </div>
          <div v-if="summary?.riskPoints?.length" class="stack-sm">
            <h4>预审核对清单</h4>
            <ul class="pr-risks">
              <li v-for="(point, index) in summary.riskPoints" :key="index">
                <strong>{{ point.title }}</strong>
                <p>{{ point.detail }}</p>
                <div class="row-gap">
                  <button
                    v-for="anchor in point.anchors" :key="anchor.path + ':' + anchor.line" type="button" class="code-chip"
                    @click="openSource(anchor, anchor.revision ?? (filesByPath.get(anchor.path)?.status === 'deleted' ? 'base' : 'head'))"
                  >{{ anchor.path }}:{{ anchor.line }}</button>
                  <button v-if="mayManageNotes" type="button" class="btn btn-sm" :disabled="saving || riskAlreadyNoted(point, index)"
                    @click="noteRisk(point, index)">{{ riskAlreadyNoted(point, index) ? '已转为问题批注' : '转为问题批注' }}</button>
                </div>
              </li>
            </ul>
          </div>
        </section>

        <section v-else-if="tab === 'flows'" class="pr-section stack-md">
          <p v-if="!flows.length" class="empty-box">此任务没有可展示的流程变化。</p>
          <template v-for="flow in flows" :key="flow.id">
            <FlowDiffCanvas v-if="flow.flowGraph?.base?.nodes && flow.flowGraph?.head?.nodes"
              :title="flow.plainTitle" :symbol-name="flow.symbolName" :path="flow.path"
              :base-sha="current.base_sha" :head-sha="current.head_sha" :flow-graph="flow.flowGraph" @open-source="openSource" />
            <article v-else class="pr-module">
              <h4>{{ flow.plainTitle }}</h4>
              <div class="pr-form-refs">
                <div>
                  <strong>旧版</strong>
                  <button v-for="step in flow.beforeSteps" :key="step.stepNo" type="button" class="pr-step" @click="inspectFlowStep(flow, step, 'base')">
                    <span v-if="step.changeTag === 'deleted' || step.changeTag === 'modified'" class="badge badge-red">{{ step.changeTag === 'deleted' ? '移除' : '修改前' }}</span>
                    {{ step.what }}
                  </button>
                </div>
                <div>
                  <strong>新版</strong>
                  <button v-for="step in flow.afterSteps" :key="step.stepNo" type="button" class="pr-step" @click="inspectFlowStep(flow, step, 'head')">
                    <span v-if="step.changeTag === 'added' || step.changeTag === 'modified'" class="badge" :class="step.changeTag === 'added' ? 'badge-green' : 'badge-amber'">{{ step.changeTag === 'added' ? '新增' : '修改后' }}</span>
                    {{ step.what }}
                  </button>
                </div>
              </div>
            </article>
          </template>
        </section>

        <section v-else-if="tab === 'checks'" class="pr-section stack-sm">
          <div class="row-between">
            <span class="muted">检查结果与当前报告的固定版本对应。</span>
            <button class="btn btn-sm" type="button" :disabled="checksLoading || importing" @click="loadChecks"><UiIcon name="refresh" />{{ checksLoading ? '刷新中…' : '刷新检查' }}</button>
          </div>
          <p v-if="checksError" role="alert" class="alert-bar err">{{ checksError }}</p>
          <ChecksView v-if="checks || !checksError" :key="current.id" :checks="checks" :loading="checksLoading" :task-status="current.status"
            :default-revision="coverageRevision" :can-import-coverage="mayImportCoverage" :importing="importing" :import-error="importError"
            @import-coverage="importCoverage" @open-source="openSource" />
        </section>

        <section v-else-if="tab === 'files'" class="pr-section stack-md">
          <p class="pr-meta">
            <span>{{ isPr ? '共同祖先' : '基准' }} <code :title="current.base_sha">{{ current.base_sha?.slice(0, 7) || '未记录' }}</code></span>
            <UiIcon name="arrow-right" />
            <span>待审版本 <code :title="current.head_sha">{{ current.head_sha === 'WORKTREE' ? 'WORKTREE' : current.head_sha?.slice(0, 7) || '未记录' }}</code></span>
          </p>
          <p v-if="!files.length" class="muted">此版本没有可显示的文件差异。</p>
          <details v-for="file in files" :key="file.path" class="pr-diff" :open="expandedFile === file.path">
            <summary>
              <UiIcon name="chevron-right" class="file-chevron" />
              <span class="pr-file-path"><span v-if="file.oldPath && file.oldPath !== file.path">{{ file.oldPath }} <UiIcon name="arrow-right" :size="13" /> </span>{{ file.path }}</span>
              <span class="badge">{{ fileLabel[file.status] }}</span>
              <span class="pr-additions">+{{ file.additions }}</span>
              <span class="pr-deletions">−{{ file.deletions }}</span>
            </summary>
            <div class="pr-diff-tools">
              <button v-if="!file.binary && file.status !== 'added' && file.status !== 'untracked'" type="button" class="btn btn-sm" @click="openFile(file, 'base')"><UiIcon name="file-code" />查看旧版源码</button>
              <button v-if="!file.binary && file.status !== 'deleted'" type="button" class="btn btn-sm" @click="openFile(file, 'head')"><UiIcon name="file-code" />查看新版源码</button>
              <button type="button" class="btn btn-sm" @click="inspectDiff(file)"><UiIcon name="message" />{{ mayManageNotes ? '批注此文件' : '查看文件批注' }}</button>
              <span v-if="file.binary" class="muted">二进制文件</span>
              <span v-else-if="file.diffTruncated" class="muted">差异过长，仅显示部分内容。</span>
              <span v-else-if="!file.diff" class="muted">没有可显示的文本差异。</span>
            </div>
            <div v-if="file.diff" class="pr-diff-scroll">
              <div v-for="(row, index) in diffRows(file.diff)" :key="index" class="diff-line" :class="row.kind">
                <button v-if="mayManageNotes && row.line" type="button" class="line-add" :aria-label="`标注${row.side === 'base' ? '旧版' : '新版'}第 ${row.line} 行`"
                  @click="inspectDiff(file, row.side, row.line)"><UiIcon name="plus" :size="12" /></button>{{ row.text }}
              </div>
            </div>
          </details>
        </section>

        <section v-else class="pr-section stack-md">
          <p v-if="currentUser?.role === 'developer'" class="alert-bar">开发者不可提交审核结论，请由审核者完成审阅签署</p>
          <form v-if="mayReview && reviewing" class="pr-form stack-md" @submit.prevent="submitReview">
            <strong class="badge badge-amber">手动记录，平台未执行</strong>
            <div class="pr-form-refs">
              <label>
                审阅结论
                <select v-model="reviewForm.verdict" name="reviewVerdict" :disabled="saving">
                  <option v-for="(label, verdict) in verdictLabel" :key="verdict" :value="verdict">{{ label }}</option>
                </select>
              </label>
              <label>
                测试结果
                <select v-model="reviewForm.test_status" name="testStatus" :disabled="saving">
                  <option v-for="(label, status) in testLabel" :key="status" :value="status">{{ label }}</option>
                </select>
              </label>
            </div>
            <label>
              审阅意见
              <textarea v-model="reviewForm.comment" name="reviewComment" rows="3" maxlength="4000" required :disabled="saving"></textarea>
            </label>
            <label>{{ testNotes[reviewForm.test_status][0] }}（必填）
              <textarea v-model="reviewForm.test_notes" name="testNotes" rows="3" maxlength="4000" required :disabled="saving" :placeholder="testNotes[reviewForm.test_status][1]"></textarea>
            </label>
            <div class="pr-form-actions row-gap">
              <button type="button" class="btn" :disabled="saving" @click="resetReview"><UiIcon name="close" />取消</button>
              <button type="submit" class="btn btn-primary" :disabled="saving || explaining || !reviewFormValid"><UiIcon name="shield-check" />{{ saving ? '正在提交…' : '提交审阅' }}</button>
            </div>
          </form>
          <p v-if="!current.reviews?.length" class="muted">暂无审阅记录</p>
          <article v-for="review in current.reviews" :key="review.id" class="pr-review">
            <div class="row-gap">
              <strong>{{ review.author_username }}</strong>
              <span class="badge badge-amber">手动记录，平台未执行</span>
              <span class="badge">{{ verdictLabel[review.verdict] }}</span>
              <span class="badge">{{ testLabel[review.test_status] }}</span>
              <small class="muted">{{ dateLabel(review.created_at) }}</small>
            </div>
            <p class="pr-description">{{ review.comment }}</p>
            <p v-if="review.test_notes" class="pr-description muted">{{ review.test_notes }}</p>
          </article>
        </section>
      </template>
    </template>
  </div>
</template>

<style scoped>
.pr-view { display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; align-content: start; min-width: 0; overflow-wrap: anywhere; }
.pr-view h2, .pr-view h3, .pr-view h4, .pr-view p { margin: 0; }
.pr-heading h2 { font-size: 1.6rem; overflow-wrap: anywhere; }
.pr-heading p { margin-top: 8px; }
.pr-detail-heading { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; }
.pr-heading h2 .muted { font-weight: 400; }
.pr-inbox { border: 1px solid var(--border); border-radius: 7px; overflow: hidden; }
.pr-inbox-heading { padding: 12px 16px; background: var(--subtle); border-bottom: 1px solid var(--border); }
.pr-list { padding: 0; margin: 0; list-style: none; }
.pr-list li + li { border-top: 1px solid var(--border-soft); }
.pr-list-item { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 6px 12px; width: 100%; padding: 11px 16px; border: 0; background: var(--surface); font: inherit; text-align: left; cursor: pointer; overflow-wrap: anywhere; }
.pr-list-item:hover { background: var(--subtle); }
.pr-list-item:hover strong { color: var(--accent); }
.pr-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 9px; color: var(--muted); font-size: .85rem; }
.pr-meta code { background: var(--blue-bg); color: var(--blue-fg); border-radius: 4px; padding: 1px 6px; overflow-wrap: anywhere; }
.pr-list-item > :last-child { grid-column: 1 / -1; }
.pr-versions { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 235px), 1fr)); gap: 8px; }
.pr-versions > div { display: grid; gap: 4px; padding: 8px 10px; background: var(--subtle); border-radius: 6px; color: var(--secondary); font-size: 12px; }
.pr-versions code { color: var(--primary); }
.pr-log .pr-description { max-height: 15rem; overflow: auto; }
.pr-failure { justify-content: start; flex-wrap: wrap; background: var(--red-soft); border-color: var(--red-border); color: var(--red-fg); }
.pr-form label.check-inline { display: flex; flex-direction: row; align-items: center; }
.pr-form .check-inline input { width: auto; }
.pr-form-refs > *, .pr-form :is(input, textarea, select) { min-width: 0; }
.pr-tabs > button, .pr-back { display: inline-flex; align-items: center; gap: 5px; }
.pr-back { width: fit-content; padding: 0; border: 0; background: none; color: var(--accent); font: inherit; cursor: pointer; }
.pr-back:disabled { color: var(--muted); cursor: wait; }
.pr-form { width: min(100%, 760px); }
.pr-form-refs { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.pr-form label { display: grid; gap: 5px; }
.pr-form :is(input, textarea, select) { width: 100%; }
.pr-form textarea { resize: vertical; }
.pr-form-actions { display: flex; justify-content: end; }
.pr-tabs { display: flex; flex-wrap: wrap; align-items: center; column-gap: 12px; border-bottom: 1px solid var(--border); }
.pr-tabs > button:not(.btn) { padding: 9px 8px; border: 0; border-bottom: 2px solid transparent; background: none; color: var(--muted); font: inherit; cursor: pointer; }
.pr-tabs > button[aria-pressed="true"] { border-bottom-color: var(--accent); color: var(--primary); font-weight: 600; }
.pr-tabs > button > span { font-size: .85em; margin-inline-start: 3px; }
.pr-review-action { margin-inline-start: auto; }
.pr-section { min-width: 0; }
.pr-description { white-space: pre-wrap; overflow-wrap: anywhere; }
.pr-module-list, .pr-review { border-top: 1px solid var(--border-soft); }
.pr-module, .pr-review { display: grid; gap: 8px; padding: 12px 0; }
.pr-module + .pr-module { border-top: 1px solid var(--border-soft); }
.pr-step { display: block; border: 0; background: none; color: var(--accent); font: inherit; padding: 5px 0; text-align: left; cursor: pointer; }
.pr-callers { padding-left: 12px; border-left: 2px solid var(--border); }
.pr-caller { display: flex; flex-wrap: wrap; gap: 4px 9px; align-items: baseline; padding: 6px 0; overflow-wrap: anywhere; }
.pr-risks { display: grid; gap: 8px; list-style: none; padding: 0; margin: 0; }
.pr-risks li { display: grid; gap: 5px; padding: 10px 12px; background: var(--surface); border: 1px solid var(--border); border-radius: 8px; }
.pr-view .code-chip { max-width: 100%; overflow-wrap: anywhere; text-align: left; }
.pr-diff { border: 1px solid var(--border); border-radius: 6px; overflow: hidden; }
.pr-diff > summary { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; padding: 8px 12px; background: var(--subtle); cursor: pointer; }
.pr-diff[open] > summary .file-chevron { transform: rotate(90deg); }
.pr-file-path { flex: 1 1 60%; overflow-wrap: anywhere; font: .88rem var(--mono); }
.pr-additions { color: var(--green-fg); }
.pr-deletions { color: var(--red-fg); }
.pr-diff-tools { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 12px; border-top: 1px solid var(--border); }
.pr-diff-tools:empty { display: none; }
.pr-diff-scroll { max-height: 480px; overflow: auto; border-top: 1px solid var(--border); font: 12px/1.55 var(--mono); }
.pr-diff-scroll .diff-line { min-width: max-content; }
@media (max-width: 820px) {
  .pr-list-item { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 600px) {
  .pr-form-refs { grid-template-columns: minmax(0, 1fr); }
  .pr-review-action { margin-inline-start: 0; }
}
</style>
