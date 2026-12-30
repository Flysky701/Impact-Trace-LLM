<script setup lang="ts">
import { computed, onUnmounted, ref, useId } from 'vue'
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

function onUsernameInput(event: Event) {
  emit('update:username', (event.target as HTMLInputElement).value)
}

function onPasswordInput(event: Event) {
  emit('update:password', (event.target as HTMLInputElement).value)
}

function useMediaQuery(query: string) {
  const media = typeof window !== 'undefined' ? window.matchMedia?.(query) : undefined
  const matches = ref(media?.matches ?? false)
  const update = (event: MediaQueryListEvent) => { matches.value = event.matches }
  media?.addEventListener?.('change', update)
  onUnmounted(() => media?.removeEventListener?.('change', update))
  return matches
}

const reducedMotion = useMediaQuery('(prefers-reduced-motion: reduce)')
const compact = useMediaQuery('(max-width: 600px)')
const graphId = useId()
const source = {
  id: 'update', title: 'Table.update', meta: 'pkg/table.py · L14-L21',
  badge: '直接改动', badgeWidth: 70,
  detail: 'Table.update 在第 14 至 21 行调整了按文档 ID 更新记录的逻辑。',
} as const

const branches = [
  {
    id: 'upsert', title: 'Table.upsert', meta: 'pkg/table.py · 调用链扩散',
    badge: '受影响调用方', badgeWidth: 96, icon: 'git-branch',
    detail: 'Table.upsert 调用了 Table.update，自身也有改动，需一并审阅。',
    path: 'M240 144 C314 144 310 52 390 52', compactPath: 'M70 54 C32 78 32 148 70 148',
    duration: '3.2s', begin: '-1.1s',
  },
  {
    id: 'filter', title: 'doc_ids 过滤分支', meta: 'if doc_id not in self.rows',
    badge: '新增路径', badgeWidth: 70, icon: 'workflow',
    detail: '新增过滤分支，单独处理不在 self.rows 中的文档 ID。',
    path: 'M240 144 C290 144 340 144 390 144', compactPath: 'M70 54 C10 54 10 240 70 240',
    duration: '3.6s', begin: '-2.5s',
  },
  {
    id: 'coverage', title: 'test_update_ids_mixed', meta: 'tests/test_table.py · 覆盖校验',
    badge: '覆盖率 83.3%', badgeWidth: 96, icon: 'shield-check',
    detail: '混合 ID 测试的分支覆盖率为 83.3%，仍有执行路径需要补测。',
    path: 'M240 144 C314 144 310 236 390 236', compactPath: 'M70 54 C-6 14 -9 332 70 332',
    duration: '4s', begin: '-0.6s',
  },
] as const

const nodes = [source, ...branches]
type NodeId = typeof nodes[number]['id']
const hovered = ref<NodeId | null>(null)
const focused = ref<NodeId | null>(null)
const active = computed(() => hovered.value ?? focused.value)
const description = computed(() => nodes.find(node => node.id === active.value)?.detail
  ?? `${compact.value ? '轻触' : '悬停'}任意节点追踪影响路径 · 1 处直接改动 → 3 条下游链路`)

function nodePosition(index: number) {
  if (compact.value) return `translate(70 ${index === 0 ? 14 : 16 + index * 92})`
  return index === 0 ? 'translate(20 98)' : `translate(390 ${12 + (index - 1) * 92})`
}

function focusNode(id: NodeId) {
  hovered.value = null
  focused.value = id
}

function moveLight(event: PointerEvent) {
  if (reducedMotion.value || event.pointerType === 'touch') return
  const card = event.currentTarget as HTMLElement
  const bounds = card.getBoundingClientRect()
  card.style.setProperty('--mx', `${event.clientX - bounds.left}px`)
  card.style.setProperty('--my', `${event.clientY - bounds.top}px`)
  card.style.setProperty('--glow-opacity', '1')
}

function hideLight(event: PointerEvent) {
  const card = event.currentTarget as HTMLElement
  card.style.setProperty('--glow-opacity', '0')
}
</script>

<template>
  <main class="landing-hero" :data-theme="theme">
    <div class="hero-grid">
      <header class="hero-copy">
        <div class="eyebrow reveal">
          <span class="status-dot" aria-hidden="true"></span>
          <UiIcon name="sparkles" :size="13" />
          代码知识图谱 · LLM 变更影响平台
        </div>
        <h1 class="reveal">看清每一次代码改动<span>影响去向何方</span></h1>
        <p class="intro reveal">将提交差异映射到架构拓扑与执行流程，找出受影响的调用方和需要补测的分支。</p>
      </header>

      <section class="login-card reveal" @pointermove="moveLight" @pointerleave="hideLight">
        <div v-if="error" class="login-error" role="alert">
          <UiIcon name="alert" :size="15" />
          <span>{{ error }}</span>
          <button type="button" aria-label="关闭提示" @click="emit('clearError')">
            <UiIcon name="close" :size="14" />
          </button>
        </div>
        <div class="entry-brand">
          <svg viewBox="0 0 32 32" width="32" height="32" fill="none" aria-hidden="true">
            <path d="M8 16c8 0 7-8 14-8M8 16h14M8 16c8 0 7 8 14 8" stroke="currentColor" stroke-width="1.6" />
            <g fill="currentColor">
              <circle cx="8" cy="16" r="2.8" />
              <circle cx="23" cy="8" r="2.2" />
              <circle cx="23" cy="16" r="2.2" />
              <circle cx="23" cy="24" r="2.2" />
            </g>
          </svg>
          <span><strong>ImpactTrace</strong> · 工作台入口</span>
        </div>
        <h2>登录代码审阅工作台</h2>
        <p class="login-note">登录后即可查看仓库、变更记录与审阅任务。</p>
        <form @submit.prevent="emit('submit')">
          <label>用户名<input name="username" autocomplete="username" required maxlength="80"
            :value="username" @input="onUsernameInput" placeholder="输入工作台用户名" /></label>
          <label>密码<input name="password" type="password" autocomplete="current-password" required maxlength="256"
            :value="password" @input="onPasswordInput" placeholder="输入登录密码" /></label>
          <button type="submit" :disabled="loading" :aria-busy="props.loading">
            {{ loading ? '登录中…' : '登录' }}
            <span v-if="loading" class="spinner" aria-hidden="true"></span>
            <UiIcon v-else name="arrow-right" :size="16" aria-hidden="true" />
          </button>
        </form>
        <p class="access-note"><UiIcon name="users" :size="13" />支持开发者、审核者与管理员分级权限</p>
      </section>

      <section class="impact-story" aria-label="代码变更影响示例">
        <div class="preview reveal">
          <div class="preview-bar">
            <span class="preview-title">
              <UiIcon name="file-code" :size="15" /><code>pkg/table.py</code> · 实时影响链路预览
            </span>
            <code class="branch-name"><UiIcon name="git-branch" :size="12" />main ← feat/doc-ids</code>
          </div>
          <svg class="impact-map" :viewBox="compact ? '0 0 352 386' : '0 0 680 288'"
            role="group" aria-label="从 Table.update 出发的三条影响路径">
            <defs>
              <path v-for="branch in branches" :key="branch.id" :id="`${graphId}-${branch.id}`"
                :d="compact ? branch.compactPath : branch.path" />
              <linearGradient :id="`${graphId}-dual`" x1="0" y1="0" x2="1" y2="0.25">
                <stop offset="25%" stop-color="var(--amber)" />
                <stop offset="85%" stop-color="var(--red)" />
              </linearGradient>
            </defs>
            <g v-for="branch in branches" :key="branch.id" class="route" :class="[branch.id, {
              lit: active === 'update' || active === branch.id,
              dim: active && active !== 'update' && active !== branch.id,
            }]" :style="{ '--period': branch.duration }" aria-hidden="true">
              <use class="rail" :href="`#${graphId}-${branch.id}`" />
              <use class="trail" :href="`#${graphId}-${branch.id}`" />
              <g v-if="!reducedMotion" class="signal">
                <circle r="9" fill-opacity=".14" />
                <circle r="5.5" fill-opacity=".3" />
                <circle r="3" stroke="var(--signal-core)" stroke-width="1.3" />
                <animateMotion :dur="branch.duration" :begin="branch.begin" repeatCount="indefinite">
                  <mpath :href="`#${graphId}-${branch.id}`" />
                </animateMotion>
              </g>
            </g>

            <g v-for="(node, index) in nodes" :key="node.id" class="impact-node"
              :class="[node.id, { lit: active === node.id || active === 'update' }]"
              :transform="nodePosition(index)" tabindex="0" role="group"
              :aria-label="`${node.title}，${node.badge}${node.id === 'upsert' ? '，自身也有改动' : ''}，${node.meta}`"
              @mouseenter="hovered = node.id" @mouseleave="hovered = null"
              @focus="focusNode(node.id)" @blur="focused = null">
              <rect class="node-body" rx="12" :width="!compact && index === 0 ? 220 : 270"
                :height="!compact && index === 0 ? 92 : 80"
                :stroke="node.id === 'upsert' ? `url(#${graphId}-dual)` : 'currentColor'" />
              <g :transform="!compact && index === 0 ? 'translate(220 46)' : 'translate(0 40)'">
                <circle class="port-halo" r="9" />
                <circle class="port" r="4" />
              </g>
              <g :transform="!compact && index === 0 ? 'translate(0 6)' : undefined">
                <g v-if="node.id === 'update'" transform="translate(23 17)">
                  <circle class="pulse" r="12" />
                  <circle r="8" fill-opacity=".2" />
                  <circle r="4.5" />
                </g>
                <UiIcon v-else :name="node.icon" :size="18" x="14" y="8" />
                <text class="node-title" x="41" y="23">{{ node.title }}</text>
                <text class="node-meta" x="15" y="43">{{ node.meta }}</text>
                <g class="node-badge" transform="translate(15 51)">
                  <rect :width="node.badgeWidth" height="21" rx="6" />
                  <text :x="node.badgeWidth / 2" y="15">{{ node.badge }}</text>
                </g>
                <g v-if="node.id === 'upsert'" class="node-badge update" transform="translate(119 51)">
                  <rect width="96" height="21" rx="6" />
                  <text x="48" y="15">自身也有改动</text>
                </g>
                <svg v-if="node.id === 'coverage'" x="123" y="59" width="131" height="5" aria-hidden="true">
                  <rect width="100%" height="5" rx="2.5" fill-opacity=".16" />
                  <rect width="83.3%" height="5" rx="2.5" />
                </svg>
              </g>
            </g>
          </svg>
          <div class="impact-note" role="status">
            <UiIcon name="git-commit" :size="16" />
            <span>{{ description }}</span>
          </div>
        </div>
        <div class="capabilities reveal">
          <span><UiIcon name="layers" :size="14" />三层架构拓扑</span>
          <span><UiIcon name="diff" :size="14" />前后流程图 Diff</span>
          <span><UiIcon name="shield-check" :size="14" />覆盖率与双角色审阅</span>
        </div>
      </section>
    </div>
  </main>
</template>

<style scoped>
.landing-hero, .landing-hero * { box-sizing: border-box; }
.landing-hero {
  --code-font: ui-monospace, 'SFMono-Regular', Consolas, 'Liberation Mono', 'PingFang SC', 'Microsoft YaHei', monospace;
  position: relative;
  isolation: isolate;
  display: flex;
  flex: 1;
  min-height: calc(100dvh - var(--auth-topbar-h, 52px));
  min-width: 0;
  width: 100%;
  padding: clamp(24px, 5dvh, 64px) clamp(24px, 5vw, 76px);
  overflow-x: clip;
  color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, Inter, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  background: var(--sky);
  -webkit-font-smoothing: antialiased;
}

.landing-hero[data-theme="light"] {
  color-scheme: light;
  --sky: linear-gradient(155deg, #F5F7FB 0%, #F1F4FA 50%, #EEF2FA 100%);
  --aurora: radial-gradient(ellipse 65% 70% at 23% 3%, #3b82f617, transparent 82%),
    radial-gradient(ellipse 48% 60% at 58% 5%, #06b6d413, transparent 86%),
    radial-gradient(ellipse 48% 68% at 86% 25%, #6366f116, transparent 82%);
  --dots: #50658c2e;
  --ink: #10182c;
  --body: #43516a;
  --quiet: #5b6980;
  --blue: #345bd1;
  --headline: linear-gradient(105deg, #175fda 3%, #394fe2 53%, #6745ce);
  --hairline: #263d651c;
  --glass: rgba(255, 255, 255, 0.78);
  --rim: #6077a32b;
  --shine: #fff;
  --shadow: 0 30px 70px -22px #263b712e, 0 10px 24px -12px #344e8324,
    0 2px 4px #25356006, inset 0 0 0 1px #ffffffa6;
  --edge-glow: #658cff9c;
  --wash: #7da2ff14;
  --input: #ffffffdc;
  --input-line: #c9d2e1;
  --placeholder: #6d798e;
  --focus: #4266e5;
  --frost: #ffffff85;
  --panel: #ffffffa3;
  --map: #e9eff999;
  --node: #ffffff;
  --node-shadow: #233d741a;
  --signal-core: #fff;
  --red: #e24255;
  --amber: #da890b;
  --green: #0b9b6c;
  --cyan: #078bb5;
  --red-ink: #b82740;
  --amber-ink: #915209;
  --green-ink: #00744e;
  --cyan-ink: #00688f;
}

.landing-hero[data-theme="dark"] {
  color-scheme: dark;
  --sky: #050507;
  --aurora: radial-gradient(ellipse 62% 77% at 21% 2%, #3b82f622, transparent 83%),
    radial-gradient(ellipse 48% 62% at 57% 0%, #06b6d416, transparent 80%),
    radial-gradient(ellipse 44% 78% at 85% 19%, #6366f11c, transparent 86%);
  --dots: #c2d5ff27;
  --ink: #f4f7ff;
  --body: #bcc6d9;
  --quiet: #96a3ba;
  --blue: #90b9ff;
  --headline: linear-gradient(105deg, #bbdeff 2%, #6bdafa 47%, #8c93ff);
  --hairline: #e1edff1b;
  --glass: rgba(13, 14, 18, 0.78);
  --rim: rgba(255, 255, 255, 0.09);
  --shine: #ffffff57;
  --shadow: 0 38px 80px -18px #000b, 0 14px 36px -12px #0009, inset 0 1px 0 #ffffff06;
  --edge-glow: #a3caff94;
  --wash: #79abff0e;
  --input: #090b11b8;
  --input-line: #303541;
  --placeholder: #838da0;
  --focus: #739dff;
  --frost: #b4caff0b;
  --panel: #10131cc4;
  --map: #070b13a8;
  --node: #131924;
  --node-shadow: #0006;
  --signal-core: #e4f7ff;
  --red: #ff6777;
  --amber: #f5b64b;
  --green: #40d7a1;
  --cyan: #52cffe;
  --red-ink: #ff96a0;
  --amber-ink: #ffcb7a;
  --green-ink: #6de5bc;
  --cyan-ink: #8fdfff;
}

.landing-hero::before, .landing-hero::after {
  content: '';
  position: absolute;
  z-index: -1;
  inset: 0;
  pointer-events: none;
}
.landing-hero::before { background: var(--aurora); }
.landing-hero::after {
  background: radial-gradient(circle, var(--dots) .8px, transparent 1px) center / 22px 22px;
  mask-image: radial-gradient(ellipse 72% 74% at 48% 42%, #000 5%, transparent 90%);
}

.hero-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(0, 0.85fr);
  gap: 26px clamp(28px, 4vw, 56px);
  width: 100%;
  max-width: 1240px;
  margin: auto;
}
.hero-grid > * { min-width: 0; }
.hero-copy { align-self: end; }
.eyebrow, .capabilities span, .branch-name {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  border: 1px solid var(--hairline);
  background: var(--frost);
  border-radius: 999px;
  font-size: 12px;
}
.eyebrow {
  padding: 6px 13px;
  color: var(--blue);
  font-weight: 600;
  letter-spacing: .02em;
  backdrop-filter: blur(12px);
}
.status-dot {
  height: 6px;
  width: 6px;
  border-radius: 50%;
  background: currentColor;
  box-shadow: 0 0 0 4px color-mix(in srgb, currentColor 11%, transparent);
  margin-right: 3px;
  animation: breathe 3s ease-in-out infinite;
}
h1 {
  margin: 20px 0 0;
  font-size: clamp(2.1rem, 3.6vw, 3.35rem);
  font-weight: 700;
  letter-spacing: -0.03em;
  line-height: 1.12;
}
h1 span {
  display: block;
  width: fit-content;
  margin-top: .1em;
  background: var(--headline);
  background-clip: text;
  color: transparent;
}
.intro {
  margin: 16px 0 0;
  font-size: clamp(14px, 1.12vw, 16px);
  color: var(--body);
  line-height: 1.75;
  text-wrap: balance;
}
.impact-story { align-self: start; }
.preview {
  overflow: hidden;
  border-radius: 18px;
  border: 1px solid var(--rim);
  background: var(--panel);
  backdrop-filter: blur(14px);
  box-shadow: inset 0 1px var(--hairline), 0 16px 38px -18px var(--node-shadow), 0 2px 6px #14234906;
}
.preview-bar, .preview-title, .impact-note, .capabilities {
  display: flex;
  align-items: center;
  gap: 8px;
}
.preview-bar, .impact-note {
  padding: 9px 18px;
  font-size: 12px;
  color: var(--quiet);
}
.preview-bar {
  justify-content: space-between;
  flex-wrap: wrap;
  border-bottom: 1px solid var(--hairline);
}
.preview-bar code { font-family: var(--code-font); }
.preview-title code { font-size: 13px; color: var(--ink); font-weight: 600; }
.branch-name { font-size: 11.5px; padding: 2px 9px; gap: 5px; color: var(--body); }
.impact-note { border-top: 1px solid var(--hairline); min-height: 40px; }
.preview-title .ui-icon, .impact-note .ui-icon, .capabilities .ui-icon { color: var(--blue); }
.capabilities { margin-top: 18px; flex-wrap: wrap; gap: 10px; }
.capabilities span { padding: 5px 11px; color: var(--body); }

.impact-map {
  display: block;
  width: 100%;
  height: auto;
  background: radial-gradient(circle, var(--hairline) .7px, transparent .95px) center / 16px 16px,
    radial-gradient(ellipse at center, var(--wash), transparent 75%), var(--map);
  font-family: var(--code-font);
}
.update { color: var(--red); --badge-ink: var(--red-ink); }
.upsert { color: var(--amber); --badge-ink: var(--amber-ink); }
.filter { color: var(--green); --badge-ink: var(--green-ink); }
.coverage { color: var(--cyan); --badge-ink: var(--cyan-ink); }
.route {
  fill: none;
  stroke: currentColor;
  stroke-linecap: round;
  transition: opacity .22s ease, filter .22s ease;
}
.rail { opacity: .32; stroke-width: 1.7; }
.trail {
  stroke-width: 2;
  stroke-dasharray: 5 11;
  animation: flow var(--period) linear infinite;
}
.signal { fill: currentColor; stroke: none; filter: drop-shadow(0 0 4px currentColor); }
.route.dim { opacity: .22; }
.route.lit { filter: drop-shadow(0 0 4px currentColor); }
.lit .rail { stroke-width: 2.5; opacity: .72; }
.impact-node { fill: currentColor; cursor: pointer; outline: none; }
.node-body {
  fill: var(--node);
  stroke-opacity: .42;
  stroke-width: 1.2;
  filter: drop-shadow(0 3px 4px var(--node-shadow));
  transition: stroke-width .2s, stroke-opacity .2s, filter .2s;
}
.lit .node-body, .impact-node:focus-visible .node-body {
  stroke-width: 2;
  stroke-opacity: 1;
  filter: drop-shadow(0 0 7px color-mix(in srgb, currentColor 30%, transparent));
}
.impact-node:focus-visible .node-body { stroke-width: 3; }
.port { stroke: var(--node); stroke-width: 1.4; }
.pulse, .port-halo { opacity: .14; animation: halo 2.8s ease-in-out infinite; }
.port-halo { animation-duration: 3.6s; }
.filter .port-halo { animation-delay: -1s; }
.coverage .port-halo { animation-delay: -2s; }
.node-title { fill: var(--ink); font-size: 17px; font-weight: 700; }
.node-meta { fill: var(--quiet); font-size: 14px; }
.node-badge rect { fill-opacity: .1; stroke: currentColor; stroke-opacity: .22; }
.node-badge text {
  fill: var(--badge-ink);
  font: 600 12.5px -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  text-anchor: middle;
}

.login-card {
  --mx: 50%;
  --my: 0%;
  --glow-opacity: 0;
  position: relative;
  isolation: isolate;
  grid-column: 2;
  grid-row: 1 / 3;
  place-self: center;
  width: 100%;
  max-width: 448px;
  padding: clamp(26px, 3vw, 42px);
  border-radius: 22px;
  border: 1px solid var(--rim);
  background: linear-gradient(90deg, transparent, var(--shine) 45%, transparent) top center / 96% 1px no-repeat,
    var(--glass);
  backdrop-filter: blur(20px);
  box-shadow: var(--shadow);
}
.login-card::before, .login-card::after {
  content: '';
  position: absolute;
  pointer-events: none;
  border-radius: inherit;
  opacity: var(--glow-opacity);
  transition: opacity .28s ease;
}
.login-card::before {
  inset: -1px;
  padding: 1px;
  background: radial-gradient(190px circle at var(--mx) var(--my), var(--edge-glow), transparent);
  mask: linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0);
  mask-composite: exclude;
}
.login-card::after {
  z-index: -1;
  inset: 0;
  background: radial-gradient(240px circle at var(--mx) var(--my), var(--wash), transparent);
}
.entry-brand, .login-error, .login-error button, .access-note, button[type="submit"] {
  display: flex;
  align-items: center;
  gap: 9px;
}
.entry-brand { color: var(--quiet); font-size: 12px; }
.entry-brand strong { font-weight: 650; color: var(--body); font-size: 14px; letter-spacing: -.02em; }
.entry-brand svg {
  color: var(--blue);
  border-radius: 10px;
  background: color-mix(in srgb, currentColor 10%, transparent);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, currentColor 14%, transparent);
}
h2 {
  font-size: clamp(22px, 1.9vw, 26px);
  letter-spacing: -.025em;
  font-weight: 700;
  line-height: 1.3;
  margin: 22px 0 0;
}
.login-note { color: var(--quiet); font-size: 13px; margin: 9px 0 0; }
.login-error {
  font-size: 13px;
  color: var(--red-ink);
  overflow-wrap: anywhere;
  padding: 8px 8px 8px 12px;
  margin-bottom: 22px;
  border-radius: 10px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, transparent);
  background: color-mix(in srgb, var(--red) 8%, transparent);
}
.login-error button {
  justify-content: center;
  flex: none;
  margin-left: auto;
  padding: 6px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: inherit;
}
.login-error button:hover { background: color-mix(in srgb, var(--red) 12%, transparent); }
form, label { display: grid; grid-template-columns: minmax(0, 1fr); }
form { gap: 20px; margin-top: 30px; }
label { gap: 8px; font-size: 13px; color: var(--body); font-weight: 600; }
input, button[type="submit"] {
  width: 100%;
  min-height: 46px;
  border-radius: 10px;
  font-size: 14px;
  font-family: inherit;
}
input {
  min-width: 0;
  color: var(--ink);
  font-weight: 400;
  border: 1px solid var(--input-line);
  background: var(--input);
  padding: 10px 14px;
  transition: border-color .18s, box-shadow .18s;
}
input::placeholder { color: var(--placeholder); opacity: 1; }
input:hover { border-color: color-mix(in srgb, var(--input-line), var(--focus) 36%); }
input:focus {
  outline: none;
  border-color: var(--focus);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--focus) 16%, transparent);
}
button[type="submit"] {
  justify-content: center;
  margin-top: 6px;
  color: white;
  font-weight: 600;
  border: 1px solid #1644b72b;
  background: linear-gradient(110deg, #2763df, #4550d8);
  box-shadow: inset 0 1px #ffffff30, 0 4px 12px #244de32b;
  transition: filter .2s, box-shadow .2s, transform .2s;
}
button[type="submit"]:hover:enabled {
  transform: translateY(-1px);
  filter: brightness(1.08);
  box-shadow: inset 0 1px #ffffff42, 0 6px 18px #244de342;
}
button[type="submit"]:disabled { opacity: .66; cursor: wait; }
.spinner {
  width: 15px;
  height: 15px;
  border: 2px solid #ffffff57;
  border-top-color: white;
  border-radius: 50%;
  animation: spin .8s linear infinite;
}
.access-note {
  margin: 26px 0 0;
  padding-top: 20px;
  border-top: 1px solid var(--hairline);
  color: var(--quiet);
  font-size: 12px;
  justify-content: center;
}

.reveal { animation: arrive .55s cubic-bezier(0.22, 1, 0.36, 1) backwards; }
h1.reveal { animation-delay: .05s; }
.intro { animation-delay: .1s; }
.login-card { animation-delay: .14s; }
.preview { animation-delay: .18s; }
.capabilities { animation-delay: .23s; }
@keyframes arrive {
  from { opacity: 0; transform: translateY(14px); }
  to { opacity: 1; transform: translateY(0); }
}
@keyframes breathe { 50% { opacity: .5; } }
@keyframes halo { 50% { opacity: .28; } }
@keyframes flow { to { stroke-dashoffset: -64; } }
@keyframes spin { to { transform: rotate(360deg); } }

@media (min-width: 981px) and (max-height: 790px) {
  .landing-hero { padding-block: 16px; }
  .hero-grid { row-gap: 18px; }
  h1, .capabilities { margin-top: 14px; }
  .intro { margin-top: 10px; }
}
@media (max-width: 980px) {
  .hero-grid { grid-template-columns: minmax(0, 1fr); max-width: 680px; gap: 32px; }
  .hero-copy { text-align: center; }
  h1 { font-size: clamp(2.1rem, 5.6vw, 3.35rem); }
  h1 span { margin-inline: auto; }
  .login-card { grid-area: auto; max-width: 480px; padding: 34px; }
  .capabilities { justify-content: center; }
}
@media (max-width: 640px) {
  .landing-hero { padding: 26px clamp(14px, 4.8vw, 26px) 32px; }
  .hero-grid { gap: 24px; }
  h1 { margin-top: 16px; font-size: clamp(1.8rem, 8.8vw, 3.35rem); }
  .intro { margin-top: 12px; }
  .login-card { padding: clamp(18px, 6vw, 28px); }
  h2 { margin-top: 16px; }
  form { margin-top: 22px; gap: 16px; }
  input { font-size: 16px; }
  .access-note { margin-top: 20px; padding-top: 16px; gap: 6px; }
  .preview-bar, .impact-note { padding: 10px 12px; }
  .impact-note { min-height: 58px; }
  .capabilities { gap: 6px; margin-top: 14px; }
  .capabilities span { padding: 4px 8px; }
}
@media (prefers-reduced-motion: reduce) {
  .landing-hero *, .landing-hero *::before, .landing-hero *::after {
    animation: none !important;
    transition: none !important;
  }
  .login-card::before, .login-card::after { display: none; }
  button[type="submit"]:hover:enabled { transform: none; }
}
</style>
