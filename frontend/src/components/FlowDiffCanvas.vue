<script lang="ts">
export interface FlowGraphNode {
  id: string
  label: string
  kind: 'entry' | 'branch' | 'loop' | 'try' | 'call' | 'action' | 'return' | 'exit'
  line: number
  endLine: number
  status: 'unchanged' | 'modified' | 'added' | 'deleted'
  matchedId?: string | null
  matchStatus: 'exact' | 'ambiguous' | 'unmatched'
  addedAfterNotes?: string[]
}

export interface FlowGraphEdge {
  id: string
  from: string
  to: string
  label: string
  condition?: string
  status: 'unchanged' | 'modified' | 'added' | 'deleted'
}

export interface FlowGraphSide {
  revision: 'base' | 'head'
  sha: string
  nodes: FlowGraphNode[]
  edges: FlowGraphEdge[]
  collapsedComplexSyntax?: string[]
}

export interface FlowGraphDiff {
  base: FlowGraphSide
  head: FlowGraphSide
  ambiguousCount: number
  hasEdgeChanges: boolean
}
</script>

<script setup lang="ts">
import { Graph, layout, type Point } from '@dagrejs/dagre'
import { computed, ref, useId, watch } from 'vue'
import UiIcon, { type IconName } from './UiIcon.vue'

const props = defineProps<{
  title: string
  symbolName: string
  path: string
  baseSha: string
  headSha: string
  flowGraph: FlowGraphDiff
}>()
const emit = defineEmits<{
  openSource: [payload: { path: string; line: number; end?: number; revision: 'base' | 'head'; label: string }]
}>()

type Revision = FlowGraphSide['revision']
type Focus = { revision: Revision; node: FlowGraphNode }
const modes = { compare: '前后对照', old_marked: '旧图标红', base_raw: '原始旧图' }
const revisions = { base: '旧版', head: '新版' }
const kinds: Record<FlowGraphNode['kind'], [IconName, string]> = {
  entry: ['play', '入口'], branch: ['git-branch', '分支'], loop: ['refresh', '循环'], try: ['alert', '异常'],
  call: ['arrow-right', '调用'], action: ['workflow', '步骤'], return: ['arrow-left', '返回'], exit: ['square', '出口'],
}
const changes = { modified: '修改', deleted: '删除', added: '新增' }
const mode = ref<keyof typeof modes>('compare')
const direction = ref<'TB' | 'LR'>('TB')
const diff = computed(() => mode.value !== 'base_raw')
const sides = computed(() => mode.value === 'compare' ? [props.flowGraph.base, props.flowGraph.head] : [props.flowGraph.base])
const empty = computed(() => sides.value.every(side => !side.nodes.length))
const ambiguousCount = computed(() => props.flowGraph.ambiguousCount ||
  sides.value.reduce((sum, side) => sum + side.nodes.filter(node => node.matchStatus === 'ambiguous').length, 0))
const collapsed = computed(() => sides.value.filter(side => side.collapsedComplexSyntax?.length))
const shortSha = (sha: string) => sha === 'WORKTREE' ? sha : sha.slice(0, 7)

const hovered = ref<Focus | null>(null)
const selected = ref<Focus | null>(null)
const highlighted = computed(() => {
  const ids: Partial<Record<Revision, string>> = {}
  const focus = hovered.value ?? selected.value
  if (!focus) return ids
  const { revision, node } = focus
  ids[revision] = node.id
  if (mode.value === 'compare') {
    const other = revision === 'base' ? 'head' : 'base'
    ids[other] = node.matchedId ?? props.flowGraph[other].nodes.find(peer => peer.matchedId === node.id)?.id
  }
  return ids
})
watch(() => props.flowGraph, () => { selected.value = null })

function openSource(revision: Revision, node: FlowGraphNode) {
  hovered.value = null
  selected.value = { revision, node }
  emit('openSource', { path: props.path, line: node.line, end: node.endLine, revision, label: node.label })
}

const markerId = useId()
const cardWidth = 284
const markers = computed(() => diff.value ? ['unchanged', 'modified', 'added', 'deleted', 'active'] : ['unchanged'])
function changeFor(status: FlowGraphNode['status']) {
  return diff.value && status !== 'unchanged' ? status : undefined
}

function curve(points: Point[]) {
  let path = `M ${points[0].x},${points[0].y}`
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1], b = points[i]
    const before = points[i - 2] ?? a, after = points[i + 1] ?? b
    path += ` C ${a.x + (b.x - before.x) / 6},${a.y + (b.y - before.y) / 6}`
    path += ` ${b.x - (after.x - a.x) / 6},${b.y - (after.y - a.y) / 6} ${b.x},${b.y}`
  }
  return path
}

// Reserve space for wrapped Chinese text and code before Dagre routes the edges.
function textRows(text: string, width: number) {
  const rows: string[] = []
  let row = '', size = 0
  for (const char of text) {
    const units = /[ -~]/.test(char) ? 1 : 2
    if (size + units > width || char === '\n') {
      rows.push(row)
      row = ''
      size = 0
    }
    if (char !== '\n') {
      row += char
      size += units
    }
  }
  rows.push(row)
  return rows
}

function layoutSide(side: FlowGraphSide) {
  const g = new Graph({ multigraph: true }).setGraph({
    rankdir: direction.value, ranksep: 42, nodesep: 28, edgesep: 22, marginx: 20, marginy: 20,
  })
  const nodes = side.nodes.map(node => {
    const notes = mode.value === 'old_marked' ? node.addedAfterNotes ?? [] : []
    const cardHeight = 46 + textRows(node.label, 30).length * 20
    const noteHeight = notes.length ? 38 + notes.reduce((h, note) => h + textRows(note, 32).length * 18, 0) : 0
    g.setNode(node.id, { width: cardWidth, height: cardHeight + noteHeight })
    return { node, cardHeight, notes, change: changeFor(node.status) }
  })
  const edges = side.edges.filter(edge => g.hasNode(edge.from) && g.hasNode(edge.to)).map(edge => {
    const change = changeFor(edge.status)
    const label = [...new Set([edge.label.trim(), edge.condition?.trim()].filter(Boolean))].join(' · ')
    const lines = label ? textRows(label, 32) : []
    const labelWidth = Math.max(0, ...lines.map(line => line.replace(/[^ -~]/gu, '00').length * 7.5))
    const width = (change ? 38 : 0) + (label ? labelWidth + 12 : 0)
    const height = width ? Math.max(22, lines.length * 16 + 6) : 0
    g.setEdge(edge.from, edge.to, { width, height, labelpos: 'c' }, edge.id)
    return { ...edge, change, lines, width, height }
  })
  if (nodes.length) layout(g)
  return {
    revision: side.revision, sha: side.sha, width: g.graph().width || 1, height: g.graph().height || 1,
    nodes: nodes.map(item => {
      const { x, y, height } = g.node(item.node.id)
      return { ...item, x: x - cardWidth / 2, y: y - height / 2, height }
    }),
    edges: edges.map(edge => {
      const route = g.edge(edge.from, edge.to, edge.id)
      return { ...edge, path: curve(route.points), x: route.x, y: route.y }
    }),
  }
}

const graphs = computed(() => sides.value.map(layoutSide))
const panes = computed(() => graphs.value.map(graph => {
  const focus = diff.value ? highlighted.value[graph.revision] : undefined
  return {
    ...graph,
    edges: graph.edges.map(edge => {
      const active = edge.from === focus || edge.to === focus
      const marker = edge.change ?? (active ? 'active' : 'unchanged')
      return { ...edge, active, arrow: `url(#${markerId}-${graph.revision}-${marker})` }
    }),
  }
}))

// Both panes have equal viewports. Align their leading ranks and share one camera.
const canvases = ref<SVGSVGElement[]>([])
const viewport = ref({ width: 540, height: 600 })
watch(() => canvases.value[0], (svg, _, onCleanup) => {
  if (!svg || typeof ResizeObserver === 'undefined') return
  const observer = new ResizeObserver(([{ contentRect: { width, height } }]) => {
    if (width > 0 && height > 0) viewport.value = { width, height }
  })
  observer.observe(svg)
  onCleanup(() => observer.disconnect())
}, { flush: 'post' })

const extent = computed(() => ({
  width: Math.max(...graphs.value.map(graph => graph.width)),
  height: Math.max(...graphs.value.map(graph => graph.height)),
}))
const fitScale = computed(() => Math.min(1, viewport.value.width / extent.value.width, viewport.value.height / extent.value.height))
const camera = ref({ x: 0, y: 0, scale: 1 })
function center(scale: number) {
  const x = (viewport.value.width - extent.value.width * scale) / 2
  const y = (viewport.value.height - extent.value.height * scale) / 2
  camera.value = { x: direction.value === 'LR' ? Math.max(0, x) : x, y: direction.value === 'TB' ? Math.max(0, y) : y, scale }
}
function transform(graph: { width: number; height: number }) {
  const { x, y, scale } = camera.value
  const dx = direction.value === 'TB' ? (extent.value.width - graph.width) / 2 : 0
  const dy = direction.value === 'LR' ? (extent.value.height - graph.height) / 2 : 0
  return `translate(${x + dx * scale} ${y + dy * scale}) scale(${scale})`
}
watch([graphs, viewport], () => {
  hovered.value = null
  center(Math.max(.75, fitScale.value))
}, { immediate: true })

function zoom(factor: number, pivot = { x: viewport.value.width / 2, y: viewport.value.height / 2 }) {
  const { x, y, scale } = camera.value
  const next = Math.max(Math.min(.2, fitScale.value / 2), Math.min(3, scale * factor))
  camera.value = { x: pivot.x + (x - pivot.x) * next / scale, y: pivot.y + (y - pivot.y) * next / scale, scale: next }
}
function position(event: MouseEvent) {
  const box = (event.currentTarget as SVGSVGElement).getBoundingClientRect()
  return {
    x: (event.clientX - box.left) * viewport.value.width / (box.width || viewport.value.width),
    y: (event.clientY - box.top) * viewport.value.height / (box.height || viewport.value.height),
  }
}
function wheel(event: WheelEvent) {
  if (event.deltaY) zoom(event.deltaY < 0 ? 1.12 : 1 / 1.12, position(event))
}

const drag = ref<{ id: number; origin: Point; client: Point; camera: Point; moved: boolean } | null>(null)
let suppressClick = false
function startDrag(event: PointerEvent) {
  if (drag.value || event.button !== 0) return
  suppressClick = false
  drag.value = {
    id: event.pointerId, origin: position(event), client: { x: event.clientX, y: event.clientY }, camera: camera.value, moved: false,
  }
}
function moveDrag(event: PointerEvent) {
  const start = drag.value
  if (!start || start.id !== event.pointerId) return
  if (!start.moved) {
    if (Math.hypot(event.clientX - start.client.x, event.clientY - start.client.y) <= 5) return
    start.moved = true
    suppressClick = true
    hovered.value = null
    const svg = event.currentTarget as SVGSVGElement
    svg.setPointerCapture?.(event.pointerId)
  }
  const point = position(event)
  camera.value = { ...camera.value, x: start.camera.x + point.x - start.origin.x, y: start.camera.y + point.y - start.origin.y }
}
function endDrag(event: PointerEvent) {
  if (drag.value?.id === event.pointerId) drag.value = null
}
function preventDragClick(event: MouseEvent) {
  if (!suppressClick) return
  event.preventDefault()
  event.stopPropagation()
}
</script>

<template>
  <section class="flow-diff-canvas card" :data-mode="mode">
    <header class="card-head">
      <div class="flow-title">
        <h3 class="icon-label"><UiIcon name="workflow" :size="17" />{{ title }}</h3>
        <div class="row-gap muted"><code>{{ symbolName }}</code><code>{{ path }}</code></div>
      </div>
      <div class="row-gap flow-versions">
        <span class="sha-chip" :title="baseSha">基准 base <code>{{ shortSha(baseSha) }}</code></span>
        <UiIcon name="arrow-right" class="muted" />
        <span class="sha-chip" :title="headSha">目标 head <code>{{ shortSha(headSha) }}</code></span>
      </div>
    </header>
    <div class="flow-controls row-between">
      <div class="flow-tool-group" role="group" aria-label="流程图视图">
        <button v-for="(label, key) in modes" :key="key" type="button" class="btn btn-sm"
          :aria-pressed="mode === key" @click="mode = key">{{ label }}</button>
      </div>
      <div class="row-gap">
        <button v-if="selected" type="button" class="btn btn-sm" @click="selected = null"><UiIcon name="close" />取消选中</button>
        <div class="flow-tool-group" role="group" aria-label="布局方向">
          <button class="btn btn-sm" type="button" :aria-pressed="direction === 'TB'" @click="direction = 'TB'">纵向 TB</button>
          <button class="btn btn-sm" type="button" :aria-pressed="direction === 'LR'" @click="direction = 'LR'">横向 LR</button>
        </div>
        <div class="flow-tool-group" role="group" aria-label="画布缩放">
          <button class="btn btn-sm" type="button" :disabled="empty" @click="zoom(1 / 1.2)"><UiIcon name="minus" :size="14" />缩小</button>
          <button class="btn btn-sm flow-scale" type="button" title="重置为 100%" :disabled="empty" @click="center(1)">{{ Math.round(camera.scale * 100) }}%</button>
          <button class="btn btn-sm" type="button" :disabled="empty" @click="zoom(1.2)"><UiIcon name="plus" :size="14" />放大</button>
          <button class="btn btn-sm" type="button" :disabled="empty" @click="center(fitScale)"><UiIcon name="maximize" :size="14" />适应画布</button>
        </div>
      </div>
    </div>
    <div v-if="diff && !empty" class="flow-legend row-gap" aria-label="变更图例">
      <span class="badge">未变</span>
      <span class="badge badge-red">{{ mode === 'compare' ? '旧版修改' : '修改' }}</span>
      <span v-if="mode === 'compare'" class="badge badge-amber">新版修改</span>
      <span class="badge badge-red legend-deleted">删除</span>
      <span class="badge badge-green">新增</span>
      <span class="badge badge-amber">待确认</span>
      <span v-if="mode === 'old_marked'" class="badge badge-blue legend-notes">后续新增旁注</span>
      <span v-if="flowGraph.hasEdgeChanges" class="flow-edge-notice badge badge-blue">连线有变更</span>
    </div>
    <p v-if="diff && ambiguousCount" class="flow-warning" role="status">{{ ambiguousCount }} 处待确认对应，请核对两版源码。</p>
    <div v-if="collapsed.length" class="flow-info">
      <strong>已折叠复杂语法</strong>
      <span v-for="side in collapsed" :key="side.revision">{{ revisions[side.revision] }} · {{ side.collapsedComplexSyntax?.join('、') }}</span>
    </div>

    <p v-if="empty" class="empty-box large">当前没有可展示的流程节点。</p>
    <div v-else class="flow-panes">
      <section v-for="pane in panes" :key="pane.revision" class="flow-pane" :data-revision="pane.revision">
        <h4 class="row-gap">{{ revisions[pane.revision] }}流程 <code class="sha-chip" :title="pane.sha">{{ shortSha(pane.sha) }}</code></h4>
        <p v-if="!pane.nodes.length" class="empty-box">此版本没有可展示的流程节点。</p>
        <svg v-else ref="canvases" class="flow-svg" :class="{ dragging: drag?.moved }"
          :viewBox="`0 0 ${viewport.width} ${viewport.height}`" :aria-label="`${revisions[pane.revision]}流程图`" role="group"
          @wheel.prevent="wheel" @pointerdown="startDrag" @pointermove="moveDrag"
          @pointerup="endDrag" @pointercancel="endDrag" @pointerleave="endDrag" @lostpointercapture="endDrag"
          @click.capture="preventDragClick" @keydown.capture="suppressClick = false">
          <defs>
            <marker v-for="status in markers" :id="`${markerId}-${pane.revision}-${status}`" :key="status"
              :class="`status-${status}`" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">
              <path d="M 0 0 L 10 5 L 0 10 z" />
            </marker>
          </defs>
          <g class="flow-content" :transform="transform(pane)">
            <g v-for="edge in pane.edges" :key="edge.id" class="flow-edge" :data-edge-id="edge.id"
              :data-from="edge.from" :data-to="edge.to"
              :class="[edge.change && `status-${edge.change}`, { 'edge-active': edge.active }]">
              <path :d="edge.path" :marker-end="edge.arrow" />
              <g v-if="edge.width" :transform="`translate(${edge.x - edge.width / 2} ${edge.y - edge.height / 2})`">
                <rect :width="edge.width" :height="edge.height" rx="5" fill="var(--edge-label-bg)" />
                <text v-if="edge.lines.length" class="flow-edge-label" text-anchor="middle">
                  <tspan v-for="(line, i) in edge.lines" :key="i" :x="edge.width / 2 + (edge.change ? 19 : 0)" :y="15 + i * 16">{{ line }}</tspan>
                </text>
                <g v-if="edge.change" class="flow-edge-status" :transform="`translate(1 ${edge.height / 2 - 10})`">
                  <rect width="36" height="20" rx="4" />
                  <text x="18" y="14" text-anchor="middle">{{ changes[edge.change] }}</text>
                </g>
              </g>
            </g>
            <foreignObject v-for="{ node, x, y, height, cardHeight, notes, change } in pane.nodes" :key="node.id"
              class="flow-node" :data-id="node.id" :x="x" :y="y" :width="cardWidth" :height="height"
              :class="[`kind-${node.kind}`, change && `status-${change}`, { 'peer-highlight': mode === 'compare' && highlighted[pane.revision] === node.id }]"
              @pointerenter="hovered = drag?.moved ? null : { revision: pane.revision, node }" @pointerleave="hovered = null">
              <div xmlns="http://www.w3.org/1999/xhtml">
                <button class="flow-card" type="button" :style="{ height: `${cardHeight}px` }" :title="node.label"
                  :aria-pressed="selected?.revision === pane.revision && selected.node.id === node.id"
                  @click="openSource(pane.revision, node)"
                  @keydown.enter.space.prevent="!$event.repeat && openSource(pane.revision, node)">
                  <span class="flow-meta">
                    <span class="flow-kind"><UiIcon :name="kinds[node.kind][0]" />{{ kinds[node.kind][1] }}</span>
                    <span v-if="change" class="badge flow-status">{{ changes[change] }}</span>
                    <span v-if="diff && node.matchStatus === 'ambiguous'" class="badge badge-amber">待确认对应</span>
                    <code>L{{ node.line }}<template v-if="node.endLine !== node.line">-L{{ node.endLine }}</template></code>
                  </span>
                  <strong class="flow-label">{{ node.label }}</strong>
                </button>
                <aside v-if="notes.length" class="flow-notes">
                  <strong>此处后续新增：</strong>
                  <ul><li v-for="(note, i) in notes" :key="i">{{ note }}</li></ul>
                </aside>
              </div>
            </foreignObject>
          </g>
        </svg>
      </section>
    </div>
  </section>
</template>

<style scoped>
.flow-title { min-width: 0; overflow-wrap: anywhere; }
.flow-title h3 { font-size: 15px; margin-bottom: 2px; }
.flow-versions .sha-chip { background: var(--surface); border-color: var(--border); border-radius: 999px; padding: 2px 9px; }
.flow-versions code { font-weight: 650; }
.flow-controls, .flow-legend, .flow-pane h4 { padding: 7px 12px; border-bottom: 1px solid var(--border-soft); }
.flow-tool-group { display: flex; white-space: nowrap; max-width: 100%; overflow-x: auto; }
.flow-tool-group .btn { justify-content: center; padding-inline: 8px; }
.flow-tool-group .btn:not(:first-child) { margin-left: -1px; border-start-start-radius: 0; border-end-start-radius: 0; }
.flow-tool-group .btn:not(:last-child) { border-start-end-radius: 0; border-end-end-radius: 0; }
.flow-tool-group .btn[aria-pressed="true"] { z-index: 1; background: var(--accent-soft); border-color: var(--accent-border); color: var(--accent); font-weight: 650; }
.flow-tool-group .btn:focus-visible { z-index: 2; outline-offset: -2px; }
.flow-scale { min-width: 48px; font-variant-numeric: tabular-nums; }
.flow-legend { gap: 5px; }
.legend-deleted, .legend-notes { border: 1px dashed currentColor; }
.flow-edge-notice { margin-left: auto; }
.flow-warning, .flow-info { padding: 6px 12px; font-size: 12px; border-inline-start: 3px solid; overflow-wrap: anywhere; }
.flow-warning { background: var(--amber-bg); color: var(--amber-fg); border-color: var(--amber-border); }
.flow-info { display: flex; flex-wrap: wrap; gap: 4px 12px; background: var(--blue-bg); color: var(--blue-fg); }
.flow-panes { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 360px), 1fr)); gap: 1px; background: var(--border); }
.flow-pane { min-width: 0; background: var(--surface); }
.flow-pane h4 { background: var(--subbar-bg); border-color: var(--border); }
.flow-svg {
  display: block; width: 100%; height: clamp(420px, 62vh, 760px); cursor: grab; touch-action: none; user-select: none;
  background: radial-gradient(var(--canvas-dot) 1px, transparent 1px) 0 0 / 18px 18px var(--canvas-bg);
}
.flow-svg.dragging, .flow-svg.dragging .flow-card { cursor: grabbing; }
.status-deleted, [data-revision="base"] .status-modified {
  --stroke: var(--red-border); --tint: var(--red-bg); --ink: var(--red-fg);
}
[data-revision="head"] .status-modified { --stroke: var(--amber-border); --tint: var(--amber-bg); --ink: var(--amber-fg); }
.status-added { --stroke: var(--green-border); --tint: var(--green-bg); --ink: var(--green-fg); }
.status-active { --stroke: var(--edge-active); }
.flow-svg marker path { fill: var(--stroke, var(--edge-stroke)); }
.flow-edge path { fill: none; stroke: var(--stroke, var(--edge-stroke)); stroke-width: 1.6; }
.flow-edge.status-modified path { stroke-width: 2.3; stroke-dasharray: 10 3; }
.flow-edge.status-deleted path { stroke-width: 2.2; stroke-dasharray: 5 5; }
.flow-edge.status-added path { stroke-width: 2.3; }
.flow-edge.edge-active path { stroke: var(--stroke, var(--edge-active)); stroke-width: 2.8; }
.flow-edge text { fill: var(--ink, var(--secondary)); font-size: 12px; }
.flow-edge-status rect { fill: var(--tint); stroke: var(--stroke); }
.flow-edge-status text { font-weight: 650; font-size: 11px; }
.status-deleted .flow-edge-status rect { stroke-dasharray: 4 2; }
.flow-node { overflow: visible; }
.flow-card {
  display: flex; flex-direction: column; justify-content: center; width: 100%; gap: 5px; padding: 8px 11px;
  text-align: left; background: var(--tint, var(--surface)); border: 2px solid var(--stroke, var(--border-strong));
  border-radius: 9px; box-shadow: var(--card-shadow);
}
.status-deleted .flow-card { border-style: dashed; }
.flow-card:hover, .flow-card[aria-pressed="true"], .peer-highlight .flow-card {
  outline: 2px solid var(--accent); outline-offset: 3px; box-shadow: 0 0 0 7px var(--focus-ring), var(--card-shadow);
}
.flow-meta, .flow-kind { display: flex; align-items: center; gap: 5px; color: var(--secondary); white-space: nowrap; font-size: 12px; }
.flow-kind { display: inline-flex; font-weight: 650; }
.flow-meta code { margin-left: auto; color: var(--muted); font-size: 11px; }
.flow-meta .badge { padding: 1px 5px; }
.flow-status { background: var(--surface); color: var(--ink); box-shadow: inset 0 0 0 1px var(--stroke); }
.flow-label, .flow-notes li, .flow-edge-label { font-family: var(--mono); }
.flow-label, .flow-notes li { word-break: break-all; white-space: pre-line; }
.flow-label { font-size: 14px; line-height: 20px; }
.flow-notes {
  margin: 6px 4px 0; padding: 6px 10px; font-size: 12px; line-height: 18px; overflow-wrap: anywhere;
  border: 1px dashed var(--blue-fg); border-radius: 8px; background: var(--blue-bg); color: var(--blue-fg);
}
.flow-notes ul { padding-left: 16px; margin: 0; }
</style>
