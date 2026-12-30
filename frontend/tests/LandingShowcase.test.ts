import { readFileSync } from 'node:fs'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { nextTick } from 'vue'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import App from '../src/App.vue'

const styleKey = 'impacttrace-landing-style'
const styles = [
  { id: 'v1', label: '方案 1 · 双栏光轨', root: '.landing-hero' },
  { id: 'v2', label: '方案 2 · 苹果滚动', root: '.apple-scroll' },
  { id: 'v3', label: '方案 3 · 交互星图', root: '.impact-landing' },
  { id: 'v4', label: '方案 4 · Bento 网格', root: '.landing-bento' },
] as const
const credentials = { username: 'reviewer', password: 'test-password' }
const loginError = '用户名或密码错误'
const request = vi.fn(async (url: string, init: RequestInit) => {
  if (url === '/api/auth/me') return Response.json({ detail: '请先登录' }, { status: 401 })
  if (url === '/api/auth/login') {
    if (JSON.parse(String(init.body)).password !== credentials.password) {
      return Response.json({ detail: loginError }, { status: 401 })
    }
    return Response.json({ id: 1, username: credentials.username, role: 'reviewer' })
  }
  if (url === '/api/projects') return Response.json([])
  if (url === '/api/ai/status') return Response.json({ enabled: false })
  return Response.json({ detail: url }, { status: 404 })
})

let app: VueWrapper
beforeEach(() => {
  vi.stubGlobal('fetch', request)
  localStorage.clear()
})
afterEach(() => {
  if (app?.exists()) app.unmount()
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  request.mockClear()
  localStorage.clear()
  delete document.documentElement.dataset.theme
})

async function render(saved?: string) {
  if (saved) localStorage.setItem(styleKey, saved)
  app = mount(App, { attachTo: document.body })
  expect(app.find('.landing-switcher').exists()).toBe(false)
  await flushPromises()
}

function expectLanding(style: typeof styles[number]) {
  expect(app.findAll('.auth-stage main')).toHaveLength(1)
  expect(app.get(style.root).get('form').isVisible()).toBe(true)
  const heading = app.findAll('.auth-stage h1, .auth-stage h2').find(el => el.text() === '登录代码审阅工作台')
  expect(heading?.isVisible()).toBe(true)
  expect(app.findAll('.landing-pill[aria-pressed=true]').map(el => el.text())).toEqual([style.label])
}

async function submit(password: string) {
  const form = app.get('.auth-stage form')
  await form.get('[name=username]').setValue(credentials.username)
  await form.get('[name=password]').setValue(password)
  await form.trigger('submit')
  await flushPromises()
}

it('四套首页切换时保留表单并立即保存选择', async () => {
  await render()
  expectLanding(styles[0])
  const pills = app.get('[aria-label=首页风格预览]').findAll('button')
  expect(pills.map(el => el.text())).toEqual(styles.map(style => style.label))
  await app.get('[name=username]').setValue(credentials.username)
  await app.get('[name=password]').setValue(credentials.password)
  for (const index of [1, 2, 3, 0]) {
    await pills[index].trigger('click')
    expectLanding(styles[index])
    expect(localStorage.getItem(styleKey)).toBe(styles[index].id)
    expect(app.get<HTMLInputElement>('[name=username]').element.value).toBe(credentials.username)
    expect(app.get<HTMLInputElement>('[name=password]').element.value).toBe(credentials.password)
  }
})

it('重新挂载时恢复上次选择，遇到非法值回退到双栏光轨', async () => {
  await render()
  await app.findAll('.landing-pill')[3].trigger('click')
  app.unmount()
  await render()
  expectLanding(styles[3])
  app.unmount()
  await render('v5')
  expectLanding(styles[0])
})

it('浏览器拒绝读写存储时仍能切换首页', async () => {
  const denied = () => { throw new DOMException('存储不可用', 'SecurityError') }
  const read = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(denied)
  const write = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(denied)
  await render()
  expect(read).toHaveBeenCalledWith(styleKey)
  expectLanding(styles[0])
  await app.findAll('.landing-pill')[1].trigger('click')
  expect(write).toHaveBeenCalledWith(styleKey, 'v2')
  expectLanding(styles[1])
})

it.each(styles)('$label 登录失败时只显示一条可关闭的后端错误', async ({ id, root }) => {
  await render(id)
  await submit('incorrect')
  expect(app.findAll('[role=alert]')).toHaveLength(1)
  expect(app.get(root).get('[role=alert]').text()).toContain(loginError)
  expect(app.find('.workspace-alert').exists()).toBe(false)
  await app.get('[aria-label=关闭提示]').trigger('click')
  expect(app.find('[role=alert]').exists()).toBe(false)
})

it.each(styles)('$label 提交登录请求后进入当前用户的工作台', async style => {
  await render(style.id)
  expectLanding(style)
  await submit(credentials.password)
  expect(request).toHaveBeenCalledWith('/api/auth/login', expect.objectContaining({
    method: 'POST', body: JSON.stringify(credentials),
  }))
  expect(app.get('.workspace-sidebar .user-name').text()).toBe(credentials.username)
  expect(app.find('.auth-topbar, .auth-stage').exists()).toBe(false)
})

function mockMedia() {
  const motion = mediaQuery()
  const compact = mediaQuery()
  vi.stubGlobal('matchMedia', (query: string) => query.includes('max-width') ? compact : motion)
  return { motion, compact }
}

function mediaQuery() {
  const listeners = new Set<(event: { matches: boolean }) => void>()
  return {
    matches: false,
    listeners,
    addEventListener(_: string, fn: (event: { matches: boolean }) => void) { listeners.add(fn) },
    removeEventListener(_: string, fn: (event: { matches: boolean }) => void) { listeners.delete(fn) },
    async change(matches: boolean) {
      this.matches = matches
      listeners.forEach(fn => fn({ matches }))
      await nextTick()
    },
  }
}

it('双栏光轨响应悬停、键盘焦点、卡片聚光和媒体查询，卸载时移除监听', async () => {
  const { motion, compact } = mockMedia()
  await render()
  const node = app.get('.impact-node.upsert')
  await node.trigger('mouseenter')
  expect(app.findAll('.route.lit')).toHaveLength(1)
  expect(app.get('.impact-note').text()).toContain('Table.upsert 调用了 Table.update')
  await node.trigger('mouseleave')
  expect(app.get('.impact-note').text()).toContain('悬停任意节点')
  const source = app.get('.impact-node.update')
  await source.trigger('focus')
  expect(app.findAll('.route.lit')).toHaveLength(3)
  await source.trigger('blur')
  expect(app.find('.route.lit').exists()).toBe(false)

  const card = app.get<HTMLElement>('.login-card')
  const css = card.element.style
  await card.trigger('pointermove', { clientX: 30, clientY: 60 })
  expect(css.getPropertyValue('--mx')).toBe('30px')
  expect(css.getPropertyValue('--glow-opacity')).toBe('1')
  await card.trigger('pointerleave')
  expect(css.getPropertyValue('--glow-opacity')).toBe('0')
  await compact.change(true)
  expect(app.get('.impact-note').text()).toContain('轻触任意节点')
  expect(app.findAll('.signal')).toHaveLength(3)
  await motion.change(true)
  expect(app.find('.signal').exists()).toBe(false)
  await card.trigger('pointermove', { clientX: 10 })
  expect(css.getPropertyValue('--glow-opacity')).toBe('0')
  app.unmount()
  expect(motion.listeners.size + compact.listeners.size).toBe(0)
})

it('苹果滚动按可见区域揭示卡片，探索与返回时移动焦点，输入时清除错误', async () => {
  const { motion } = mockMedia()
  const observe = vi.fn(), unobserve = vi.fn(), disconnect = vi.fn()
  let reveal!: (entries: { target: Element; isIntersecting: boolean }[], observer: { unobserve: typeof unobserve }) => void
  vi.stubGlobal('IntersectionObserver', class {
    constructor(callback: typeof reveal) { reveal = callback }
    observe = observe
    unobserve = unobserve
    disconnect = disconnect
  })
  vi.stubGlobal('scrollTo', vi.fn())
  await render('v2')
  const section = app.get<HTMLElement>('.capabilities').element
  section.scrollIntoView = vi.fn()
  await app.get('.explore').trigger('click')
  expect(section.scrollIntoView).toHaveBeenCalledWith({ behavior: 'smooth' })
  expect(document.activeElement).toBe(section)
  const card = app.get<HTMLElement>('article.reveal')
  const target = card.element
  expect(observe).toHaveBeenCalledWith(target)
  reveal([{ target, isIntersecting: false }], { unobserve })
  expect(card.classes()).toContain('pending')
  reveal([{ target, isIntersecting: true }], { unobserve })
  expect(card.classes()).not.toContain('pending')
  expect(unobserve).toHaveBeenCalledWith(target)
  vi.spyOn(target, 'getBoundingClientRect').mockReturnValue(new DOMRect(10, 20, 200, 100))
  await card.trigger('pointermove', { clientX: 60, clientY: 70 })
  expect(target.style.getPropertyValue('--spot-x')).toBe('50px')
  expect(target.style.getPropertyValue('--tilt-y')).toBe('-1.5deg')
  const back = app.get('.closing button')
  await back.trigger('click')
  expect(document.activeElement).toBe(app.get('[name=username]').element)
  await submit('incorrect')
  expect(app.get('[role=alert]').text()).toContain(loginError)
  await app.get('[name=password]').setValue('edited')
  expect(app.find('[role=alert]').exists()).toBe(false)
  await motion.change(true)
  await back.trigger('click')
  expect(window.scrollTo).toHaveBeenLastCalledWith({ top: 0, behavior: 'instant' })
  expect(document.activeElement).toBe(app.get('[name=password]').element)
  app.unmount()
  expect(disconnect).toHaveBeenCalledOnce()
})

it('交互星图绘制三跳传播，响应缩放、主题和减弱动态效果，卸载时停止绘制', async () => {
  const { motion } = mockMedia()
  const gradient = () => ({ addColorStop() {} })
  const context = {
    arc: vi.fn(), clearRect: vi.fn(), fillText: vi.fn(), setTransform: vi.fn(),
    beginPath() {}, fill() {}, fillRect() {}, moveTo() {}, lineTo() {}, stroke() {}, roundRect() {},
    measureText: (label: string) => ({ width: label.length * 6 }),
    createLinearGradient: gradient, createRadialGradient: gradient,
  }
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(context as unknown as CanvasRenderingContext2D)
  const bounds = vi.spyOn(HTMLCanvasElement.prototype, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 1000, 800))
  let resize!: () => void
  const disconnect = vi.fn()
  vi.stubGlobal('ResizeObserver', class {
    constructor(callback: typeof resize) { resize = callback }
    observe() {}
    disconnect = disconnect
  })
  let frame!: FrameRequestCallback
  const cancel = vi.fn()
  const schedule = vi.fn((callback: FrameRequestCallback) => { frame = callback; return 17 })
  vi.stubGlobal('requestAnimationFrame', schedule)
  vi.stubGlobal('cancelAnimationFrame', cancel)
  await render('v3')
  const canvas = app.get<HTMLCanvasElement>('canvas')
  expect(canvas.element.width).toBe(1000)
  expect(context.fillText).toHaveBeenCalledWith('Table.update', expect.any(Number), expect.any(Number))
  const card = app.get<HTMLElement>('.login-glass')
  await card.trigger('pointermove', { clientX: 45, clientY: 32 })
  expect(card.element.style.getPropertyValue('--card-mx')).toBe('45px')
  frame(0)
  const origin = { clientX: 140, clientY: 304 }
  await canvas.trigger('pointermove', origin)
  frame(40)
  expect(context.arc).toHaveBeenCalledWith(140, 304, 1.7, 0, Math.PI * 2)
  await canvas.trigger('pointerleave')
  await canvas.trigger('click', origin)
  await app.get('.theme-toggle').trigger('click')
  expect(app.get('.impact-landing').attributes('data-theme')).toBe('dark')
  // 每跳持续 110ms，传播脉冲的半径为 2.1，普通流光的半径为 1.4。
  const pulses = () => context.arc.mock.calls.filter(([, , radius]) => radius === 2.1)
  for (let hop = 0; hop < 3; hop++) {
    context.arc.mockClear()
    for (let tick = 1; tick <= 3; tick++) frame(40 + hop * 110 + tick * 35)
    expect(pulses().length).toBeGreaterThan(0)
    expect(context.arc.mock.calls.some(([x, y, r]) => x === 140 && y === 304 && r > 10)).toBe(true)
  }
  context.arc.mockClear()
  for (let time = 395; time <= 1445; time += 50) frame(time)
  expect(pulses()).toHaveLength(0)
  context.arc.mockClear()
  frame(1495)
  expect(context.arc.mock.calls.some(([x, y]) => x === 140 && y === 304)).toBe(false)
  bounds.mockReturnValue(new DOMRect(0, 0, 390, 700))
  resize()
  expect(canvas.element.width).toBe(390)
  await motion.change(true)
  expect(cancel).toHaveBeenCalledWith(17)
  context.clearRect.mockClear()
  await app.get('.theme-toggle').trigger('click')
  expect(app.get('.impact-landing').attributes('data-theme')).toBe('light')
  expect(context.clearRect).toHaveBeenCalledOnce()
  schedule.mockClear()
  await motion.change(false)
  expect(schedule).toHaveBeenCalledOnce()
  app.unmount()
  expect(cancel).toHaveBeenCalledTimes(2)
  expect(disconnect).toHaveBeenCalledOnce()
  expect(motion.listeners.size).toBe(0)
})

it('Bento 支持点击、悬停和焦点预览层级，暂停和恢复轮播并同步主题', async () => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
  const { motion } = mockMedia()
  await render('v4')
  const levels = app.get('.levels')
  const buttons = levels.findAll('button')
  const active = () => levels.get('[aria-pressed=true] code').text()
  async function advance() {
    vi.advanceTimersByTime(2400)
    await nextTick()
  }
  expect(active()).toBe('L1')
  await advance()
  expect(active()).toBe('L2')
  await levels.trigger('mouseenter')
  await buttons[2].trigger('mouseenter')
  expect(active()).toBe('L3')
  expect(app.get('.trace').text()).toContain('code_graph.py')
  await advance()
  expect(active()).toBe('L3')
  await levels.trigger('mouseleave')
  await advance()
  expect(active()).toBe('L1')
  await buttons[1].trigger('focus')
  await levels.trigger('focusin')
  expect(active()).toBe('L2')
  await advance()
  expect(active()).toBe('L2')
  await levels.trigger('focusout')
  await buttons[0].trigger('click')
  expect(active()).toBe('L1')
  await motion.change(true)
  await advance()
  expect(active()).toBe('L1')
  await app.get('.theme-toggle').trigger('click')
  expect(app.get('.landing-bento').attributes('data-theme')).toBe('dark')
  await motion.change(false)
  await advance()
  expect(active()).toBe('L2')
  app.unmount()
  expect(vi.getTimerCount()).toBe(0)
  expect(motion.listeners.size).toBe(0)
})

it('src 下所有 TypeScript、Vue 和 CSS 源文件均无图形表情字符', () => {
  const files = Object.keys(import.meta.glob('../src/**/*.{ts,vue,css}', { query: '?raw' }))
  expect(files).toEqual(expect.arrayContaining(['../src/App.vue', '../src/main.ts', '../src/style.css']))
  const violations = files.filter(file => /\p{Extended_Pictographic}/u.test(readFileSync(file.slice(3), 'utf8')))
  expect(violations).toEqual([])
})
