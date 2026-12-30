<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import UiIcon from '../UiIcon.vue'

const props = defineProps<{
  username: string
  password: string
  loading: boolean
  error: string
  theme: 'light' | 'dark'
}>()

const emit = defineEmits<{
  'update:username': [value: string]
  'update:password': [value: string]
  submit: []
  clearError: []
}>()

type Point = { x: number; y: number }
type GraphNode = Point & {
  home: Point
  label: string
  changed: boolean
  outgoing: number[]
  hover: number
  impact: number
}
type Edge = { from: number; to: number; phase: number; active: boolean }
type Ripple = Point & { start: number; hops: Int8Array; radius: number; fade: number }
type Context = CanvasRenderingContext2D

// Percentage anchors wind around the form. A flag marks an unnamed changed dependency.
type Anchor = [x: number, y: number, symbol?: string | true]
const desktop: Anchor[][] = [
  [
    [3, 30], [9, 11], [21, 17, 'AST'], [31, 5], [42, 12], [53, 5],
    [64, 13, 'Topology'], [76, 6], [86, 16], [97, 9], [92, 31, 'RBAC'], [98, 48],
    [91, 64, true], [96, 85], [83, 84, 'Coverage'], [72, 95], [62, 87], [49, 95],
    [38, 87, 'ImpactGraph'], [27, 94], [16, 83], [4, 90], [8, 68, 'CFG Diff'], [2, 52],
  ],
  [
    [14, 38, 'Table.update'], [26, 29, true], [36, 22], [50, 19], [61, 30],
    [74, 22], [79, 37], [85, 51, 'upsert'], [76, 66, 'ReviewGate'], [64, 76],
    [51, 81], [42, 71], [29, 76], [20, 59], [26, 46],
  ],
  [[36, 48], [45, 35], [58, 44], [64, 60], [48, 58]],
]
const compact: Anchor[][] = [
  [
    [4, 11], [16, 4, 'AST'], [34, 9], [49, 4], [69, 6, 'Topology'], [92, 3],
    [97, 17], [89, 30], [96, 45], [89, 59], [97, 71], [94, 87],
    [83, 96, 'ReviewGate'], [66, 91], [48, 97], [31, 93], [10, 96, 'CFG Diff'],
    [3, 84], [10, 70], [3, 57], [10, 41], [4, 29],
  ],
  [
    [13, 17, 'Table.update'], [41, 13], [56, 12, true], [81, 17, 'RBAC'],
    [65, 28], [74, 42], [67, 56], [78, 71], [82, 84, 'upsert'], [55, 86, true],
    [37, 81], [19, 87, 'Coverage'], [30, 72], [23, 53, 'ImpactGraph'], [36, 40], [26, 28],
  ],
]

const canvas = ref<HTMLCanvasElement | null>(null)
const nodes: GraphNode[] = []
const edges: Edge[] = []
const ripples: Ripple[] = []
const cursor = { x: 0, y: 0, inside: false, strength: 0 }
const tau = Math.PI * 2
const hopMs = 110
let width = 0
let height = 0
let pixelRatio = 1
let time = 0
let reduced = false

function distance(a: Point, b: Point) {
  return Math.hypot(b.x - a.x, b.y - a.y)
}

function connect(from: number, to: number) {
  nodes[from].outgoing.push(to)
  edges.push({ from, to, phase: (edges.length * 0.618) % 1, active: false })
}

function layout() {
  nodes.length = edges.length = ripples.length = 0
  const layers = width < 760 ? compact : desktop
  let outer: number[] = []
  for (const [depth, layer] of layers.entries()) {
    const ids = layer.map(([x, y, symbol]) => {
      const home = { x: x * width / 100, y: y * height / 100 }
      nodes.push({
        ...home, home, label: typeof symbol === 'string' ? symbol : '',
        changed: symbol === true || symbol === 'Table.update' || symbol === 'upsert',
        outgoing: [], hover: 0, impact: 0,
      })
      return nodes.length - 1
    })
    // Opposite flows on adjacent layers keep every node reachable. Short branches
    // join the layers at their nearest neighbours, independent of the drift.
    ids.forEach((id, i) => {
      const next = ids[(i + 1) % ids.length]
      if (depth % 2) connect(next, id)
      else connect(id, next)
      if (!outer.length || i % 4 === 2) return
      const near = outer.reduce((a, b) => distance(nodes[id], nodes[a]) < distance(nodes[id], nodes[b]) ? a : b)
      if (i % 2) connect(near, id)
      else connect(id, near)
    })
    outer = ids
  }
}

function position(event: MouseEvent) {
  const rect = canvas.value!.getBoundingClientRect()
  return { x: event.clientX - rect.left, y: event.clientY - rect.top }
}

function explore(event: PointerEvent) {
  if (reduced || event.pointerType === 'touch') return
  Object.assign(cursor, position(event), { inside: true })
}

function followCard(event: PointerEvent) {
  if (reduced || event.pointerType === 'touch') return
  const card = event.currentTarget as HTMLElement
  const rect = card.getBoundingClientRect()
  card.style.setProperty('--card-mx', `${event.clientX - rect.left}px`)
  card.style.setProperty('--card-my', `${event.clientY - rect.top}px`)
}

function propagate(event: MouseEvent) {
  if (reduced || !nodes.length) return
  const origin = position(event)
  const seed = nodes.reduce((best, node, i) => distance(node, origin) < distance(nodes[best], origin) ? i : best, 0)
  const hops = new Int8Array(nodes.length).fill(-1)
  hops[seed] = 0
  const queue = [seed]
  for (const id of queue) {
    if (hops[id] === 3) continue
    for (const next of nodes[id].outgoing) {
      if (hops[next] !== -1) continue
      hops[next] = hops[id] + 1
      queue.push(next)
    }
  }
  if (ripples.length === 6) ripples.shift()
  ripples.push({ ...origin, start: time, hops, radius: 0, fade: 1 })
}

function palette(dark: number) {
  function mix(light: number, night: number) {
    const channel = (shift: number) => Math.round(((light >> shift) & 255) * (1 - dark) + ((night >> shift) & 255) * dark)
    return `rgb(${channel(16)},${channel(8)},${channel(0)})`
  }
  return {
    line: mix(0x64748b, 0x94abcf),
    dot: mix(0x475569, 0xe2e8f0),
    blue: mix(0x4f46e5, 0x60a5fa),
    red: mix(0xdc2626, 0xf87171),
    echo: mix(0xe11d48, 0xef4444),
    label: mix(0x334155, 0xc8d8ee),
    paper: mix(0xf4f6fb, 0x090c14),
  }
}

let dark = Number(props.theme === 'dark')
let colors = palette(dark)

function glow(ctx: Context, p: Point, radius: number, color: string, alpha: number) {
  const light = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, radius)
  light.addColorStop(0, color)
  light.addColorStop(1, 'transparent')
  ctx.globalAlpha = alpha
  ctx.fillStyle = light
  ctx.fillRect(p.x - radius, p.y - radius, radius * 2, radius * 2)
}

function disc(ctx: Context, p: Point, radius: number, color: string, alpha: number) {
  ctx.beginPath()
  ctx.arc(p.x, p.y, radius, 0, tau)
  ctx.globalAlpha = alpha
  ctx.fillStyle = color
  ctx.fill()
}

function ring(ctx: Context, p: Point, radius: number, color: string, alpha: number, stroke = 1) {
  ctx.beginPath()
  ctx.arc(p.x, p.y, radius, 0, tau)
  ctx.globalAlpha = alpha
  ctx.lineWidth = stroke
  ctx.strokeStyle = color
  ctx.stroke()
}

function drawRipples(ctx: Context) {
  const reach = Math.min(620, Math.hypot(width, height) * 0.42)
  for (const wave of ripples) {
    const t = (time - wave.start) / 1350
    wave.fade = (1 - t) ** 2
    wave.radius = reach * (1 - wave.fade)
    ring(ctx, wave, wave.radius, colors.blue, wave.fade * 0.08, 6)
    ring(ctx, wave, wave.radius, colors.blue, wave.fade * 0.7, 1.25)
    if (t > 0.075) ring(ctx, wave, reach * (1 - (1.075 - t) ** 2), colors.echo, wave.fade * 0.42)
  }
}

function updateNode(node: GraphNode, i: number) {
  const amplitude = Math.min(13, width * 0.011, height * 0.016)
  const phase = time * 0.00032 + i * 2.4
  // Both harmonics are bounded by the anchor's margin, including at the viewport edges.
  node.x = node.home.x + amplitude * (Math.sin(phase) + 0.48 * Math.cos(phase * 0.43 + i))
  node.y = node.home.y + amplitude * (Math.cos(phase * 0.82) + 0.35 * Math.sin(phase * 0.37 - i))
  node.hover = cursor.strength * Math.max(0, 1 - (distance(node, cursor) / 200) ** 2) ** 2
  node.impact = 0
  for (const wave of ripples) {
    const since = time - wave.start - wave.hops[i] * hopMs
    const flash = wave.hops[i] >= 0 && since >= 0 ? Math.max(0, 1 - since / 580) ** 2 : 0
    const front = Math.max(0, 1 - Math.abs(distance(wave, node) - wave.radius) / 54)
    node.impact = Math.max(node.impact, flash, front * wave.fade * 0.65)
  }
}

function pulse(ctx: Context, a: Point, b: Point, progress: number, color: string, power: number, fast = false) {
  const x = a.x + (b.x - a.x) * progress
  const y = a.y + (b.y - a.y) * progress
  const length = Math.min(progress, fast ? 0.56 : 0.23)
  const tailX = x - (b.x - a.x) * length
  const tailY = y - (b.y - a.y) * length
  const trail = ctx.createLinearGradient(tailX, tailY, x, y)
  trail.addColorStop(0, 'transparent')
  trail.addColorStop(1, color)
  ctx.beginPath()
  ctx.moveTo(tailX, tailY)
  ctx.lineTo(x, y)
  ctx.globalAlpha = power
  ctx.lineWidth = fast ? 1.8 : 1.2
  ctx.strokeStyle = trail
  ctx.stroke()
  glow(ctx, { x, y }, fast ? 12 : 7, color, power * 0.45)
  disc(ctx, { x, y }, fast ? 2.1 : 1.4, color, power)
}

function drawEdge(ctx: Context, edge: Edge, dt: number) {
  const { from, to } = edge
  const a = nodes[from]
  const b = nodes[to]
  const hover = Math.max(a.hover, b.hover)
  const ink = a.changed ? colors.red : colors.blue
  let impact = 0
  for (const wave of ripples) {
    const hop = wave.hops[from]
    if (hop < 0 || wave.hops[to] !== hop + 1) continue
    const age = time - wave.start - hop * hopMs
    if (age < 0) continue
    impact = Math.max(impact, 1 - age / 510)
    if (age < hopMs) pulse(ctx, a, b, age / hopMs, b.changed ? colors.red : ink, 1, true)
  }
  const energy = Math.max(hover, impact)
  const dx = b.x - a.x
  const dy = b.y - a.y
  const length = Math.hypot(dx, dy) || 1
  const ux = dx / length
  const uy = dy / length
  const arrowX = a.x + dx * 0.66
  const arrowY = a.y + dy * 0.66
  ctx.beginPath()
  ctx.moveTo(a.x + ux * 5, a.y + uy * 5)
  ctx.lineTo(b.x - ux * 5, b.y - uy * 5)
  ctx.strokeStyle = energy > 0.05 || a.changed ? ink : colors.line
  ctx.lineWidth = 0.8 + energy * 0.55
  ctx.globalAlpha = 0.26 + energy * 0.53
  ctx.stroke()
  ctx.beginPath()
  ctx.moveTo(arrowX - 4 * ux + 2 * uy, arrowY - 4 * uy - 2 * ux)
  ctx.lineTo(arrowX, arrowY)
  ctx.lineTo(arrowX - 4 * ux - 2 * uy, arrowY - 4 * uy + 2 * ux)
  ctx.globalAlpha += 0.13
  ctx.stroke()

  if (hover > 0.15 && !edge.active) edge.phase = 0
  edge.active = hover > 0.15
  edge.phase = (edge.phase + dt * (1 + hover * 4) / (5400 + length * 7)) % 1
  const progress = edge.phase * 4
  if (progress < 1) pulse(ctx, a, b, progress, ink, (0.58 + energy * 0.42) * Math.sin(progress * Math.PI))
}

function drawCursor(ctx: Context) {
  if (cursor.strength < 0.01) return
  const nearby = nodes.filter(n => n.hover > 0.01).sort((a, b) => b.hover - a.hover).slice(0, 3)
  for (const node of nearby) {
    ctx.beginPath()
    ctx.moveTo(cursor.x, cursor.y)
    ctx.lineTo(node.x, node.y)
    ctx.strokeStyle = node.changed ? colors.red : colors.blue
    ctx.lineWidth = 0.9
    ctx.globalAlpha = node.hover * 0.54
    ctx.stroke()
  }
  glow(ctx, cursor, 44, colors.blue, cursor.strength * 0.13)
  glow(ctx, cursor, 10, colors.blue, cursor.strength * 0.5)
  disc(ctx, cursor, 1.7, colors.blue, cursor.strength)
}

function drawNode(ctx: Context, node: GraphNode, i: number) {
  const { x, y, label, changed } = node
  const energy = Math.max(node.hover, node.impact)
  const core = changed || !!label
  const ink = changed ? colors.red : colors.blue
  const breath = 0.5 + 0.5 * Math.sin(time * 0.0022 + i)
  const size = (core ? 3 : 1.6 + (i % 3) * 0.33) + energy * 1.45
  if (core || energy > 0.005) {
    const ambient = changed ? 0.21 + breath * 0.14 : core ? 0.18 : 0
    glow(ctx, node, (changed ? 23 : 15) + 15 * energy, ink, ambient + energy * 0.42)
    ring(ctx, node, size + 4, ink, (core ? 0.4 : 0) + energy * 0.5)
  }
  if (changed) ring(ctx, node, 10 + breath * 6, colors.echo, 0.24 - breath * 0.18)
  disc(ctx, node, size, core || energy > 0.1 ? ink : colors.dot, 0.76 + energy * 0.24)
  if (core) disc(ctx, node, 1.1, colors.paper, 0.95)
  if (!label) return

  const labelWidth = ctx.measureText(label).width + 10
  const left = Math.round(x + (node.home.x > width * 0.8 ? -labelWidth - 11 : 11))
  const top = Math.round(y - 9)
  ctx.beginPath()
  ctx.roundRect(left, top, labelWidth, 18, 4)
  ctx.fillStyle = colors.paper
  ctx.globalAlpha = 0.82 + energy * 0.16
  ctx.fill()
  ctx.fillStyle = changed || energy > 0.4 ? ink : colors.label
  ctx.globalAlpha = 0.73 + energy * 0.27
  ctx.fillText(label, left + 5, top + 12)
}

function paint(ctx: Context, dt: number) {
  ctx.clearRect(0, 0, width, height)
  ctx.lineJoin = ctx.lineCap = 'round'
  ctx.font = '11px ui-monospace, "SFMono-Regular", Consolas, monospace'
  cursor.strength += (Number(cursor.inside) - cursor.strength) * (1 - Math.exp(-dt / (cursor.inside ? 65 : 210)))
  while (ripples.length && time - ripples[0].start >= 1350) ripples.shift()
  drawRipples(ctx)
  nodes.forEach(updateNode)
  for (const edge of edges) drawEdge(ctx, edge, dt)
  drawCursor(ctx)
  nodes.forEach((node, i) => drawNode(ctx, node, i))
}

let context: Context | null = null
let observer: ResizeObserver | undefined
let motion: MediaQueryList | undefined
let frame: number | undefined
let lastFrame: number | undefined

function getContext(element: HTMLCanvasElement) {
  try {
    return element.getContext('2d')
  } catch {
    return null
  }
}

function animate(timestamp: number) {
  if (reduced || !context) return
  const dt = Math.min(50, timestamp - (lastFrame ?? timestamp))
  lastFrame = timestamp
  time += dt
  const target = Number(props.theme === 'dark')
  if (dark !== target) {
    dark += Math.sign(target - dark) * Math.min(Math.abs(target - dark), dt / 280)
    colors = palette(dark)
  }
  paint(context, dt)
  frame = window.requestAnimationFrame(animate)
}

function stop() {
  if (frame !== undefined && typeof window.cancelAnimationFrame === 'function') {
    window.cancelAnimationFrame(frame)
  }
  frame = lastFrame = undefined
}

function resize() {
  const element = canvas.value
  if (!element) return
  const rect = element.getBoundingClientRect()
  const ratio = Math.min(window.devicePixelRatio || 1, 2)
  if (!rect.width || !rect.height) return
  if (width === rect.width && height === rect.height && ratio === pixelRatio) return
  const ctx = context ?? getContext(element)
  if (!ctx) return
  context = ctx
  width = rect.width
  height = rect.height
  pixelRatio = ratio
  element.width = Math.round(width * ratio)
  element.height = Math.round(height * ratio)
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
  layout()
  paint(ctx, 0)
  if (!reduced && frame === undefined) frame = window.requestAnimationFrame(animate)
}

function staticFrame() {
  dark = Number(props.theme === 'dark')
  colors = palette(dark)
  if (context) paint(context, 0)
}

function syncMotion() {
  reduced = !!motion?.matches || typeof window.requestAnimationFrame !== 'function'
    || typeof window.cancelAnimationFrame !== 'function'
  if (reduced) {
    stop()
    cursor.inside = false
    cursor.strength = 0
    ripples.length = 0
    staticFrame()
  } else if (context && frame === undefined) {
    frame = window.requestAnimationFrame(animate)
  }
}

watch(() => props.theme, () => {
  if (reduced || !context) staticFrame()
})

onMounted(() => {
  if (!canvas.value) return
  if (typeof window.matchMedia === 'function') {
    motion = window.matchMedia('(prefers-reduced-motion: reduce)')
    motion?.addEventListener?.('change', syncMotion)
  }
  syncMotion()
  resize()
  if (typeof ResizeObserver === 'function') {
    observer = new ResizeObserver(resize)
    observer.observe(canvas.value)
  }
  window.addEventListener('resize', resize)
})

onUnmounted(() => {
  stop()
  observer?.disconnect()
  motion?.removeEventListener?.('change', syncMotion)
  window.removeEventListener('resize', resize)
  context = null
})
</script>

<template>
  <main class="impact-landing" :data-theme="props.theme">
    <canvas ref="canvas" aria-hidden="true" @pointermove="explore" @pointerleave="cursor.inside = false"
      @pointercancel="cursor.inside = false" @click="propagate" />
    <section class="login-glass" @pointermove="followCard">
      <div class="trace-brand"><span>IT</span>ImpactTrace</div>
      <h1>登录代码审阅工作台</h1>
      <p class="subtitle">代码知识图谱与变更影响审阅工作台</p>
      <div v-if="error" class="login-error" role="alert">
        <UiIcon name="alert" :size="16" />
        <span>{{ error }}</span>
        <button type="button" aria-label="关闭提示" @click="emit('clearError')">
          <UiIcon name="close" />
        </button>
      </div>
      <form @submit.prevent="emit('submit')">
        <label>用户名
          <input name="username" autocomplete="username" required maxlength="80" :value="username"
            @input="emit('update:username', ($event.target as HTMLInputElement).value)" />
        </label>
        <label>密码
          <input name="password" type="password" autocomplete="current-password" required maxlength="256"
            :value="password" @input="emit('update:password', ($event.target as HTMLInputElement).value)" />
        </label>
        <button type="submit" :disabled="loading">{{ loading ? '登录中…' : '登录' }}</button>
      </form>
      <p class="graph-hint">移动鼠标探索影响图谱 · 点击背景触发传播波纹</p>
    </section>
  </main>
</template>

<style scoped>
@property --trace-angle {
  syntax: "<angle>";
  initial-value: 0deg;
  inherits: false;
}

.impact-landing {
  --ink: #111522;
  --sub: #414b5f;
  --quiet: #606b80;
  --glass: rgb(255 255 255 / 73%);
  --rim: #8493ba50;
  --glint: #8193f1b0;
  --shine: #ffffffed;
  --shadow: 0 24px 64px -22px #24356033, 0 4px 14px -5px #2e416217;
  --field: #ffffffad;
  --field-line: #52617d40;
  --focus: #4f46e5;
  --action: #151822;
  --action-hover: #292e3c;
  --on-action: #fff;
  --danger: #b91c1c;
  flex: 1;
  min-height: calc(100dvh - var(--auth-topbar-h, 52px));
  min-width: 0;
  width: 100%;
  position: relative;
  overflow: hidden;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  place-items: center;
  padding-block: 24px;
  box-sizing: border-box;
  isolation: isolate;
  color-scheme: light;
  color: var(--ink);
  background: radial-gradient(ellipse 62% 65% at 50% 0%, #dbe1ffbf, transparent), #f4f6fb;
  transition: color 280ms;
}
.impact-landing[data-theme="dark"] {
  --ink: #f4f6fb;
  --sub: #ced3df;
  --quiet: #9da5b6;
  --glass: rgb(15 17 24 / 76%);
  --rim: #dbe2ff29;
  --glint: #90b9ff8c;
  --shine: #e6efff70;
  --shadow: 0 32px 88px -22px #000c, 0 5px 16px #0004;
  --field: #05060b70;
  --field-line: #d9e1ff2b;
  --focus: #60a5fa;
  --action: #f1f5fa;
  --action-hover: #fff;
  --on-action: #090a0e;
  --danger: #fca5a5;
  color-scheme: dark;
}
.impact-landing::before {
  content: "";
  position: absolute;
  inset: 0;
  background:
    radial-gradient(ellipse 64% 70% at 50% -8%, #172d5685, transparent),
    radial-gradient(ellipse at center, #10152255, transparent 74%), #050507;
  opacity: 0;
  transition: opacity 280ms;
}
.impact-landing[data-theme="dark"]::before { opacity: 1; }
canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  color: #59709f38;
  --grid: color-mix(in srgb, currentColor 22%, transparent);
  background-image:
    radial-gradient(circle, currentColor 0.9px, transparent 1px),
    linear-gradient(90deg, var(--grid) 1px, transparent 1px),
    linear-gradient(var(--grid) 1px, transparent 1px);
  background-size: 32px 32px;
  background-position: center, calc(50% + 16px) center, center calc(50% + 16px);
  transition: color 280ms;
}
.impact-landing[data-theme="dark"] canvas { color: #96b6ff27; }

.login-glass {
  position: relative;
  box-sizing: border-box;
  width: min(392px, calc(100% - 32px));
  padding: 32px 32px 24px;
  border-radius: 20px;
  background-color: var(--glass);
  background-image: linear-gradient(155deg, #ffffff09, transparent 42%);
  -webkit-backdrop-filter: blur(24px) saturate(150%);
  backdrop-filter: blur(24px) saturate(150%);
  box-shadow: var(--shadow);
  transition: background-color 280ms, box-shadow 280ms;
}
.login-glass::before, .login-glass::after {
  content: "";
  position: absolute;
  pointer-events: none;
}
.login-glass::before {
  inset: 0;
  border-radius: inherit;
  padding: 1px;
  background:
    radial-gradient(135px circle at var(--card-mx, 50%) var(--card-my, -150px), var(--glint), transparent),
    conic-gradient(from var(--trace-angle), transparent 0deg 235deg, var(--glint) 305deg, transparent 360deg),
    var(--rim);
  -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
  -webkit-mask-composite: xor;
  mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
  mask-composite: exclude;
  animation: trace-orbit 12s linear infinite;
}
.login-glass:not(:hover)::before { --card-my: -150px; }
.login-glass::after {
  inset: 0 6% auto;
  height: 1px;
  background: linear-gradient(90deg, transparent, var(--shine) 40%, transparent);
}
@keyframes trace-orbit { to { --trace-angle: 360deg; } }

.trace-brand {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 16px;
  line-height: 1.2;
  font-weight: 650;
  letter-spacing: -0.5px;
}
.trace-brand span {
  display: grid;
  place-items: center;
  width: 27px;
  height: 27px;
  border-radius: 7px;
  background-color: var(--action);
  color: var(--on-action);
  box-shadow: inset 0 1px 1px #ffffff40, 0 2px 4px #050a1914;
  font: 700 13px/1 var(--mono, ui-monospace, monospace);
  transition: background-color 280ms, color 280ms;
}
h1 {
  margin: 24px 0 0;
  font-size: 23px;
  letter-spacing: -0.03em;
  line-height: 1.4;
  font-weight: 650;
}
.subtitle, .graph-hint {
  color: var(--quiet);
  margin: 6px 0 0;
  font-size: 13px;
  line-height: 1.6;
  transition: color 280ms;
}
form, label { display: grid; grid-template-columns: minmax(0, 1fr); }
form { margin-top: 25px; gap: 17px; }
label {
  color: var(--sub);
  font-size: 13px;
  font-weight: 500;
  line-height: 1.5;
  gap: 7px;
  transition: color 280ms;
}
input, button {
  box-sizing: border-box;
  font-family: inherit;
  border-radius: 8px;
  transition: border-color 160ms, box-shadow 160ms, background-color 220ms, color 220ms, transform 150ms;
}
input {
  width: 100%;
  min-width: 0;
  height: 42px;
  color: var(--ink);
  font-size: 14px;
  font-weight: 400;
  padding: 0 12px;
  background-color: var(--field);
  border: 1px solid var(--field-line);
  box-shadow: 0 1px 2px #03091a08;
  caret-color: var(--focus);
}
input:hover { border-color: color-mix(in srgb, var(--field-line), var(--quiet) 38%); }
input:focus {
  outline: none;
  border-color: var(--focus);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--focus) 16%, transparent);
}
button { cursor: pointer; border: 0; }
button:focus-visible { outline: 2px solid var(--focus); outline-offset: 3px; }
button[type="submit"] {
  height: 43px;
  margin-top: 6px;
  color: var(--on-action);
  background-color: var(--action);
  box-shadow: inset 0 1px 1px #ffffff29, 0 2px 4px #05091818;
  font-size: 14px;
  font-weight: 600;
}
button[type="submit"]:enabled:hover {
  background-color: var(--action-hover);
  box-shadow: 0 3px 10px #05091826;
}
button[type="submit"]:enabled:active { transform: scale(0.99); }
button:disabled { cursor: wait; opacity: 0.65; }
.graph-hint {
  margin-top: 23px;
  text-align: center;
  font-size: 11.5px;
  text-wrap: balance;
}
.login-error {
  margin-top: 18px;
  padding: 6px 6px 6px 11px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--danger);
  font-size: 13px;
  background: color-mix(in srgb, var(--danger) 7%, transparent);
  border: 1px solid color-mix(in srgb, var(--danger) 22%, transparent);
}
.login-error span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.login-error button {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  color: inherit;
  background: transparent;
}
.login-error button:hover { background: color-mix(in srgb, var(--danger) 10%, transparent); }
@media (max-width: 480px) {
  .login-glass { padding: 26px 23px 21px; border-radius: 17px; }
  h1 { font-size: 21px; }
  input { font-size: 16px; }
  .graph-hint { font-size: 11px; }
}
@media (prefers-reduced-motion: reduce) {
  .impact-landing, .impact-landing::before, .impact-landing * { transition: none; }
  .login-glass::before { animation: none; --card-my: -150px; }
  button[type="submit"]:enabled:active { transform: none; }
}
</style>

