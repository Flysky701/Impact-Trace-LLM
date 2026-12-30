<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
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

const features = [
  {
    id: 'topology', icon: 'layers', title: '三层交互架构拓扑',
    description: '从模块展开到核心文件，沿导入和调用连线找到依赖的源头。',
  },
  {
    id: 'diff', icon: 'diff', title: '前后流程图 Diff 与旧图标红',
    description: '并排对照两版控制流，在旧路径旁读懂新增步骤。',
  },
  {
    id: 'coverage', icon: 'file-code', title: '覆盖率导入与精确行定位',
    description: '导入测试报告，从未覆盖的变更行直达对应源码。',
  },
  {
    id: 'access', icon: 'shield-check', title: '双层 RBAC 与不可变审阅',
    description: '系统角色与仓库权限共同决定谁能操作。审阅后，原报告随结论一起冻结。',
  },
] as const

const roles = [
  ['Admin', '维护者', '管理成员'],
  ['Developer', '协作者', '发起分析'],
  ['Reviewer', '协作者', '提交审核'],
]

const metrics = [
  ['94.8%', '后端行覆盖率'],
  ['95.4%', '前端行覆盖率'],
  ['2.2s', '全链路静态分析'],
  ['0', '无凭据越权与盲区伪报'],
]

const landing = ref<HTMLElement | null>(null)
const capabilities = ref<HTMLElement | null>(null)
const usernameInput = ref<HTMLInputElement | null>(null)
const passwordInput = ref<HTMLInputElement | null>(null)
let observer: IntersectionObserver | undefined

function reducedMotion() {
  return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
}

function explore() {
  capabilities.value?.focus({ preventScroll: true })
  capabilities.value?.scrollIntoView({ behavior: reducedMotion() ? 'instant' : 'smooth' })
}

function returnToLogin() {
  const field = props.username ? passwordInput : usernameInput
  field.value?.focus({ preventScroll: true })
  window.scrollTo({ top: 0, behavior: reducedMotion() ? 'instant' : 'smooth' })
}

function trackPointer(event: PointerEvent) {
  if (event.pointerType === 'touch' || reducedMotion()) return
  const card = event.currentTarget as HTMLElement
  const bounds = card.getBoundingClientRect()
  const x = event.clientX - bounds.left
  const y = event.clientY - bounds.top
  card.style.setProperty('--spot-x', `${x}px`)
  card.style.setProperty('--spot-y', `${y}px`)
  card.style.setProperty('--tilt-x', `${(0.5 - y / bounds.height) * 6}deg`)
  card.style.setProperty('--tilt-y', `${(x / bounds.width - 0.5) * 6}deg`)
}

onMounted(() => {
  if (reducedMotion() || typeof IntersectionObserver === 'undefined') return
  observer = new IntersectionObserver((entries, activeObserver) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue
      entry.target.classList.remove('pending')
      activeObserver.unobserve(entry.target)
    }
  }, { threshold: 0.12 })

  landing.value?.querySelectorAll('.reveal').forEach(element => {
    element.classList.add('pending')
    observer?.observe(element)
  })
})

onUnmounted(() => observer?.disconnect())
</script>

<template>
  <main ref="landing" class="apple-scroll" :data-landing-theme="theme">
    <section class="hero">
      <div class="horizon" aria-hidden="true"></div>
      <div class="brand">
        <svg width="32" height="32" viewBox="0 0 32 32" aria-hidden="true" fill="currentColor">
          <path d="M1 20.5 16 13l15 7.5L16 29z" opacity=".4" />
          <path d="M1 15.5 16 8l15 7.5L16 24z" opacity=".7" />
          <path d="M1 10.5 16 3l15 7.5L16 19z" />
          <path d="m8 11 6-3 5 3 5-2" fill="none" stroke="var(--paper)" stroke-width="1.6" />
          <circle cx="8" cy="11" r="1.6" fill="var(--paper)" />
          <circle cx="24" cy="9" r="1.6" fill="var(--paper)" />
        </svg>
        ImpactTrace
      </div>
      <h1>以图谱之眼，<span>审视每一行变更。</span></h1>
      <p class="intro">用三层架构图谱追踪依赖，用控制流 Diff 对照变更。<wbr>覆盖率精确到行，审阅结论不可变。</p>

      <form class="dock" aria-label="登录代码审阅工作台" @submit.prevent="emit('submit')"
        @input="error && emit('clearError')">
        <h2>登录代码审阅工作台</h2>
        <div v-if="error" class="login-error" role="alert">
          <UiIcon name="alert" :size="18" />
          <span>{{ error }}</span>
          <button type="button" aria-label="关闭提示" @click="emit('clearError')">
            <UiIcon name="close" :size="18" />
          </button>
        </div>
        <label>用户名
          <input ref="usernameInput" name="username" autocomplete="username" required maxlength="80"
            :value="username" autocapitalize="none" :spellcheck="false"
            @input="emit('update:username', ($event.target as HTMLInputElement).value)" />
        </label>
        <label>密码
          <input ref="passwordInput" name="password" type="password" autocomplete="current-password"
            required maxlength="256" :value="password"
            @input="emit('update:password', ($event.target as HTMLInputElement).value)" />
        </label>
        <button class="primary-action" type="submit" :disabled="loading">{{ loading ? '登录中…' : '登录' }}</button>
      </form>

      <button class="explore" type="button" @click="explore">
        向下探索核心能力 <UiIcon name="arrow-down" :size="15" />
      </button>
    </section>

    <section ref="capabilities" class="capabilities story-width" tabindex="-1" aria-label="核心能力">
      <p class="eyebrow">核心能力</p>
      <h2>一处改动，会影响哪里？</h2>
      <p class="intro">沿着调用链看清影响范围，核对测试覆盖，再做出审阅判断。</p>
      <div class="bento">
        <article v-for="(feature, index) in features" :key="feature.id" class="reveal"
          :style="{ '--delay': index * 85 + 'ms' }" @pointermove="trackPointer">
          <div class="feature-card">
            <h3><UiIcon :name="feature.icon" :size="25" />{{ feature.title }}</h3>
            <p>{{ feature.description }}</p>

            <div v-if="feature.id === 'topology'" class="topology">
              <svg viewBox="0 0 240 210" fill="none" stroke="currentColor" stroke-linejoin="round"
                role="img" aria-label="模块、子模块和核心文件逐层展开，箭头表示语义依赖">
                <g v-for="level in [2, 1, 0]" :key="level" :transform="`translate(0 ${level * 50})`">
                  <path d="M10 51v9l110 47 110-47v-9" fill="currentColor" fill-opacity=".22" />
                  <path d="M10 51 120 4l110 47-110 47Z" fill="var(--plate)" />
                  <path d="M10 51 120 4l110 47-110 47Z" fill="currentColor" :fill-opacity=".06 + level * .05" />
                  <path v-if="level" d="M68 54v-50M172 48V-2" stroke-dasharray="3 4" />
                  <path d="m68 54 38-16 28 12 15-6 23 4m-7-6 7 6-10 3" stroke-width="2" />
                  <g fill="currentColor">
                    <circle cx="68" cy="54" r="5" />
                    <circle cx="106" cy="38" r="3" />
                    <circle cx="134" cy="50" r="3" />
                  </g>
                  <circle cx="177" cy="49" r="5" stroke-width="2" />
                  <text x="120" y="75" fill="currentColor" stroke="none" text-anchor="middle" font-size="16">
                    {{ level === 1 ? 'call' : 'import' }}
                  </text>
                </g>
              </svg>
              <div>
                <ol class="levels">
                  <li v-for="(level, i) in ['模块', '子模块', '核心文件']" :key="level">
                    <b>L{{ i + 1 }}</b>{{ level }}
                  </li>
                </ol>
                <div class="tags"><span>Python</span><span>Kotlin</span></div>
              </div>
            </div>

            <div v-else-if="feature.id === 'diff'" class="flow-diff">
              <div class="flows">
                <div class="flow">
                  <strong>旧图</strong>
                  <span class="modified">校验 ID<small>+ 鉴权</small></span>
                  <span class="deleted">读缓存</span>
                </div>
                <div class="flow">
                  <strong>新图</strong>
                  <span>校验令牌</span>
                  <span class="added">鉴权</span>
                </div>
              </div>
              <div class="legend">
                <span class="red">修改标红</span><span class="dashes">删除虚线</span><span class="green">新增旁注</span>
              </div>
            </div>

            <div v-else-if="feature.id === 'coverage'" class="coverage">
              <div class="tags"><span>Cobertura XML</span><span>JSON</span></div>
              <div class="source-lines">
                <div><span>41</span><code>if token.expired:</code></div>
                <div class="uncovered">
                  <span>42</span><code>  return False</code>
                  <UiIcon name="arrow-right" /><strong>源码 L42</strong>
                </div>
                <div><span>43</span><code>return verify(token)</code></div>
              </div>
              <div class="legend">
                <span class="green">变更已覆盖</span><span class="red">变更未覆盖</span>
                <span class="blue">变更外已覆盖</span><span class="amber">变更外未覆盖</span><span>未采集</span>
              </div>
            </div>

            <div v-else class="access">
              <table aria-label="系统角色与仓库权限组合示例">
                <thead>
                  <tr><th>系统层</th><th>仓库层</th><th>操作示例</th></tr>
                </thead>
                <tbody>
                  <tr v-for="[role, permission, action] in roles" :key="role">
                    <th scope="row">{{ role }}</th><td>{{ permission }}</td><td>{{ action }}</td>
                  </tr>
                </tbody>
              </table>
              <div class="frozen">
                <svg width="17" height="17" viewBox="0 0 20 20" stroke="currentColor" stroke-width="1.6" fill="none" aria-hidden="true">
                  <rect x="3.5" y="8.5" width="13" height="10" rx="2.5" />
                  <path d="M6 8.5V6a4 4 0 0 1 8 0v2.5M10 12v3" />
                </svg>
                审阅结论已冻结 <strong>不可变</strong>
              </div>
            </div>
          </div>
        </article>
      </div>
    </section>

    <section class="closing">
      <div class="metrics story-width" aria-label="实证指标">
        <div v-for="([value, label], index) in metrics" :key="label" class="reveal"
          :style="{ '--delay': index * 100 + 'ms' }">
          <strong>{{ value }}</strong>
          <p>{{ label }}</p>
        </div>
      </div>
      <h2>下一次审阅，从这里开始。</h2>
      <button type="button" class="primary-action" @click="returnToLogin">
        返回顶部登录 <UiIcon name="arrow-up" :size="15" />
      </button>
    </section>
  </main>
</template>

<style scoped>
.apple-scroll {
  --paper: #fbfbfd;
  --wash: #f2f4f8;
  --ink: #14161c;
  --copy: #505866;
  --accent: #0862c6;
  --ice: #6697ce;
  --line: rgba(24, 49, 85, .12);
  --edge: rgba(44, 92, 159, .2);
  --beam: 88, 154, 247;
  --mist: rgba(159, 199, 255, .52);
  --glass: rgba(255, 255, 255, .76);
  --card: #fff;
  --plate: #f7faff;
  --field: rgba(255, 255, 255, .9);
  --field-line: #95a2b5;
  --shadow: rgba(32, 60, 103, .11);
  --red: #bd2941;
  --green: #08784c;
  --amber: #b3710c;
  color-scheme: light;
  width: 100%;
  color: var(--ink);
  background: linear-gradient(var(--paper), var(--wash) 49%, var(--paper));
  font: 16px/1.55 -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  text-align: center;
  overflow: clip;
}
.apple-scroll[data-landing-theme="dark"] {
  --paper: #000000;
  --wash: #050507;
  --ink: #f5f5f7;
  --copy: #afb6c4;
  --accent: #88bfff;
  --ice: #689de6;
  --line: rgba(207, 224, 255, .14);
  --edge: rgba(198, 221, 255, .24);
  --beam: 100, 161, 255;
  --mist: rgba(69, 132, 234, .37);
  --glass: rgba(20, 21, 27, .72);
  --card: var(--glass);
  --plate: #141e30;
  --field: rgba(8, 11, 18, .65);
  --field-line: #636c7d;
  --shadow: rgba(0, 0, 0, .4);
  --red: #ff8795;
  --green: #61dca9;
  --amber: #f7bb5e;
  color-scheme: dark;
}
.apple-scroll, .apple-scroll * { box-sizing: border-box; }
.apple-scroll :is(h1, h2, h3, p) { margin: 0; }
.apple-scroll :is(button, input) { font: inherit; color: inherit; }
.apple-scroll button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
}
.apple-scroll button:focus-visible { outline: 3px solid var(--accent); outline-offset: 4px; }
.apple-scroll .primary-action {
  min-height: 48px;
  padding: 0 26px;
  color: #fff;
  font-weight: 600;
  background: linear-gradient(#0878eb, #0061d0);
  border-radius: 28px;
  box-shadow: inset 0 1px 1px #ffffff52, 0 5px 14px #0067e326;
  transition: filter .2s, box-shadow .2s;
}
.primary-action:hover:enabled { filter: brightness(1.06); box-shadow: 0 5px 24px #0075ed45; }
.primary-action:disabled { cursor: wait; opacity: .65; }
.apple-scroll h2 {
  font-size: clamp(30px, 4.4vw, 58px);
  line-height: 1.22;
  letter-spacing: -1.5px;
  text-wrap: balance;
}
.apple-scroll .intro {
  max-width: 960px;
  margin: 18px auto 0;
  color: var(--copy);
  font-size: clamp(16px, 1.45vw, 20px);
  text-wrap: balance;
}

.hero {
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  position: relative;
  isolation: isolate;
  min-height: calc(100vh - var(--auth-topbar-h, 52px));
  min-height: calc(100svh - var(--auth-topbar-h, 52px));
  padding: 44px 20px 28px;
  background:
    radial-gradient(ellipse 54% 54% at 50% -12%, rgba(var(--beam), .19), transparent),
    radial-gradient(ellipse 68% 18% at 50% 55%, var(--mist), transparent);
}
.horizon {
  --cell: clamp(54px, 6vw, 102px);
  position: absolute;
  z-index: -1;
  inset: 0;
  overflow: hidden;
  pointer-events: none;
  perspective: 46svh;
  perspective-origin: 50% 70%;
  mask-image: radial-gradient(ellipse 69% 42% at 50% 55%, black 24%, transparent 100%);
}
.horizon::before {
  content: "";
  position: absolute;
  inset: 54% -24% -8%;
  border-top: 1px solid var(--edge);
  border-radius: 50% 50% 0 0;
  background: linear-gradient(var(--paper), transparent 54%);
  box-shadow: 0 -2px 12px #ffffff66, 0 -16px 60px var(--mist), inset 0 8px 44px var(--mist);
}
.horizon::after {
  content: "";
  position: absolute;
  top: calc(70% - 150svh);
  left: -160%;
  width: 420%;
  height: 180svh;
  transform-origin: 50% 150svh;
  transform: rotateX(65deg);
  background-image:
    linear-gradient(90deg, var(--edge) 1px, transparent 1px),
    linear-gradient(var(--edge) 1px, transparent 1px);
  background-size: var(--cell) var(--cell);
  background-position: center 0;
  animation: depth 12s linear infinite;
}
@keyframes depth { to { transform: rotateX(65deg) translateY(var(--cell)); } }
.brand {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 23px;
  font-weight: 650;
  letter-spacing: -.8px;
}
.brand svg { color: var(--accent); }
.apple-scroll h1 {
  margin-top: 18px;
  font-size: clamp(42px, 5.5vw, 88px);
  line-height: 1.18;
  font-weight: 700;
  letter-spacing: clamp(-4px, -.25vw, -1px);
}
.hero h1 span {
  white-space: nowrap;
  background: linear-gradient(115deg, var(--ink) 3%, var(--accent) 90%);
  background-clip: text;
  color: transparent;
}

.dock {
  width: min(100%, 420px);
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 18px;
  margin: clamp(30px, 4.8vh, 64px) auto 0;
  padding: 32px;
  border: 1px solid var(--edge);
  border-radius: 28px;
  background: linear-gradient(160deg, #ffffff12, transparent 40%), var(--glass);
  backdrop-filter: blur(28px) saturate(145%);
  box-shadow: inset 0 1px 0 #ffffff20, 0 22px 60px var(--shadow), 0 0 90px rgba(var(--beam), .14);
}
.dock::before {
  content: "";
  position: absolute;
  inset: -1px 6% auto;
  height: 1px;
  background: linear-gradient(90deg, transparent, #ffffffdf 48%, transparent);
}
.dock h2 { font-size: 23px; letter-spacing: -.5px; margin-bottom: 4px; }
.dock label {
  display: grid;
  gap: 7px;
  color: var(--ink);
  text-align: left;
  font-size: 14px;
  font-weight: 500;
}
.dock input {
  width: 100%;
  min-width: 0;
  height: 46px;
  padding: 0 14px;
  border: 1px solid var(--field-line);
  border-radius: 12px;
  color: var(--ink);
  background: var(--field);
  font-size: 16px;
  font-weight: 400;
  transition: border-color .18s, box-shadow .18s;
}
.dock input:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px rgba(var(--beam), .22);
  outline: 1px solid var(--accent);
  outline-offset: 0;
}
.dock .primary-action { margin-top: 6px; border-radius: 13px; }
.login-error {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 6px 6px 12px;
  border: 1px solid currentColor;
  border-radius: 12px;
  color: var(--red);
  background: color-mix(in srgb, var(--red) 8%, var(--plate));
  font-size: 14px;
  text-align: left;
  overflow-wrap: anywhere;
}
.login-error button { margin-left: auto; flex: none; width: 34px; height: 34px; border-radius: 50%; }
.login-error button:hover { background: color-mix(in srgb, currentColor 12%, transparent); }
.hero .explore {
  min-height: 44px;
  margin-top: clamp(20px, 4vh, 52px);
  color: var(--copy);
  font-size: 14px;
  font-weight: 500;
  animation: float 3s ease-in-out infinite;
}
.explore:is(:hover, :focus-visible) { color: var(--accent); animation-play-state: paused; }
@keyframes float { 50% { transform: translateY(5px); } }

.story-width { width: min(1160px, 92%); margin-inline: auto; }
.capabilities { padding-block: clamp(65px, 8vw, 120px); scroll-margin-top: var(--auth-topbar-h, 52px); outline: none; }
.capabilities .eyebrow { margin-bottom: 14px; color: var(--accent); font-weight: 600; }
.bento {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 22px;
  margin-top: clamp(36px, 4.5vw, 72px);
  text-align: left;
}
.bento article { grid-column: span 5; }
.bento article:first-child, .bento article:last-child { grid-column: span 7; }
.reveal {
  transition: opacity .7s ease var(--delay), transform .7s cubic-bezier(.2, .7, .25, 1) var(--delay);
}
.reveal.pending { opacity: 0; transform: translateY(32px); }
.feature-card {
  height: 100%;
  position: relative;
  display: flex;
  flex-direction: column;
  padding: clamp(24px, 2.6vw, 40px);
  overflow: hidden;
  border-radius: 28px;
  background: var(--card);
  box-shadow: inset 0 0 0 1px var(--line), 0 14px 46px -22px var(--shadow);
  transition: transform .5s cubic-bezier(.2, .7, .24, 1);
}
.feature-card::before, .feature-card::after {
  content: "";
  position: absolute;
  inset: 0;
  border-radius: inherit;
  pointer-events: none;
  opacity: 0;
  background: radial-gradient(320px at var(--spot-x) var(--spot-y), rgba(var(--beam), .12), transparent);
  transition: opacity .35s;
}
.feature-card::after {
  padding: 1px;
  background: radial-gradient(200px at var(--spot-x) var(--spot-y), var(--accent), transparent);
  mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
  mask-composite: exclude;
}
@media (hover: hover) and (pointer: fine) {
  article:hover .feature-card {
    transform: perspective(1050px) rotateX(var(--tilt-x, 0deg)) rotateY(var(--tilt-y, 0deg));
    transition-duration: .16s;
  }
  article:hover .feature-card::before, article:hover .feature-card::after { opacity: 1; }
}
.feature-card h3 {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: clamp(21px, 2vw, 28px);
  line-height: 1.35;
  letter-spacing: -.7px;
  text-wrap: balance;
}
.feature-card h3 .ui-icon { color: var(--accent); }
.feature-card > p { margin: 10px 0 24px; color: var(--copy); font-size: 15px; }
.tags { display: flex; align-items: center; gap: 8px; }
.tags span {
  padding: 4px 10px;
  background: rgba(var(--beam), .1);
  color: var(--accent);
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
}

.topology {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: clamp(12px, 3vw, 50px);
  margin: auto 0;
}
.topology svg {
  width: min(52%, 268px);
  color: var(--accent);
  filter: drop-shadow(0 10px 15px rgba(var(--beam), .15));
}
.levels { margin: 0 0 20px; padding: 0; list-style: none; }
.levels li {
  position: relative;
  display: flex;
  align-items: center;
  gap: 12px;
  font-weight: 500;
}
.levels li + li { margin-top: 18px; }
.levels li + li::before {
  content: "";
  position: absolute;
  left: 17px;
  top: -18px;
  height: 18px;
  border-left: 1px dashed var(--ice);
}
.levels b {
  width: 36px;
  border-radius: 9px;
  border: 1px solid var(--edge);
  color: var(--accent);
  background: var(--plate);
  font: 600 14px/30px ui-monospace, Consolas, monospace;
  text-align: center;
}

.flow-diff, .coverage, .access { margin-block: auto; }
.flows { display: grid; grid-template-columns: 1fr 1fr; margin: 0 0 24px; }
.flow {
  display: flex;
  flex-direction: column;
  align-items: center;
  font-size: 13px;
}
.flow:first-child { border-right: 1px solid var(--line); padding-right: 36px; }
.flow strong { font-weight: 500; color: var(--copy); }
.flow span {
  position: relative;
  margin-top: 24px;
  width: 84px;
  line-height: 33px;
  border: 1px solid var(--edge);
  border-radius: 10px;
  text-align: center;
  background: var(--plate);
}
.flow span::before {
  content: "";
  position: absolute;
  height: 22px;
  bottom: 100%;
  left: 50%;
  border-left: 1.5px solid var(--ice);
}
.flow span::after {
  content: "";
  position: absolute;
  bottom: calc(100% + 3px);
  left: calc(50% - 2.5px);
  width: 5px;
  height: 5px;
  border: solid var(--ice);
  border-width: 0 1.5px 1.5px 0;
  transform: rotate(45deg);
}
.flow .modified, .flow .deleted {
  color: var(--red);
  border-color: currentColor;
  background: color-mix(in srgb, currentColor 8%, transparent);
}
.flow .deleted, .flow .deleted::before { border-style: dashed; border-color: currentColor; }
.flow .deleted::before { border-width: 0 0 0 1.5px; }
.flow .deleted::after { border-color: currentColor; }
.flow .added, .flow small {
  color: var(--green);
  border: 1px solid currentColor;
  background: color-mix(in srgb, currentColor 9%, transparent);
}
.flow small {
  position: absolute;
  top: -16px;
  left: calc(100% - 4px);
  width: 49px;
  border-radius: 9px 9px 9px 2px;
  font-size: 12px;
  line-height: 22px;
}
.legend {
  display: flex;
  flex-wrap: wrap;
  gap: 7px 14px;
  color: var(--copy);
  font-size: 12px;
}
.flow-diff .legend { justify-content: center; }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.legend span::before {
  content: "";
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--mark, #949cab);
}
.legend .dashes::before { border-radius: 2px; background: transparent; border: 1px dashed var(--red); }
.red { --mark: var(--red); }
.green { --mark: var(--green); }
.blue { --mark: var(--accent); }
.amber { --mark: var(--amber); }

.source-lines {
  margin: 16px 0;
  padding-block: 8px;
  border-radius: 14px;
  background: var(--plate);
  box-shadow: inset 0 0 0 1px var(--line);
}
.source-lines div {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 5px 14px;
  font-size: 13px;
}
.source-lines code { font: 14px/1.5 ui-monospace, Consolas, monospace; white-space: pre; }
.source-lines span { color: var(--copy); font-variant-numeric: tabular-nums; }
.uncovered {
  background: color-mix(in srgb, var(--red) 10%, transparent);
  color: var(--red);
  box-shadow: inset 3px 0 currentColor;
}
.uncovered .ui-icon { margin-left: auto; }
.uncovered strong { font-size: 12px; white-space: nowrap; }

.access table { width: 100%; border-collapse: collapse; font-size: 15px; }
.access :is(th, td) { text-align: left; padding: 9px 12px; border-bottom: 1px solid var(--line); }
.access thead th { color: var(--copy); font-size: 13px; font-weight: 500; }
.access tbody th { font-weight: 600; }
.frozen {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 18px;
  padding: 10px 14px;
  border-radius: 12px;
  background: rgba(var(--beam), .1);
  color: var(--accent);
  font-size: 14px;
}
.frozen strong { margin-left: auto; }

.closing {
  padding-bottom: clamp(84px, 11vw, 180px);
  background: radial-gradient(ellipse 52% 65% at 50% 115%, var(--mist), transparent);
}
.metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  padding-block: clamp(60px, 8vw, 132px);
  border-top: 1px solid var(--line);
}
.metrics strong {
  display: inline-block;
  font-size: clamp(52px, 6.5vw, 90px);
  line-height: 1.16;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  letter-spacing: clamp(-5px, -.32vw, -2px);
  color: transparent;
  background: linear-gradient(158deg, var(--accent) 5%, var(--ink) 85%);
  background-clip: text;
}
.metrics p { margin-top: 12px; font-size: clamp(14px, 1.3vw, 18px); color: var(--copy); }
.closing .primary-action { margin-top: 32px; }

@media (max-width: 920px) {
  .bento { grid-template-columns: minmax(0, 1fr); gap: 18px; max-width: 620px; margin-inline: auto; }
  .bento article:nth-child(n) { grid-column: auto; }
  .feature-card { padding: 30px; }
  .flow-diff { width: min(100%, 410px); margin-inline: auto; }
  .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 40px 0; }
  .metrics strong { font-size: clamp(42px, 10.8vw, 76px); }
}
@media (max-width: 700px) {
  .apple-scroll h1 { font-size: clamp(32px, 10.7vw, 56px); line-height: 1.23; }
  .hero h1 span { display: block; }
  .apple-scroll .intro { max-width: 450px; margin-top: 14px; }
  .hero { padding: 36px 18px 24px; }
  .dock { padding: 26px 24px; margin-top: 30px; gap: 15px; }
  .dock h2 { font-size: 21px; }
  .hero .explore { margin-top: 18px; }
  .feature-card { border-radius: 22px; padding: 24px 20px; }
  .feature-card h3 { gap: 8px; font-size: clamp(18px, 4.9vw, 22px); }
  .feature-card > p { font-size: 14px; }
  .levels li { font-size: 14px; gap: 8px; }
  .levels li + li { margin-top: 12px; }
  .levels li + li::before { height: 12px; top: -12px; }
  .tags span { font-size: 12px; padding: 4px 8px; }
  .source-lines div { gap: 6px; padding: 5px 9px; }
  .source-lines code { font-size: 12px; }
  .legend { column-gap: 10px; }
  .access table { font-size: 14px; }
  .access :is(th, td) { padding: 9px 4px; }
  .metrics p { margin-top: 6px; font-size: 13px; }
  .closing h2 { font-size: clamp(24px, 6.8vw, 34px); }
}
@media (max-height: 760px) {
  .hero { padding-block: 24px 14px; }
  .apple-scroll h1 { margin-top: 10px; }
  .hero .intro { margin-top: 10px; }
  .dock { padding-block: 22px; gap: 13px; margin-top: 22px; }
  .hero .explore { margin-top: 12px; }
}
@media (max-width: 370px) {
  .apple-scroll .intro { font-size: 15px; }
  .dock { padding-inline: 18px; }
  .feature-card { padding-inline: 14px; }
  .flow span { width: 72px; }
  .capabilities h2 { font-size: 26px; }
}
@media (prefers-reduced-motion: reduce) {
  .apple-scroll *, .apple-scroll *::before, .apple-scroll *::after {
    animation: none !important;
    transition: none !important;
  }
  .reveal.pending { opacity: 1; transform: none; }
  .bento article:hover .feature-card { transform: none; }
  .feature-card::before, .feature-card::after { display: none; }
}
@media (forced-colors: active) {
  .hero h1 span, .metrics strong { color: CanvasText; }
  .apple-scroll button { border: 1px solid ButtonText; }
}
</style>
