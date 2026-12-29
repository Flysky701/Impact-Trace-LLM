<script lang="ts">
export type TopologyTone = 'ui' | 'core' | 'data' | 'io' | 'vision' | 'infra'
export interface TopologyCrumb { id: string; label: string; levelLabel?: string; moduleId?: string; submoduleId?: string }
</script>

<script setup lang="ts">
import { Graph, layout } from '@dagrejs/dagre'
import { computed, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import type { Anchor, TopoEdge } from '../api'
import UiIcon from './UiIcon.vue'

type CanvasEdge = Omit<TopoEdge, 'weight'> & { weight?: number; label?: string }
const kinds: Record<string, string> = { import: '导入', call: '调用', build: '构建', foreignKey: '外键' }
function edgeLabel(edge: CanvasEdge) {
  if (edge.kind === 'foreignKey') {
    const columns = [edge.childColumns?.join('、'), edge.parentColumns?.join('、')].filter(Boolean).join(' 引用 ')
    return columns ? '外键 · ' + columns : '外键'
  }
  const kind = kinds[edge.kind ?? '']
  if (!kind && edge.label) return edge.label
  return (kind || '依赖') + (edge.weight == null ? '' : ` ${edge.weight} 次`)
}

const props = withDefaults(defineProps<{
  nodes: {
    id: string; title: string; subtitle: string; badgeText?: string; metricsText?: string;
    issueCount?: number; canDrillDown?: boolean; drillLabel?: string; status?: 'normal' | 'changed' | 'affected';
    tone?: TopologyTone;
    fields?: { name: string; type: string; primary?: boolean }[];
  }[]
  edges: CanvasEdge[]
  selectedId?: string
  initialDirection?: 'LR' | 'TB'
  emptyText?: string
  canGoUp?: boolean
  breadcrumbs?: TopologyCrumb[]
}>(), { initialDirection: 'LR', emptyText: '当前层级没有可展示的关系。' })
const emit = defineEmits<{
  select: [id: string]; drillDown: [id: string]; goUp: []; navigateCrumb: [crumb: TopologyCrumb]
  openSource: [anchor: Anchor]
}>()

type Point = { x: number; y: number }
const direction = ref(props.initialDirection)
const svg = ref<SVGSVGElement | null>(null)
const viewport = ref({ width: 1000, height: 600 })
const markerId = useId()
const camera = ref({ x: 0, y: 0, scale: 1 })
const drag = ref<{ id: number; origin: Point; client: Point; camera: Point; moved: boolean } | null>(null)
let suppressClick = false
const showAllEdges = ref(false)
const hoveredId = ref('')
const cardWidth = 284
const levelLabel = computed(() => props.breadcrumbs?.at(-1)?.levelLabel)
const hasDrill = computed(() => props.nodes.some(node => node.canDrillDown))
const stageKey = computed(() => JSON.stringify([direction.value, props.breadcrumbs?.map(crumb => crumb.id)]))
const stageTransition = ref('stage-in')
let selectTimer: number | undefined

watch([stageKey, () => props.breadcrumbs?.length ?? 0], ([, depth], [, previous]) => {
  window.clearTimeout(selectTimer)
  stageTransition.value = depth && depth < previous ? 'stage-back' : 'stage-in'
})

function selectNode(event: MouseEvent, node: typeof props.nodes[number]) {
  window.clearTimeout(selectTimer)
  // Only defer pointer clicks that could be the start of a double-click.
  if (!node.canDrillDown || !event.detail) emit('select', node.id)
  else if (event.detail === 1) selectTimer = window.setTimeout(() => emit('select', node.id), 240)
}

function drillDown(id: string) {
  window.clearTimeout(selectTimer)
  emit('drillDown', id)
}

function curve(points: Point[]) {
  const first = points[0]
  let path = `M ${first.x},${first.y}`
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1], b = points[i]
    const before = points[i - 2] ?? a, after = points[i + 1] ?? b
    path += ` C ${a.x + (b.x - before.x) / 6},${a.y + (b.y - before.y) / 6}`
    path += ` ${b.x - (after.x - a.x) / 6},${b.y - (after.y - a.y) / 6} ${b.x},${b.y}`
  }
  return path
}

const rawEdges = computed(() => {
  const ids = new Set(props.nodes.map(node => node.id))
  type Link = { id: string; from: string; to: string; labels: Set<string>; weight: number; anchor?: Anchor }
  const edges = new Map<string, Link>()
  for (const edge of props.edges) {
    if (!ids.has(edge.from) || !ids.has(edge.to)) continue
    const key = JSON.stringify([edge.from, edge.to, edge.kind])
    const merged: Link = edges.get(key) ?? { id: key, from: edge.from, to: edge.to, labels: new Set<string>(), weight: 0 }
    merged.labels.add(edgeLabel(edge))
    merged.anchor ??= edge.anchors?.[0]
    merged.weight += edge.weight ?? 1
    edges.set(key, merged)
  }
  return [...edges.values()]
})
const dense = computed(() => rawEdges.value.length > 10)
const backbone = computed(() => {
  const kept = new Set<string>()
  const outgoing = new Map<string, number>()
  const incoming = new Set<string>()
  for (const edge of [...rawEdges.value].sort((a, b) => b.weight - a.weight)) {
    const count = outgoing.get(edge.from) ?? 0
    if (count < 2) { kept.add(edge.id); outgoing.set(edge.from, count + 1) }
    if (!incoming.has(edge.to)) { kept.add(edge.id); incoming.add(edge.to) }
  }
  return kept
})

function directRoute(source: { x: number; y: number; height: number }, target: { x: number; y: number; height: number }) {
  const sx = source.x, sy = source.y, tx = target.x, ty = target.y
  if (direction.value === 'LR') {
    const startX = sx + (tx >= sx ? cardWidth / 2 : -cardWidth / 2)
    const endX = tx + (tx >= sx ? -cardWidth / 2 : cardWidth / 2)
    const offset = Math.max(44, Math.abs(endX - startX) * 0.45) * (tx >= sx ? 1 : -1)
    return {
      path: `M ${startX},${sy} C ${startX + offset},${sy} ${endX - offset},${ty} ${endX},${ty}`,
      x: (startX + endX) / 2,
      y: (sy + ty) / 2,
    }
  }
  const startY = sy + (ty >= sy ? source.height / 2 : -source.height / 2)
  const endY = ty + (ty >= sy ? -target.height / 2 : target.height / 2)
  const offset = Math.max(36, Math.abs(endY - startY) * 0.45) * (ty >= sy ? 1 : -1)
  return {
    path: `M ${sx},${startY} C ${sx},${startY + offset} ${tx},${endY - offset} ${tx},${endY}`,
    x: (sx + tx) / 2,
    y: (startY + endY) / 2,
  }
}

const graph = computed(() => {
  const g = new Graph({ multigraph: true }).setGraph({
    rankdir: direction.value, ranksep: 48, nodesep: 20, marginx: 20, marginy: 20, acyclicer: 'greedy',
  })
  for (const node of props.nodes) {
    const tags = node.badgeText || node.metricsText || node.issueCount || (node.status && node.status !== 'normal')
    const height = 80 + (tags ? 39 : 0) + Math.min(node.fields?.length ?? 0, 4) * 22 + (node.canDrillDown ? 32 : 0)
    g.setNode(node.id, { width: cardWidth, height })
  }
  const prune = dense.value && !showAllEdges.value
  const layoutIds = new Set(prune ? rawEdges.value.filter(edge => backbone.value.has(edge.id)).map(edge => edge.id) : rawEdges.value.map(edge => edge.id))
  for (const edge of rawEdges.value) {
    if (!layoutIds.has(edge.id)) continue
    const width = Math.max(64, [...edge.labels].join(' · ').length * 8)
    const labelSize = !dense.value ? { width, height: 18, labelpos: 'c' } : {}
    g.setEdge(edge.from, edge.to, { ...labelSize, weight: edge.weight }, edge.id)
  }
  if (props.nodes.length) layout(g)
  return {
    width: g.graph().width || 1, height: g.graph().height || 1,
    nodes: props.nodes.map(node => ({ ...node, ...g.node(node.id) })),
    edges: rawEdges.value.map(edge => {
      if (layoutIds.has(edge.id)) {
        const route = g.edge(edge.from, edge.to, edge.id)
        const points: Point[] = route.points
        const middle = (points.length - 1) / 2
        const a = points[Math.floor(middle)], b = points[Math.ceil(middle)]
        return {
          id: edge.id, from: edge.from, to: edge.to, anchor: edge.anchor, path: curve(points), label: [...edge.labels].join(' · '),
          x: route.x ?? (a.x + b.x) / 2, y: route.y ?? (a.y + b.y) / 2,
        }
      }
      const route = directRoute(g.node(edge.from), g.node(edge.to))
      return {
        id: edge.id, from: edge.from, to: edge.to, anchor: edge.anchor, path: route.path, label: [...edge.labels].join(' · '),
        x: route.x, y: route.y,
      }
    }),
  }
})

const visibleEdges = computed(() => {
  const showAll = !dense.value || showAllEdges.value
  const focused = dense.value ? [hoveredId.value, props.selectedId].filter(Boolean) : []
  const background = [], highlighted = []
  for (const edge of graph.value.edges) {
    const active = focused.includes(edge.from) || focused.includes(edge.to)
    if (!showAll && !active && !backbone.value.has(edge.id)) continue
    const display = { ...edge, active, muted: !active && focused.length > 0, label: active || showAll ? edge.label : '' }
    if (active) highlighted.push(display)
    else background.push(display)
  }
  return [...background, ...highlighted]
})

const fitScale = computed(() => Math.min(1, viewport.value.width / graph.value.width, viewport.value.height / graph.value.height))

function applyScale(scale: number) {
  const { width, height } = viewport.value
  camera.value = { x: (width - graph.value.width * scale) / 2, y: (height - graph.value.height * scale) / 2, scale }
}
function fit() { applyScale(fitScale.value) }
function autoFit() {
  applyScale(props.nodes.length >= 7 && fitScale.value < 0.72 ? 0.72 : fitScale.value)
}
watch(graph, autoFit, { immediate: true })
watch(() => props.initialDirection, value => { direction.value = value })
watch(() => props.nodes, () => { hoveredId.value = '' })

let resizeObserver: ResizeObserver | undefined
let measureFrame: number | undefined
function measureViewport({ width, height }: DOMRectReadOnly) {
  if (width > 0 && height > 0) viewport.value = { width, height }
  autoFit()
}
onMounted(() => {
  if (!svg.value) return
  const canvas = svg.value
  measureViewport(canvas.getBoundingClientRect())
  measureFrame = requestAnimationFrame(() => measureViewport(canvas.getBoundingClientRect()))
  if (typeof ResizeObserver === 'undefined') return
  resizeObserver = new ResizeObserver(([entry]) => {
    const { width, height } = entry.contentRect
    if (width !== viewport.value.width || height !== viewport.value.height) measureViewport(entry.contentRect)
  })
  resizeObserver.observe(canvas)
})
onBeforeUnmount(() => {
  window.clearTimeout(selectTimer)
  if (measureFrame !== undefined) cancelAnimationFrame(measureFrame)
  resizeObserver?.disconnect()
})

function position(event: MouseEvent): Point {
  const box = svg.value?.getBoundingClientRect()
  return {
    x: (event.clientX - (box?.left ?? 0)) * viewport.value.width / (box?.width || viewport.value.width),
    y: (event.clientY - (box?.top ?? 0)) * viewport.value.height / (box?.height || viewport.value.height),
  }
}

function zoom(factor: number, pivot = { x: viewport.value.width / 2, y: viewport.value.height / 2 }) {
  const { x, y, scale } = camera.value
  const next = Math.max(Math.min(.2, fitScale.value / 2), Math.min(3, scale * factor))
  camera.value = { x: pivot.x + (x - pivot.x) * next / scale, y: pivot.y + (y - pivot.y) * next / scale, scale: next }
}

function wheel(event: WheelEvent) {
  if (props.nodes.length && event.deltaY) zoom(event.deltaY < 0 ? 1.12 : 1 / 1.12, position(event))
}

function startDrag(event: PointerEvent) {
  if (drag.value || event.button !== 0) return
  suppressClick = false
  if (!props.nodes.length || (event.target as Element).closest('button')) return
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
    hoveredId.value = ''
    svg.value?.setPointerCapture?.(event.pointerId)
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
  <section class="topology-canvas card">
    <div class="topology-controls">
      <div class="topology-navigation">
        <button v-if="canGoUp" class="btn btn-sm topology-up" type="button" @click="emit('goUp')"><UiIcon name="arrow-left" />返回上级</button>
        <span v-if="levelLabel" class="topology-level">{{ levelLabel }}</span>
        <nav v-if="breadcrumbs?.length" class="topology-crumbs" aria-label="拓扑层级">
          <template v-for="(crumb, index) in breadcrumbs" :key="crumb.id">
            <UiIcon v-if="index" name="chevron-right" class="crumb-sep" :size="13" />
            <button type="button" class="crumb-btn" :title="crumb.label" :aria-current="index === breadcrumbs.length - 1 ? 'location' : undefined"
              @click="emit('navigateCrumb', crumb)">{{ crumb.label }}</button>
          </template>
        </nav>
        <span v-if="hasDrill" class="topology-hint">单击查详情 · 双击进内部</span>
      </div>
      <div class="topology-tools">
        <button v-if="dense" class="btn btn-sm" type="button" :title="showAllEdges ? '切换到精简连线' : '显示全部连线'"
          @click="showAllEdges = !showAllEdges">{{ showAllEdges ? '全部连线' : '精简连线' }}</button>
        <div class="topology-tool-group" role="group" aria-label="布局方向">
          <button class="btn btn-sm" type="button" :aria-pressed="direction === 'LR'" @click="direction = 'LR'">横向 LR</button>
          <button class="btn btn-sm" type="button" :aria-pressed="direction === 'TB'" @click="direction = 'TB'">纵向 TB</button>
        </div>
        <div class="topology-tool-group" role="group" aria-label="画布缩放">
          <button class="btn btn-sm" type="button" :disabled="!nodes.length" @click="zoom(1 / 1.2)"><UiIcon name="minus" :size="14" />缩小</button>
          <button class="btn btn-sm topology-scale" type="button" title="重置为 100%" :disabled="!nodes.length" @click="zoom(1 / camera.scale)">{{ Math.round(camera.scale * 100) }}%</button>
          <button class="btn btn-sm" type="button" :disabled="!nodes.length" @click="zoom(1.2)"><UiIcon name="plus" :size="14" />放大</button>
          <button class="btn btn-sm" type="button" :disabled="!nodes.length" @click="fit"><UiIcon name="maximize" :size="14" />适应画布</button>
        </div>
      </div>
    </div>
    <div class="topology-viewport">
      <svg ref="svg" class="topology-svg" :class="{ dragging: drag?.moved }" :viewBox="`0 0 ${viewport.width} ${viewport.height}`"
        aria-label="拓扑画布" role="group"
        @wheel.prevent="wheel" @pointerdown="startDrag" @pointermove="moveDrag"
        @pointerup="endDrag" @pointercancel="endDrag" @pointerleave="endDrag" @lostpointercapture="endDrag"
        @click.capture="preventDragClick" @dblclick.capture="preventDragClick" @keydown.capture="suppressClick = false">
        <defs>
          <marker v-for="active in [false, true]" :id="active ? `${markerId}-active` : markerId" :key="String(active)"
            viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 0 L 10 5 L 0 10 z" :fill="active ? 'var(--edge-active)' : 'var(--edge-stroke)'" />
          </marker>
        </defs>
        <g :key="stageKey" class="topology-stage" :class="stageTransition">
          <g class="topology-content" :transform="`translate(${camera.x} ${camera.y}) scale(${camera.scale})`">
            <g v-for="edge in visibleEdges" :key="edge.id" class="topology-edge" :class="{ 'edge-active': edge.active, 'edge-muted': edge.muted }"
              :data-from="edge.from" :data-to="edge.to" :aria-hidden="edge.anchor ? undefined : true"
              :role="edge.anchor ? 'button' : undefined" :tabindex="edge.anchor ? 0 : undefined"
              :aria-label="edge.anchor && `查看${edge.label}源码 ${edge.anchor.path}:L${edge.anchor.line}`"
              @click="edge.anchor && emit('openSource', edge.anchor)"
              @keydown.enter.prevent="edge.anchor && emit('openSource', edge.anchor)"
              @keydown.space.prevent="edge.anchor && emit('openSource', edge.anchor)">
              <path :d="edge.path" :marker-end="`url(#${markerId}${edge.active ? '-active' : ''})`" />
              <path v-if="edge.anchor" :d="edge.path" class="edge-hit" />
              <text v-if="edge.label" :x="edge.x" :y="edge.y" dy="-.42em" text-anchor="middle">{{ edge.label }}</text>
            </g>
            <foreignObject v-for="node in graph.nodes" :key="node.id"
              :x="node.x - cardWidth / 2" :y="node.y - node.height / 2" :width="cardWidth" :height="node.height"
              class="topology-node" :data-id="node.id"
              @pointerenter="hoveredId = drag?.moved ? '' : node.id" @pointerleave="hoveredId = ''">
              <div xmlns="http://www.w3.org/1999/xhtml" class="topology-card"
                :class="[node.status, node.tone ? `tone-${node.tone}` : undefined, { selected: node.id === selectedId }]"
                @click="selectNode($event, node)" @dblclick="node.canDrillDown && drillDown(node.id)">
                <button type="button" class="topology-title" :title="node.title" :aria-pressed="node.id === selectedId">{{ node.title }}</button>
                <p class="topology-subtitle" :title="node.subtitle">{{ node.subtitle }}</p>
                <div v-if="node.badgeText || node.metricsText || node.issueCount || (node.status && node.status !== 'normal')" class="topology-badges">
                  <span v-if="node.badgeText" class="badge topology-badge">{{ node.badgeText }}</span>
                  <span v-if="node.metricsText" class="badge topology-badge">{{ node.metricsText }}</span>
                  <span v-if="node.issueCount" class="badge badge-red"><UiIcon name="alert" :size="12" />{{ node.issueCount }} 处批注</span>
                  <span v-if="node.status === 'changed'" class="badge badge-red">直接改动</span>
                  <span v-else-if="node.status === 'affected'" class="badge badge-amber">波及影响</span>
                </div>
                <ul v-if="node.fields?.length" class="topology-fields">
                  <li v-for="field in node.fields.slice(0, 4)" :key="field.name">
                    <span :title="field.name">{{ field.name }}{{ field.primary ? ' · 主键' : '' }}</span>
                    <code :title="field.type">{{ field.type }}</code>
                  </li>
                </ul>
                <button v-if="node.canDrillDown" class="topology-drill" type="button" @click.stop="drillDown(node.id)" @dblclick.stop>
                  <span>{{ node.drillLabel || '查看内部结构' }}</span>
                  <UiIcon name="chevron-right" class="drill-chevron" :size="16" />
                </button>
              </div>
            </foreignObject>
          </g>
        </g>
      </svg>
      <p v-if="!nodes.length" class="topology-empty empty-box">{{ emptyText }}</p>
    </div>
  </section>
</template>

<style scoped>
.topology-controls {
  display: flex; justify-content: space-between; align-items: center; gap: 12px;
  min-height: 40px; padding: 4px 10px; border-bottom: 1px solid var(--border); overflow-x: auto;
}
.topology-navigation, .topology-tools, .topology-tool-group, .topology-crumbs { display: flex; align-items: center; gap: 4px; white-space: nowrap; }
.topology-navigation, .topology-tools { gap: 8px; }
.topology-navigation { min-width: 0; overflow-x: auto; }
.topology-tools { flex: none; }
.topology-up, .topology-controls [aria-pressed="true"] { background: var(--accent-soft); border-color: var(--accent-border); color: var(--accent); }
.topology-up { font-weight: 600; padding-inline: 7px; }
.topology-level { background: var(--subtle); color: var(--secondary); font-size: 11.5px; border-radius: 999px; padding: 3px 9px; }
.topology-hint { margin-left: 4px; font-size: 11.5px; color: var(--muted); }
.topology-crumbs button { max-width: 128px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.topology-crumbs [aria-current] { color: var(--primary); font-weight: 750; }
.topology-scale { justify-content: center; min-width: 47px; font-variant-numeric: tabular-nums; }
.topology-viewport { position: relative; }
.topology-svg {
  display: block; width: 100%; height: clamp(460px, calc(100vh - 178px), 840px); touch-action: none;
  cursor: grab; user-select: none; background: radial-gradient(var(--canvas-dot) 1px, transparent 1px) 0 0 / 18px 18px var(--canvas-bg);
}
.topology-svg.dragging, .topology-svg.dragging .topology-card, .topology-svg.dragging button { cursor: grabbing; }
.topology-stage { transform-box: view-box; transform-origin: 50% 50%; }
.topology-stage.stage-in { animation: stage-in .2s ease-out; }
.topology-stage.stage-back { animation: stage-back .2s ease-out; }
@keyframes stage-in { from { opacity: 0; transform: scale(.95); } to { opacity: 1; transform: scale(1); } }
@keyframes stage-back { from { opacity: 0; transform: scale(1.04); } to { opacity: 1; transform: scale(1); } }
.topology-empty { position: absolute; inset: 0; display: grid; place-items: center; pointer-events: none; }
.topology-edge { transition: opacity .15s ease; }
.topology-edge path { fill: none; stroke: var(--edge-stroke); stroke-width: 1.6; }
.topology-edge text { fill: var(--secondary); font-size: 11px; paint-order: stroke; stroke: var(--edge-label-bg); stroke-width: 4px; stroke-linejoin: round; }
.topology-edge.edge-active path { stroke: var(--edge-active); stroke-width: 2.2; }
.topology-edge.edge-active text { fill: var(--primary); font-weight: 650; }
.topology-edge.edge-muted { opacity: .16; }
.topology-edge[role="button"] { cursor: pointer; }
.topology-edge[role="button"]:is(:hover, :focus-visible) { opacity: 1; }
.topology-edge[role="button"]:is(:hover, :focus-visible) path { stroke: var(--accent); }
.topology-edge .edge-hit { opacity: 0; pointer-events: stroke; stroke-width: 20px; vector-effect: non-scaling-stroke; }
.topology-edge.edge-active .edge-hit { stroke-width: 20px; }
.topology-node { overflow: visible; }
.topology-card {
  display: flex; flex-direction: column; cursor: pointer; transition: border-color .16s, box-shadow .16s;
  height: 100%; padding: 9px 12px; overflow: hidden; border: 1px solid var(--tone-border, var(--border)); border-inline-start: 4px solid var(--card-stripe, var(--border-strong));
  border-radius: 10px; background: var(--tone-card-bg, var(--surface)); box-shadow: var(--card-shadow);
}
.topology-card.changed {
  --card-stripe: var(--red-border); --tone-badge-bg: var(--red-bg); --tone-badge-fg: var(--red-fg); --card-highlight: var(--red-border);
  background: var(--red-soft); border-color: var(--red-border);
}
.topology-card.affected {
  --card-stripe: var(--amber-border); --tone-badge-bg: var(--amber-bg); --tone-badge-fg: var(--amber-fg); --card-highlight: var(--amber-border);
  background: var(--amber-soft); border-color: var(--amber-border);
}
.topology-card.normal { border-inline-start-color: var(--card-stripe, var(--green-border)); }
.topology-card.selected { box-shadow: inset 0 0 0 1px var(--card-highlight, var(--accent)), var(--card-shadow); }
.topology-card:is(:hover, :focus-within) {
  border-color: var(--card-highlight, var(--card-stripe, var(--accent)));
  box-shadow: 0 5px 14px var(--focus-ring), var(--card-shadow);
}
.topology-title, .topology-fields li > * { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.topology-title { display: block; max-width: 100%; padding: 0; background: none; border: 0; text-align: left; font-size: 14px; font-weight: 700; }
.topology-subtitle { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; color: var(--muted); font-size: 12.5px; }
.topology-badges { display: flex; gap: 3px 5px; flex-wrap: wrap; margin-top: 4px; }
.topology-badges .badge { font-size: 10px; }
.topology-badge { background: var(--tone-badge-bg, var(--neutral-bg)); color: var(--tone-badge-fg, var(--secondary)); }
.topology-fields { padding: 0; margin: 4px 0 0; list-style: none; }
.topology-fields li { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; font-size: 11px; line-height: 20px; border-top: 1px solid var(--border-soft); }
.topology-fields code { justify-self: end; max-width: 100%; color: var(--muted); }
.topology-drill {
  display: inline-flex; align-items: center; gap: 5px; justify-content: space-between; flex: none;
  margin: auto -12px -9px; padding: 0 13px; height: 32px; border: 0; border-top: 1px solid var(--tone-border, var(--border-soft));
  font-size: 12px; font-weight: 600; color: var(--tone-badge-fg, var(--accent)); background: transparent;
  transition: background .16s;
}
.topology-drill:focus-visible { outline-offset: -3px; }
.drill-chevron { transition: transform .16s ease-out; }
.topology-card:is(:hover, :focus-within) .topology-drill { background: var(--tone-badge-bg, var(--accent-soft)); }
.topology-card:is(:hover, :focus-within) .drill-chevron { transform: translateX(3px); }
@media (prefers-reduced-motion: reduce) {
  .topology-stage.stage-in, .topology-stage.stage-back { animation: none; }
  .topology-card, .topology-drill, .drill-chevron, .topology-edge { transition: none; }
}
@media (max-width: 680px), (max-height: 540px) {
  .topology-svg { height: clamp(240px, 58dvh, 520px); }
  .topology-controls, .topology-tools, .topology-tool-group { flex-wrap: wrap; gap: 5px; }
  .topology-navigation, .topology-tools { max-width: 100%; overflow-x: auto; }
  .topology-controls button { min-height: 34px; }
}
</style>
