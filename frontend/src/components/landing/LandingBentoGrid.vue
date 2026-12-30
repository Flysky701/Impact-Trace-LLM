<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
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

const levels = [
  { label: '全仓模块', icon: 'repo', path: 'frontend → backend → database' },
  { label: '子域结构', icon: 'folder', path: 'backend / app / code_graph' },
  { label: '文件源码', icon: 'file-code', path: 'backend / app / code_graph.py : L598' },
] as const
const tests = [
  { label: '后端', value: '94.8%' },
  { label: '前端', value: '95.4%' },
]
const id = useId()
const activeLevel = ref(0)
const hovering = ref(false)
const focused = ref(false)
const reducedMotion = ref(true)
let motionQuery: MediaQueryList | undefined

function syncMotion() {
  reducedMotion.value = motionQuery?.matches ?? false
}

onMounted(() => {
  motionQuery = window.matchMedia?.('(prefers-reduced-motion: reduce)')
  motionQuery?.addEventListener('change', syncMotion)
  syncMotion()
})
onBeforeUnmount(() => motionQuery?.removeEventListener('change', syncMotion))

watch([reducedMotion, hovering, focused], ([reduce, hover, focus], _, onCleanup) => {
  if (reduce || hover || focus) return
  const timer = window.setInterval(() => {
    activeLevel.value = (activeLevel.value + 1) % levels.length
  }, 2400)
  onCleanup(() => window.clearInterval(timer))
})
</script>

<template>
  <main class="landing-bento" :data-theme="theme">
    <div class="bento-grid">
      <section class="tile brand">
        <svg class="layers-art" viewBox="0 0 340 300" aria-hidden="true">
          <defs>
            <linearGradient :id="id + '-glass'" x1="0" y1="0" x2="0.8" y2="1">
              <stop stop-color="#79e1ff" />
              <stop offset=".48" stop-color="#448cff" />
              <stop offset="1" stop-color="#484bdf" />
            </linearGradient>
            <path :id="id + '-plane'" d="M160 39Q170 34 180 39L284 91Q298 98 284 105L180 157Q170 162 160 157L56 105Q42 98 56 91Z" />
          </defs>
          <g class="guides" fill="none">
            <path d="M-20 65 355 252M-20 161 355 348M-20 113 355 300M360 65-15 252M360 161-15 348M360 113-15 300" />
            <path stroke-dasharray="3 5" d="M49 48V240M291 48V240M170 10V286" />
          </g>
          <g v-for="i in [2, 1, 0]" :key="i" :transform="'translate(0 ' + i * 48 + ')'"
            class="plane" :class="{ lit: activeLevel === i }">
            <path class="rim" d="M49 98v6q0 4 7 7l104 52q10 5 20 0l104-52q7-3 7-7v-6l-121 60Z" />
            <use :href="'#' + id + '-plane'" class="glass" :fill="'url(#' + id + '-glass)'" />
            <path class="mesh" fill="none" d="M78 80 206 144M110 64 238 128M142 48 270 112M262 80 134 144M230 64 102 128M198 48 70 112" />
            <g v-if="i === 0" class="nodes" stroke-width="2.5">
              <path d="M105 99 133 85 205 121 236 106M135 128 201 95 168 78" fill="none" />
              <ellipse cx="105" cy="99" rx="7" ry="4.5" />
              <ellipse cx="168" cy="78" rx="7" ry="4.5" />
              <ellipse cx="236" cy="106" rx="7" ry="4.5" />
              <ellipse cx="135" cy="128" rx="7" ry="4.5" />
              <path d="m169 93 20 10-20 10-20-10Z" />
            </g>
          </g>
        </svg>
        <div class="brand-copy">
          <span class="eyebrow"><i class="pulse"></i>全仓拓扑与影响追踪引擎</span>
          <h1>ImpactTrace</h1>
          <p>从代码图谱到变更影响，一屏洞察全景</p>
          <div class="levels" role="group" aria-label="预览图谱层级"
            @mouseenter="hovering = true" @mouseleave="hovering = false"
            @focusin="focused = true" @focusout="focused = false">
            <template v-for="(level, i) in levels" :key="level.label">
              <UiIcon v-if="i" name="chevron-right" :size="13" />
              <button type="button" :aria-pressed="activeLevel === i"
                @mouseenter="activeLevel = i" @focus="activeLevel = i" @click="activeLevel = i">
                <code>L{{ i + 1 }}</code> {{ level.label }}
              </button>
            </template>
          </div>
          <div class="trace" :key="activeLevel">
            <UiIcon :name="levels[activeLevel].icon" :size="14" />
            <code>{{ levels[activeLevel].path }}</code>
          </div>
        </div>
      </section>

      <section class="tile login">
        <form @submit.prevent="emit('submit')">
          <span class="app-mark"><UiIcon name="layers" :size="31" :stroke-width="1.8" /></span>
          <h2>登录代码审阅工作台</h2>
          <label>用户名
            <input name="username" autocomplete="username" required maxlength="80" :value="username"
              @input="emit('update:username', ($event.target as HTMLInputElement).value)" />
          </label>
          <label>密码
            <input name="password" type="password" autocomplete="current-password" required maxlength="256" :value="password"
              @input="emit('update:password', ($event.target as HTMLInputElement).value)" />
          </label>
          <div v-if="error" class="login-error" role="alert">
            <UiIcon name="alert" />
            <span>{{ error }}</span>
            <button type="button" aria-label="关闭提示" @click="emit('clearError')"><UiIcon name="close" /></button>
          </div>
          <button type="submit" :disabled="loading" :aria-busy="props.loading">{{ loading ? '登录中…' : '登录' }}</button>
          <p class="access-note"><UiIcon name="shield-check" />按角色权限访问代码仓库</p>
        </form>
      </section>

      <section class="tile flow">
        <h2><UiIcon name="workflow" :size="19" />前后流程图 Diff</h2>
        <svg class="diagram" viewBox="0 0 338 114" role="img" aria-label="从入口进入修改后的校验节点，删除跳过分支，新增检查分支">
          <g fill="none" stroke-width="1.6" stroke-linecap="round">
            <path class="edge" d="M62 57H105" />
            <path class="removed" d="M195 57H206Q218 57 218 45V33Q218 21 230 21H249" />
            <path class="added" d="M195 57H206Q218 57 218 69V81Q218 93 230 93H249" />
            <path class="signal" pathLength="100" d="M62 57H206Q218 57 218 69V81Q218 93 230 93H249" />
          </g>
          <rect class="entry" x="2" y="40" width="60" height="34" rx="17" />
          <text x="32" y="57">入口</text>
          <g class="changed">
            <rect x="105" y="39" width="90" height="36" rx="9" />
            <text x="150" y="57">validate()</text>
          </g>
          <g class="deleted">
            <rect x="249" y="4" width="87" height="34" rx="9" />
            <path d="M261 21h9" />
            <text x="300" y="21">skip()</text>
          </g>
          <g class="inserted">
            <rect x="249" y="76" width="87" height="34" rx="9" />
            <path d="M260 93h9m-4.5-4.5v9" />
            <text x="300" y="93">check()</text>
          </g>
        </svg>
        <div class="legend">
          <span>标红修改</span><span>删除虚线</span><span>新增分支</span>
        </div>
      </section>

      <section class="tile coverage">
        <h2><UiIcon name="git-commit" :size="20" />变更覆盖追踪</h2>
        <div class="gauge">
          <svg viewBox="0 0 128 128" fill="none" stroke-width="9" aria-hidden="true">
            <defs>
              <linearGradient :id="id + '-arc'" x1="0" y1="0" x2="1" y2="0.75">
                <stop stop-color="#2ad4d6" />
                <stop offset=".55" stop-color="#3493ff" />
                <stop offset="1" stop-color="#6057ff" />
              </linearGradient>
            </defs>
            <circle cx="64" cy="64" r="54" stroke="var(--track)" />
            <circle class="arc" cx="64" cy="64" r="54" transform="rotate(-90 64 64)" :stroke="'url(#' + id + '-arc)'"
              pathLength="100" stroke-dasharray="100" stroke-dashoffset="16.7" stroke-linecap="round" />
          </svg>
          <strong>83.3<span>%</span></strong>
        </div>
        <p>变更行覆盖 · <code>L598</code> 精准定位</p>
      </section>

      <section class="tile metrics" aria-label="工程指标">
        <div>
          <h2>
            <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
              <circle cx="10" cy="4" r="2.5" /><circle cx="4" cy="16" r="2.5" /><circle cx="16" cy="16" r="2.5" />
              <path d="M10 6.5V10M4 13.5V10H16V13.5" stroke-linejoin="round" />
            </svg>
            双语言解析
          </h2>
          <div class="chips languages"><code>Python AST</code> + <code>Kotlin Tree-sitter</code></div>
        </div>
        <div>
          <h2><UiIcon name="git-pull-request" :size="18" />工程测试覆盖率</h2>
          <div class="test-bars">
            <div v-for="test in tests" :key="test.label">
              {{ test.label }} <code>{{ test.value }}</code>
              <span><i :style="{ width: test.value }"></i></span>
            </div>
          </div>
        </div>
        <div>
          <h2><UiIcon name="shield-check" :size="18" />权限隔离体系 <small>双层 RBAC</small></h2>
          <div class="chips roles"><code>Admin</code><code>Student</code><code>Teacher</code></div>
        </div>
      </section>
    </div>
  </main>
</template>

<style scoped>
.landing-bento[data-theme="dark"] {
  color-scheme: dark;
  --canvas: #050507;
  --paper: #0D0E12;
  --line: #22242D;
  --inset: #15171e;
  --track: #242834;
  --ink: #f5f6fa;
  --copy: #c0c5d2;
  --hint: #9da6ba;
  --blue: #7db4ff;
  --violet: #baa3ff;
  --green: #49dbad;
  --red: #ff828d;
  --shadow: inset 0 1px #ffffff0c, 0 8px 24px #0003;
  --frame: linear-gradient(140deg, #515b75, #899ac6 20%, #30374a 48%, #252838 74%, #525e7d);
  --glow: #2d62ff20;
  --shine: #ffffff08;
  --glass: .19;
}
.landing-bento[data-theme="light"] {
  color-scheme: light;
  --canvas: #EEF2F7;
  --paper: #FFFFFF;
  --line: #364b701f;
  --inset: #f6f8fc;
  --track: #e8edf5;
  --ink: #111827;
  --copy: #3c4961;
  --hint: #5c6981;
  --blue: #215ed7;
  --violet: #7243c1;
  --green: #05795c;
  --red: #c33148;
  --shadow: 0 1px 2px #17264608, 0 5px 12px #17264606, 0 14px 32px #17264608;
  --frame: linear-gradient(140deg, #cdd9ef, #85aaff 22%, #dae2f0 46%, #cbd6ea 76%, #92b5ff);
  --glow: #2c6df41a;
  --shine: #b4d2ff20;
  --glass: .28;
}
.landing-bento {
  --ease: cubic-bezier(0.22, 1, 0.36, 1);
  --tint: color-mix(in srgb, var(--blue) 10%, var(--paper));
  --hairline: color-mix(in srgb, var(--hint) 30%, transparent);
  container-type: inline-size;
  display: grid;
  place-items: center;
  min-height: calc(100dvh - var(--auth-topbar-h, 52px));
  padding: 20px clamp(12px, 2.3vw, 36px);
  background: var(--canvas);
  color: var(--ink);
  font: 14px/1.5 "Inter", "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  font-variant-numeric: tabular-nums;
}
.landing-bento, .landing-bento * { box-sizing: border-box; }
h1, h2, p { margin: 0; }
code, .gauge strong, .diagram text { font-family: var(--mono, ui-monospace, Consolas, monospace); }
button, input { font: inherit; color: inherit; }
button { cursor: pointer; padding: 0; border: 0; background: none; }
button:focus-visible { outline: 2px solid var(--blue); outline-offset: 3px; }
.bento-grid {
  display: grid;
  width: 100%;
  max-width: 1220px;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  grid-template-rows: minmax(clamp(296px, 37dvh, 348px), auto) minmax(clamp(236px, 30dvh, 282px), auto)
    minmax(clamp(124px, 15dvh, 144px), auto);
  gap: 16px;
}
.tile {
  min-width: 0;
  position: relative;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 18px;
  background: var(--paper);
  box-shadow: var(--shadow);
  animation: arrive .64s var(--ease) var(--delay, 0ms) backwards;
  transition: transform .35s var(--ease), border-color .3s, box-shadow .3s;
}
.brand { grid-column: span 7; container: brand / inline-size; display: flex; align-items: center; }
.login { grid-column: span 5; grid-row: span 2; --delay: 65ms; }
.flow { grid-column: span 4; --delay: 130ms; }
.coverage { grid-column: span 3; --delay: 195ms; }
.metrics { grid-column: 1 / -1; --delay: 260ms; }
@media (hover: hover) {
  .tile:hover {
    transform: translateY(-2px);
    border-color: color-mix(in srgb, var(--blue) 36%, var(--line));
    box-shadow: var(--shadow), 0 9px 28px var(--glow);
  }
  .tile::after {
    content: "";
    pointer-events: none;
    position: absolute;
    inset: 0;
    background: linear-gradient(110deg, transparent 35%, var(--shine), transparent 65%);
    transform: translateX(-100%);
  }
  .tile:hover::after { animation: sweep .95s ease-out forwards; }
}
@keyframes arrive {
  from { opacity: 0; transform: translateY(14px) scale(.98); }
  to { opacity: 1; transform: none; }
}
@keyframes sweep { to { transform: translateX(100%); } }

/* 图谱层级 */
.layers-art {
  position: absolute;
  right: -1%;
  top: 50%;
  transform: translateY(-50%);
  width: 48%;
  pointer-events: none;
  background: radial-gradient(ellipse closest-side, var(--glow), transparent);
}
.guides { stroke: var(--blue); opacity: .22; mask-image: radial-gradient(ellipse, black 40%, transparent 72%); }
.plane { color: var(--blue); }
.glass, .rim, .nodes { transition: opacity .65s, fill-opacity .65s, stroke .65s, filter .65s; }
.glass { fill-opacity: var(--glass); stroke: currentColor; stroke-opacity: .66; }
.rim { fill: #3864ea; opacity: .36; }
.mesh { stroke: currentColor; opacity: .25; }
.nodes { fill: var(--tint); stroke: currentColor; }
.lit .glass { fill-opacity: .95; stroke: #9adaff; filter: drop-shadow(0 8px 12px #2d6afa52); }
.lit .rim { opacity: 1; }
.lit .mesh { stroke: white; }
.lit .nodes { fill: white; stroke: white; filter: drop-shadow(0 2px 3px #155ac988); }
.brand-copy { position: relative; padding: 24px 5.4cqi; }
.eyebrow, .levels, .levels button, .trace, .access-note, h2, .legend, .legend span, .chips {
  display: flex;
  align-items: center;
}
.eyebrow {
  width: fit-content;
  gap: 9px;
  padding: 5px 12px;
  border: 1px solid var(--line);
  border-radius: 99px;
  color: var(--copy);
  background: var(--inset);
  font-size: 12px;
  font-weight: 550;
}
.pulse, .levels button[aria-pressed="true"]::before {
  content: "";
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
  animation: pulse 2.4s ease-out infinite;
}
.pulse { color: #13bf8d; }
@keyframes pulse {
  from { box-shadow: 0 0 0 0 color-mix(in srgb, currentColor 42%, transparent); }
  65%, to { box-shadow: 0 0 0 6px transparent; }
}
h1 {
  margin: 12px 0 5px -.045em;
  font-size: clamp(42px, 10cqi, 72px);
  font-weight: 700;
  line-height: 1.05;
  letter-spacing: -.063em;
}
.brand p { font-size: clamp(15px, 2.6cqi, 18px); color: var(--copy); }
.levels {
  width: fit-content;
  gap: clamp(2px, 1cqi, 8px);
  margin-top: clamp(20px, 3.2dvh, 32px);
  color: var(--hint);
}
.levels button {
  justify-content: center;
  gap: 6px;
  min-width: 8.4em;
  height: 34px;
  font-size: clamp(12px, 1.9cqi, 13px);
  font-weight: 600;
  border-radius: 9px;
  border: 1px solid var(--line);
  color: var(--copy);
  transition: color .3s, background .3s, border-color .3s;
}
.levels button:hover { background: var(--inset); }
.levels button[aria-pressed="true"] {
  background: var(--tint);
  border-color: color-mix(in srgb, var(--blue) 32%, transparent);
  color: var(--blue);
}
.trace { margin-top: 12px; gap: 7px; color: var(--hint); font-size: 12px; animation: reveal .45s var(--ease); }
@keyframes reveal { from { opacity: .3; transform: translateY(3px); } }

/* 登录 */
.login {
  display: grid;
  place-items: center;
  padding: 28px clamp(32px, 4vw, 60px);
  border-color: transparent;
  background: radial-gradient(ellipse 85% 55% at 50% -15%, var(--glow), transparent) padding-box,
    linear-gradient(var(--paper), var(--paper)) padding-box, var(--frame) border-box;
  box-shadow: var(--shadow), 0 10px 36px var(--glow);
}
form { width: min(100%, 380px); min-width: 0; }
.app-mark {
  display: grid;
  place-items: center;
  margin: 0 auto;
  width: 54px;
  height: 54px;
  border-radius: 15px;
  background: linear-gradient(145deg, #49adff, #2d71f6 50%, #5747dc);
  box-shadow: inset 0 1px 2px #ffffff80, inset 0 -2px 4px #102a8b40, 0 6px 16px #2866ee33;
  color: white;
}
.login h2 {
  justify-content: center;
  margin: 16px 0 clamp(24px, 3.6dvh, 36px);
  font-size: clamp(22px, 2vw, 26px);
  letter-spacing: -.035em;
}
label {
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: 14px;
  font-weight: 550;
  color: var(--copy);
}
label + label { margin-top: 20px; }
input {
  width: 100%;
  min-width: 0;
  height: 48px;
  padding: 0 14px;
  color: var(--ink);
  font-size: 16px;
  font-weight: 400;
  background: var(--inset);
  border: 1px solid var(--hairline);
  border-radius: 11px;
  transition: border-color .2s, box-shadow .2s;
}
input:focus {
  outline: none;
  border-color: var(--blue);
  box-shadow: 0 0 0 4px color-mix(in srgb, var(--blue) 18%, transparent);
}
.login-error {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
  padding: 6px 8px 6px 12px;
  border-radius: 9px;
  background: color-mix(in srgb, var(--red) 10%, var(--paper));
  color: var(--red);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.login-error button { margin-left: auto; padding: 4px 6px; border-radius: 5px; }
.login-error button:hover { background: color-mix(in srgb, currentColor 12%, transparent); }
button[type="submit"] {
  margin-top: 26px;
  width: 100%;
  height: 48px;
  border-radius: 11px;
  background: linear-gradient(110deg, #1368eb, #4549e6);
  color: white;
  box-shadow: inset 0 1px #ffffff40, 0 4px 12px #235ffd29;
  font-size: 16px;
  font-weight: 600;
  transition: filter .2s, opacity .2s;
}
button[type="submit"]:enabled:hover { filter: brightness(1.09); }
button[type="submit"]:disabled { opacity: .7; cursor: wait; }
.access-note { justify-content: center; gap: 6px; margin-top: 22px; color: var(--hint); font-size: 12px; }

/* 变更预览 */
.flow, .coverage {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  align-items: center;
  padding: 20px clamp(18px, 2cqi, 26px);
}
h2 { align-self: flex-start; gap: 9px; font-size: 16px; font-weight: 650; }
h2 svg { color: var(--blue); }
.diagram { width: 100%; max-width: 368px; }
.diagram text {
  text-anchor: middle;
  dominant-baseline: central;
  fill: currentColor;
  font-size: 13px;
  font-weight: 600;
}
.entry { fill: var(--inset); stroke: var(--hairline); }
.edge { stroke: var(--hint); }
.changed, .deleted { color: var(--red); }
.removed, .deleted rect { stroke: var(--red); stroke-dasharray: 4 5; }
.deleted, .removed { opacity: .8; }
.added, .inserted { color: var(--green); }
.added { stroke: currentColor; opacity: .68; }
.diagram g rect {
  fill: color-mix(in srgb, currentColor 10%, var(--paper));
  stroke: currentColor;
  stroke-opacity: .65;
}
.deleted path, .inserted path { stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; }
.signal { stroke: var(--green); stroke-width: 3; stroke-dasharray: 8 100; animation: route 4s ease-in-out infinite; }
.changed { animation: modify 4s ease infinite; }
.inserted { animation: highlight 4s ease infinite; }
@keyframes route {
  0%, 22% { stroke-dashoffset: 8; }
  64%, 100% { stroke-dashoffset: -100; }
}
@keyframes modify {
  0%, 50%, 100% { opacity: .82; }
  18%, 35% { opacity: 1; filter: drop-shadow(0 0 4px #fa476333); }
}
@keyframes highlight {
  0%, 44%, 100% { opacity: .72; }
  62%, 85% { opacity: 1; filter: drop-shadow(0 0 4px #2fdfa74d); }
}
.legend, .coverage p { color: var(--copy); font-size: 13px; line-height: 20px; }
.legend { width: 100%; justify-content: space-around; }
.legend span { gap: 6px; }
.legend span::before { content: ""; width: 7px; height: 7px; border-radius: 2px; background: var(--red); }
.legend span:nth-child(2)::before { width: 14px; height: 0; background: none; border-top: 2px dashed var(--red); }
.legend span:last-child::before { background: var(--green); }
.gauge {
  display: grid;
  place-items: center;
  width: clamp(134px, 17.6dvh, 158px);
  aspect-ratio: 1;
}
.gauge svg, .gauge strong { grid-area: 1 / 1; }
.gauge svg { width: 100%; }
.arc { filter: drop-shadow(0 2px 4px #377ffc3d); animation: draw 1.4s var(--ease) .35s backwards; }
@keyframes draw { from { stroke-dashoffset: 100; } }
.gauge strong { font-size: clamp(26px, 3.4dvh, 31px); letter-spacing: -.06em; }
.gauge strong span { margin-left: 2px; font-size: .64em; }
.coverage code { padding: 2px 5px; border-radius: 5px; background: var(--tint); color: var(--blue); font-weight: 600; }

/* 工程指标 */
.metrics { display: grid; align-items: center; grid-template-columns: repeat(3, minmax(0, 1fr)); padding-block: 22px; }
.metrics > div { display: grid; gap: 13px; padding-inline: clamp(20px, 3cqi, 42px); }
.metrics > div + div { border-left: 1px solid var(--line); }
.metrics h2 { font-size: 15px; }
.metrics h2 small { color: var(--hint); font-size: 12px; font-weight: 500; }
.metrics > div:nth-child(2) svg { color: var(--green); }
.metrics > div:last-child svg { color: var(--violet); }
.chips { gap: 9px; flex-wrap: wrap; color: var(--hint); font-size: 13px; }
.chips code {
  display: inline-flex;
  align-items: center;
  padding: 5px 11px;
  border-radius: 9px;
  border: 1px solid var(--line);
  color: var(--copy);
  background: var(--inset);
  font-weight: 550;
}
.languages code { color: var(--blue); }
.languages code:last-child { color: var(--violet); }
.languages code {
  background: color-mix(in srgb, currentColor 8%, var(--paper));
  border-color: color-mix(in srgb, currentColor 15%, transparent);
}
.roles code::before { content: ""; margin-right: 7px; width: 6px; height: 6px; border-radius: 50%; background: var(--blue); }
.roles code:nth-child(2)::before { background: var(--green); }
.roles code:last-child::before { background: var(--violet); }
.test-bars { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; font-size: 13px; color: var(--copy); }
.test-bars code { float: right; font-size: 14px; font-weight: 650; color: var(--ink); }
.test-bars span, .test-bars i { display: block; height: 4px; border-radius: 4px; }
.test-bars span { margin-top: 8px; background: var(--track); }
.test-bars i { background: #3586ff; transform-origin: left; animation: fill-bar 1.2s var(--ease) .44s backwards; }
.test-bars > div + div i { background: #16bb9b; }
@keyframes fill-bar { from { transform: scaleX(0); } }

@container (max-width: 1100px) {
  .metrics > div { padding-inline: 20px; }
  .chips { gap: 6px; font-size: 12px; }
  .chips code { padding-inline: 8px; }
}
@container (max-width: 980px) {
  .bento-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: auto repeat(2, minmax(252px, auto)) auto; gap: 14px; }
  .brand { grid-column: 1 / -1; min-height: 302px; }
  .login, .flow, .coverage { grid-column: span 1; }
  .login { padding: 26px; align-items: start; }
  .layers-art { max-width: 360px; right: 1%; }
  .metrics { grid-template-columns: 1fr; padding: 0 24px; }
  .metrics > div { grid-template-columns: 1fr 1.2fr; align-items: center; padding: 17px 0; }
  .metrics > div + div { border-left: 0; border-top: 1px solid var(--line); }
  .metrics h2 { align-self: center; }
  .chips { justify-content: flex-end; }
}
@container (max-width: 660px) {
  .bento-grid { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto; }
  .brand { min-height: 0; }
  .login { grid-row: auto; padding: 30px 22px; }
  .flow, .coverage { min-height: 244px; }
  .metrics { padding: 0 20px; }
  .metrics > div { grid-template-columns: 1fr; padding: 20px 0; }
  .chips { justify-content: flex-start; }
}
@container brand (max-width: 620px) {
  .brand-copy { width: 100%; }
  .layers-art { width: 42%; right: -3%; top: 38%; }
  .levels { margin-top: 24px; }
}
@container brand (max-width: 500px) {
  .layers-art { width: 34%; top: 23%; }
  .levels { display: grid; grid-template-columns: 1fr auto 1fr auto 1fr; width: 100%; gap: 2px; }
  .levels button { min-width: 0; gap: 4px; height: 38px; }
  .levels button[aria-pressed="true"]::before { display: none; }
  .brand p { font-size: 14px; }
  .trace { font-size: 11px; }
}
@container brand (max-width: 350px) {
  .layers-art { top: 18%; right: -6%; }
  h1 { font-size: 12cqi; }
  .brand p { font-size: 13px; }
  .eyebrow { font-size: 11px; }
}
@media (prefers-reduced-motion: reduce) {
  .landing-bento *, .landing-bento *::before, .landing-bento *::after {
    animation: none !important;
    transition: none !important;
  }
  .tile:hover { transform: none; }
  .tile::after, .signal { display: none; }
}
</style>
