<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api, type Anchor, type DataEntityNode, type DrawerFocus, type ImpactTopology, type MacroFlow, type MaintenanceNote, type RepoTopology } from '../api'
import TopologyCanvas, { type TopologyCrumb, type TopologyTone } from './TopologyCanvas.vue'
import UiIcon from './UiIcon.vue'

const props = withDefaults(defineProps<{
  projectId: number
  revision?: string
  notes?: MaintenanceNote[]
  impact?: ImpactTopology
}>(), { revision: 'HEAD' })
const emit = defineEmits<{
  inspect: [focus: DrawerFocus]
  openCode: [anchor: Anchor, revision: string]
  error: [cause: unknown]
}>()

const topology = ref<RepoTopology | null>(null)
const loading = ref(false)
const failed = ref(false)
const reload = ref(0)
const mode = ref<'architecture' | 'flows' | 'data'>('architecture')
const moduleId = ref('')
const submoduleId = ref('')
const selectedId = ref('')
const flowScope = ref('')
const flowSection = ref<HTMLElement | null>(null)

watch(() => [props.projectId, props.revision, reload.value] as const, async ([projectId, revision], _, onCleanup) => {
  let active = true
  onCleanup(() => { active = false })
  topology.value = null
  moduleId.value = ''; submoduleId.value = ''; selectedId.value = ''; flowScope.value = ''
  mode.value = 'architecture'
  loading.value = true
  failed.value = false
  try {
    const result = await api<RepoTopology>(`/projects/${projectId}/topology?revision=${encodeURIComponent(revision)}`)
    if (active) topology.value = result
  } catch (cause) {
    if (active) { failed.value = true; emit('error', cause) }
  } finally {
    if (active) loading.value = false
  }
}, { immediate: true })

const modules = computed(() => topology.value?.l1.nodes ?? [])
const subgraph = computed(() => topology.value?.l2[moduleId.value])
const components = computed(() => topology.value?.l3[submoduleId.value])
const version = computed(() => props.revision === 'WORKTREE' ? 'WORKTREE' : topology.value?.commit || props.revision)
const currentModule = computed(() => modules.value.find(node => node.id === moduleId.value))
const currentSubmodule = computed(() => subgraph.value?.nodes.find(node => node.id === submoduleId.value))
const breadcrumbs = computed<TopologyCrumb[]>(() => {
  if (mode.value !== 'architecture') return []
  const crumbs: TopologyCrumb[] = [{ id: 'root', label: '全仓全景', levelLabel: '全仓模块' }]
  if (currentModule.value) crumbs.push({
    id: `module:${moduleId.value}`, label: currentModule.value.title, levelLabel: '子域结构', moduleId: moduleId.value,
  })
  if (currentSubmodule.value) crumbs.push({
    id: `submodule:${submoduleId.value}`, label: currentSubmodule.value.title, levelLabel: '文件明细',
    moduleId: moduleId.value, submoduleId: submoduleId.value,
  })
  return crumbs
})
const flowOptions = computed(() => {
  const groups = modules.value.map(parent => ({ title: parent.title, nodes: topology.value?.l2[parent.id]?.nodes ?? [] }))
    .filter(group => group.nodes.length)
  return groups.flatMap(group => group.nodes.map(sub => ({
    id: sub.id, label: groups.length > 1 ? `${group.title} · ${sub.title}` : sub.title,
  })))
})

const toneRules: [TopologyTone, RegExp][] = [
  ['vision', /\b(vision|ocr|recognition|classifier|screen|detector)\b|视觉|画面识别|文字识别|图像识别|状态分类/i],
  ['io', /\b(device|adb|protocol|network|api|http|capture|session)\b|设备|触控|采集|抓屏|协议|通信|会话/i],
  ['data', /\b(data|gamedata|account|accounts|db|database|storages?|tables?|models?|entity|cache|queries|middlewares|operations|profile)\b|账本|账号|游戏数据|数据库|数据表|数据模型|缓存|存储/i],
  ['ui', /\b(app|ui|views?|overlay|frontend|dialog)\b|界面|前端|浮层|界面交互/i],
  ['infra', /\b(platform|desktop|infra|config|settings|utils?|runtime|other|helper|adapter)\b|底座|桌面适配|辅助|基础设施|运行配置|通用工具|保险箱/i],
  ['core', /\b(core|shared|labyrinth|guild|auto|strategy|processor|logic|rules|workflow|service|jobs)\b|核心业务|迷宫|公会|自动任务|决策策略|流程处理|控制调度|业务规则|业务流程/i],
]

function topologyTone(id: string, label: string, fallback: TopologyTone = 'core') {
  const name = (id.split(/[/:]/).at(-1) ?? id).replace(/([a-z0-9])([A-Z])/g, '$1 $2').replaceAll('_', ' ')
  return toneRules.find(([, pattern]) => pattern.test(name))?.[0]
    ?? toneRules.find(([, pattern]) => pattern.test(label))?.[0] ?? fallback
}

const moduleTone = computed(() => currentModule.value ? topologyTone(currentModule.value.id, currentModule.value.title) : 'core')
const submoduleTone = computed(() => currentSubmodule.value
  ? topologyTone(currentSubmodule.value.id, currentSubmodule.value.title, moduleTone.value) : moduleTone.value)

const noteGroups = computed(() => {
  const groups = new Map<string, MaintenanceNote[]>()
  if (!topology.value) return groups
  const moduleAliases = new Map(modules.value.map(node => [node.id, node.id]))
  const aliasOwners = new Map<string, Set<string>>()
  for (const node of modules.value) {
    for (const alias of node.sourceModules) {
      const owners = aliasOwners.get(alias) ?? new Set<string>()
      owners.add(node.id)
      aliasOwners.set(alias, owners)
    }
  }
  for (const [alias, owners] of aliasOwners) {
    if (owners.size === 1 && !moduleAliases.has(alias)) moduleAliases.set(alias, [...owners][0])
  }
  const parents = new Map<string, string>()
  const paths = new Map<string, string>()
  for (const [id, graph] of Object.entries(topology.value.l2)) {
    for (const sub of graph.nodes) {
      parents.set(sub.id, id)
      for (const path of sub.filePaths) paths.set(path, sub.id)
    }
  }
  const flowPaths = new Map(Object.values(topology.value.l3).flatMap(graph => graph.macroFlows.map(flow => [flow.id, flow.filePath] as const)))
  function add(id: string, note: MaintenanceNote) {
    const matching = groups.get(id) ?? []
    matching.push(note)
    groups.set(id, matching)
  }
  for (const note of props.notes ?? []) {
    const key = note.target_key
    const module = moduleAliases.get(key)
    if (note.target_type === 'module' && module) {
      add(module, note)
      continue
    }
    const path = (note.file_path || flowPaths.get(key) || key.split('::', 1)[0]).replaceAll('\\', '/')
    const directSubmodule = note.target_type === 'submodule' && parents.has(key)
    const sub = directSubmodule ? key : paths.get(path)
    if (sub) {
      add(parents.get(sub)!, note)
      add(sub, note)
      if (!directSubmodule) add(path, note)
    }
  }
  return groups
})

function issueCount(id: string, serverCount: number) {
  return props.notes === undefined ? serverCount : noteGroups.value.get(id)?.filter(note => !note.resolved).length ?? 0
}

const allFlows = computed(() => Object.values(topology.value?.l3 ?? {}).flatMap(graph => graph.macroFlows))
const flows = computed(() => mode.value === 'architecture' ? components.value?.macroFlows ?? []
  : flowScope.value ? topology.value?.l3[flowScope.value]?.macroFlows ?? [] : allFlows.value)

const nodes = computed(() => {
  if (mode.value === 'data') return (topology.value?.dataGraph.nodes ?? []).map(node => ({
    ...node, tone: 'data' as const, metricsText: `${node.fieldCount} 个字段`,
  }))
  if (components.value) return components.value.nodes.map(node => ({
    ...node, tone: topologyTone(node.id, node.title, submoduleTone.value),
    metricsText: `${node.lineCount} 行`, issueCount: issueCount(node.id, node.issueCount),
    status: props.impact?.changedFiles.includes(node.path) ? 'changed' as const : undefined,
  }))
  return (subgraph.value?.nodes ?? modules.value).map(node => {
    const changed = subgraph.value ? props.impact?.changedL2 : props.impact?.changedL1
    const affected = subgraph.value ? props.impact?.affectedL2 : props.impact?.affectedL1
    return {
      ...node, tone: topologyTone(node.id, node.title, moduleTone.value), subtitle: node.description, canDrillDown: true,
      drillLabel: subgraph.value
        ? node.fileCount ? `展开内部 · ${node.fileCount} 个文件` : '查看包含文件'
        : 'submoduleCount' in node && node.submoduleCount ? `进入内部 · ${node.submoduleCount} 个子域` : '查看内部结构',
      metricsText: subgraph.value ? `${node.lineCount} 行` : `${node.fileCount} 个文件 · ${node.lineCount} 行`,
      issueCount: issueCount(node.id, node.issueCount),
      status: changed?.includes(node.id) ? 'changed' as const : affected?.includes(node.id) ? 'affected' as const : undefined,
    }
  })
})

const edges = computed(() => {
  const graph = mode.value === 'data' ? topology.value?.dataGraph
    : components.value ?? subgraph.value ?? topology.value?.l1
  return graph?.semanticEdges?.length ? graph.semanticEdges : graph?.edges ?? []
})

function describeEntity(node: DataEntityNode) {
  const graph = topology.value!.dataGraph
  const table = (id: string) => graph.nodes.find(entity => entity.id === id)?.subtitle || id
  const fields = node.fields.map(field => [
    field.name, field.type, field.primary && '主键', field.line && `第 ${field.line} 行`,
  ].filter(Boolean).join(' · '))
  const constraints = graph.edges.filter(edge => edge.kind === 'foreignKey' && (edge.from === node.id || edge.to === node.id))
    .map(edge => [
      `${table(edge.from)}.${edge.childColumns?.join('、') || '?'} 引用 ${table(edge.to)}.${edge.parentColumns?.join('、') || '?'}`,
      edge.onDelete && 'onDelete ' + edge.onDelete, edge.onUpdate && 'onUpdate ' + edge.onUpdate,
    ].filter(Boolean).join(' · '))
  return [`字段（${fields.length}/${node.fieldCount}）`, ...fields, '', '外键约束', ...(constraints.length ? constraints : ['无'])].join('\n')
}

function setMode(next: typeof mode.value) {
  if (next === 'flows' && mode.value !== 'flows') flowScope.value = submoduleId.value
  mode.value = next
  selectedId.value = ''
}

function goTo(module = '', submodule = '') {
  moduleId.value = module; submoduleId.value = submodule; selectedId.value = ''
}

function goUp() { goTo(submoduleId.value ? moduleId.value : '') }

function navigateCrumb(crumb: TopologyCrumb) { goTo(crumb.moduleId, crumb.submoduleId) }

function jumpToFlows() { flowSection.value?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }

function drill(id: string) {
  if (subgraph.value?.nodes.some(node => node.id === id)) goTo(moduleId.value, id)
  else if (topology.value?.l2[id]) goTo(id)
}

function inspectNode(id: string) {
  selectedId.value = id
  const node = nodes.value.find(item => item.id === id)
  if (!node) return
  const targetType = mode.value === 'data' ? 'symbol' : components.value ? 'file' : subgraph.value ? 'submodule' : 'module'
  emit('inspect', {
    title: node.title, subtitle: node.subtitle, howPlain: 'fields' in node ? describeEntity(node) : node.subtitle,
    targetType, targetKey: id, revision: version.value, anchors: node.anchors,
    relatedNoteIds: noteGroups.value.get(id)?.map(note => note.id),
    ...('path' in node ? { filePath: node.path } : {}),
  })
}

function inspectStep(flow: MacroFlow, step: MacroFlow['steps'][number]) {
  emit('inspect', {
    title: `${flow.title} · 第 ${step.stepNo} 步`, subtitle: step.what,
    howPlain: [step.why, step.howPlain].filter(Boolean).join('\n\n'),
    targetType: 'flow', targetKey: flow.id, revision: version.value, anchors: step.anchors,
    filePath: step.anchors[0]?.path || flow.filePath, lineNumber: step.anchors[0]?.line,
  })
}
</script>

<template>
  <section class="stack-md architecture-view" aria-label="仓库架构">
    <p v-if="loading" class="empty-box" role="status">正在整理仓库拓扑…</p>
    <p v-else-if="failed" class="empty-box">
      暂时无法显示仓库拓扑。
      <button type="button" class="btn btn-sm" @click="reload++"><UiIcon name="refresh" />重试</button>
    </p>
    <template v-else-if="topology">
      <header class="architecture-toolbar">
        <nav class="pill-group" aria-label="拓扑模式">
          <button type="button" class="tab-pill" :class="{ active: mode === 'architecture' }" :aria-pressed="mode === 'architecture'" @click="setMode('architecture')"><UiIcon name="layers" />分层架构拓扑</button>
          <button type="button" class="tab-pill" :class="{ active: mode === 'flows' }" :aria-pressed="mode === 'flows'" @click="setMode('flows')"><UiIcon name="workflow" />宏观业务流程</button>
          <button type="button" class="tab-pill" :class="{ active: mode === 'data' }" :aria-pressed="mode === 'data'" @click="setMode('data')"><UiIcon name="database" />数据模型拓扑</button>
        </nav>
        <p class="muted">{{ topology.language }} · {{ topology.stats.files }} 个文件 · {{ topology.stats.lines }} 行 <code v-if="topology.commit" :title="topology.commit">· {{ topology.commit.slice(0, 8) }}</code></p>
        <button type="button" class="btn btn-sm" @click="reload++"><UiIcon name="refresh" />刷新拓扑</button>
        <button v-if="mode === 'architecture' && components" type="button" class="btn btn-sm flow-jump" @click="jumpToFlows"><UiIcon name="arrow-down" />跳转下方流程</button>
      </header>

      <TopologyCanvas v-if="mode !== 'flows'" :nodes="nodes" :edges="edges" :selected-id="selectedId"
        :breadcrumbs="breadcrumbs" :can-go-up="mode === 'architecture' && Boolean(moduleId)"
        @select="inspectNode" @open-source="emit('openCode', $event, version)"
        @drill-down="drill" @go-up="goUp" @navigate-crumb="navigateCrumb" />

      <section v-if="mode === 'flows' || components && mode === 'architecture'" ref="flowSection" class="stack-sm architecture-flows">
        <div class="row-between">
          <h3>{{ mode === 'flows' ? '业务流程' : '核心组件的执行流程' }}</h3>
          <label v-if="mode === 'flows'" class="flow-filter">按子域筛选
            <select v-model="flowScope" aria-label="按子域筛选">
              <option value="">全仓流程</option>
              <option v-for="sub in flowOptions" :key="sub.id" :value="sub.id">{{ sub.label }}</option>
            </select>
          </label>
        </div>
        <p v-if="!flows.length" class="card empty-box">当前范围没有可展示的流程。</p>
        <article v-for="flow in flows" :key="flow.id" class="card pad-md stack-sm flow-card">
          <h4>{{ flow.title }}</h4>
          <p><span class="badge">触发时机</span> {{ flow.when }}</p>
          <ol>
            <li v-for="step in flow.steps" :key="step.stepNo">
              <button class="btn" type="button" @click="inspectStep(flow, step)">{{ step.what }}</button>
              <button v-if="step.anchors[0]" class="code-chip icon-label" type="button" @click="emit('openCode', step.anchors[0], version)"><UiIcon name="file-code" :size="13" />源码 · L{{ step.anchors[0].line }}</button>
              <p v-if="step.why || step.howPlain" class="muted">{{ [step.why, step.howPlain].filter(Boolean).join(' · ') }}</p>
            </li>
          </ol>
          <p><span class="badge">预期结果</span> {{ flow.outcome }}</p>
        </article>
      </section>
    </template>
  </section>
</template>

<style scoped>
.architecture-view { gap: 8px; }
.architecture-toolbar { display: flex; align-items: center; gap: 12px; height: 36px; overflow-x: auto; white-space: nowrap; }
.architecture-toolbar nav { flex: none; flex-wrap: nowrap; }
.flow-jump { margin-inline-start: auto; }
.architecture-flows { scroll-margin-top: 70px; }
.flow-filter { flex-direction: row; align-items: center; }
.flow-card ol { margin: 0; padding-inline-start: 26px; }
.flow-card li { padding: 4px 0; }
.flow-card li p { margin-top: 4px; }
.flow-card .code-chip { margin-inline-start: 6px; }
</style>
