import { readFileSync } from 'node:fs'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import App from '../src/App.vue'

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
  if (url === '/api/ai/status') return Response.json({ configured: false })
  return Response.json({ detail: url }, { status: 404 })
})

let app: VueWrapper
beforeEach(() => {
  vi.stubGlobal('fetch', request)
  localStorage.clear()
})
afterEach(() => {
  if (app?.exists()) app.unmount()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  request.mockClear()
  localStorage.clear()
  delete document.documentElement.dataset.theme
})

async function render() {
  app = mount(App, { attachTo: document.body })
  await flushPromises()
  return app.get<HTMLCanvasElement>('.impact-landing canvas')
}

async function submit(password: string) {
  const form = app.get('.auth-stage form')
  await form.get('[name=username]').setValue(credentials.username)
  await form.get('[name=password]').setValue(password)
  await form.trigger('submit')
  await flushPromises()
}

it('恢复会话和未登录时顶栏只保留标志和主题按钮，登录区只挂载交互星图', async () => {
  function checkHeader() {
    expect(app.find('.landing-switcher, .landing-pill, [aria-label="首页风格预览"]').exists()).toBe(false)
    const bar = app.get('header.auth-topbar')
    expect(bar.element.children).toHaveLength(2)
    expect(bar.get('a.logo[href="/"][aria-label="ImpactTrace"] .logo-text').text()).toBe('ImpactTrace')
    expect(bar.findAll('button')).toHaveLength(1)
    expect(bar.get('button.theme-toggle').attributes('aria-label')).toBe('切换明暗主题')
  }
  app = mount(App, { attachTo: document.body })
  expect(app.get('[role=status]').text()).toContain('加载中')
  expect(app.find('.auth-stage').exists()).toBe(false)
  checkHeader()
  await flushPromises()
  checkHeader()
  expect(app.get('.auth-stage').element.children).toHaveLength(1)
  expect(app.findAll('.auth-stage > .impact-landing')).toHaveLength(1)
  const card = app.get('.login-glass')
  expect(card.get('form').isVisible()).toBe(true)
  expect(card.find('.graph-hint').exists()).toBe(false)
  expect(card.text()).not.toContain('移动鼠标探索影响图谱')
})

it('提交登录后进入当前用户的工作台，移除登录界面', async () => {
  await render()
  await submit(credentials.password)
  expect(request).toHaveBeenCalledWith('/api/auth/login', expect.objectContaining({
    method: 'POST', body: JSON.stringify(credentials),
  }))
  expect(app.get('.workspace-sidebar .user-name').text()).toBe(credentials.username)
  expect(app.find('.auth-topbar, .auth-stage').exists()).toBe(false)
})

it('登录失败只显示一条可关闭的后端错误', async () => {
  await render()
  await submit('incorrect')
  expect(app.findAll('[role=alert]')).toHaveLength(1)
  expect(app.get('.login-glass [role=alert]').text()).toBe(loginError)
  expect(app.find('.workspace-alert').exists()).toBe(false)
  await app.get('[aria-label=关闭提示]').trigger('click')
  expect(app.find('[role=alert]').exists()).toBe(false)
})

// 记录当前帧的绘制结果，按浏览器帧间隔推进真实的绘制回调。
function mockGraph() {
  const arcs: { x: number; y: number; radius: number }[] = []
  const labels = new Map<string, { x: number; y: number; color: string; alpha: number }>()
  const lines: { x: number; y: number; width: number; alpha: number }[] = []
  let start: { x: number; y: number } | undefined
  const gradient = () => ({ addColorStop() {} })
  const ctx = {
    fillStyle: '', globalAlpha: 1, lineWidth: 1, setTransform: vi.fn(),
    clearRect: vi.fn(() => { arcs.length = lines.length = 0; labels.clear() }),
    beginPath() { start = undefined },
    arc(x: number, y: number, radius: number) { arcs.push({ x, y, radius }) },
    moveTo(x: number, y: number) { start = { x, y } },
    stroke() {
      if (start) lines.push({ ...start, width: this.lineWidth, alpha: this.globalAlpha })
    },
    fillText(label: string, x: number, y: number) {
      labels.set(label, { x, y, color: this.fillStyle, alpha: this.globalAlpha })
    },
    fill() {}, fillRect() {}, lineTo() {}, roundRect() {},
    measureText: (label: string) => ({ width: label.length * 6 }),
    createLinearGradient: gradient, createRadialGradient: gradient,
  }
  const getContext = vi.spyOn(HTMLCanvasElement.prototype, 'getContext')
    .mockReturnValue(ctx as unknown as CanvasRenderingContext2D)
  const bounds = vi.spyOn(HTMLCanvasElement.prototype, 'getBoundingClientRect')
    .mockReturnValue(new DOMRect(0, 0, 1000, 800))
  let resize!: () => void
  const observe = vi.fn(), disconnect = vi.fn()
  vi.stubGlobal('ResizeObserver', class {
    constructor(callback: typeof resize) { resize = callback }
    observe = observe
    disconnect = disconnect
  })
  const listeners = new Set<() => void>()
  const motion = {
    matches: false,
    addEventListener(_: string, fn: () => void) { listeners.add(fn) },
    removeEventListener(_: string, fn: () => void) { listeners.delete(fn) },
    change(matches: boolean) {
      this.matches = matches
      listeners.forEach(fn => fn())
    },
  }
  vi.stubGlobal('matchMedia', vi.fn(() => motion))
  let now = 0, id = 0
  let frame: FrameRequestCallback | undefined
  const schedule = vi.fn((callback: FrameRequestCallback) => { frame = callback; return ++id })
  const cancel = vi.fn((handle: number) => { if (handle === id) frame = undefined })
  vi.stubGlobal('requestAnimationFrame', schedule)
  vi.stubGlobal('cancelAnimationFrame', cancel)
  function advance(ms: number) {
    const end = now + ms
    do {
      now = Math.min(end, now + 40)
      const callback = frame!
      frame = undefined
      callback(now)
    } while (now < end)
  }
  return {
    ctx, getContext, bounds, get resize() { return resize }, observe, disconnect, listeners, motion,
    schedule, cancel, advance, arcs, labels, lines,
  }
}

it('宽屏和紧凑布局按像素比绘制，卸载时清理动画、尺寸和媒体监听', async () => {
  const graph = mockGraph()
  const add = vi.spyOn(window, 'addEventListener')
  const remove = vi.spyOn(window, 'removeEventListener')
  vi.stubGlobal('devicePixelRatio', 3)
  const canvas = (await render()).element
  expect(graph.observe).toHaveBeenCalledWith(canvas)
  expect(graph.getContext).toHaveBeenCalledWith('2d')
  expect([canvas.width, canvas.height]).toEqual([2000, 1600])
  expect(graph.ctx.setTransform).toHaveBeenCalledWith(2, 0, 0, 2, 0, 0)
  expect(graph.labels.get('Table.update')!.y).toBeGreaterThan(280)
  graph.resize()
  expect(graph.ctx.clearRect).toHaveBeenCalledOnce()
  graph.bounds.mockReturnValue(new DOMRect(0, 0, 390, 700))
  graph.resize()
  expect([canvas.width, canvas.height]).toEqual([780, 1400])
  expect(graph.labels.get('Table.update')!.y).toBeLessThan(145)
  vi.stubGlobal('devicePixelRatio', 1)
  window.dispatchEvent(new Event('resize'))
  expect([canvas.width, canvas.height]).toEqual([390, 700])
  expect(window.matchMedia).toHaveBeenCalledWith('(prefers-reduced-motion: reduce)')
  expect(graph.listeners.size).toBe(1)
  expect(graph.schedule).toHaveBeenCalledOnce()
  graph.advance(0)
  app.unmount()
  expect(graph.cancel).toHaveBeenCalledWith(2)
  expect(graph.disconnect).toHaveBeenCalledOnce()
  expect(graph.listeners.size).toBe(0)
  expect(add).toHaveBeenCalledWith('resize', graph.resize)
  expect(remove).toHaveBeenCalledWith('resize', graph.resize)
})

it.each(['抛错', '返回空值'])('画布上下文%s时仍可登录，恢复后重新绘制', async mode => {
  const graph = mockGraph()
  if (mode === '抛错') graph.getContext.mockImplementationOnce(() => { throw new Error('不支持画布') })
  else graph.getContext.mockReturnValueOnce(null)
  const canvas = await render()
  expect(graph.getContext).toHaveBeenCalledWith('2d')
  await canvas.trigger('click')
  expect(graph.schedule).not.toHaveBeenCalled()
  expect(app.get('.login-glass button[type=submit]').isVisible()).toBe(true)
  graph.resize()
  expect(graph.ctx.clearRect).toHaveBeenCalledOnce()
  expect(graph.schedule).toHaveBeenCalledOnce()
})

it('零尺寸时延迟初始化，获得有效尺寸后开始绘制', async () => {
  const graph = mockGraph()
  graph.bounds.mockReturnValueOnce(new DOMRect(0, 0, 0, 700)).mockReturnValueOnce(new DOMRect(0, 0, 390, 0))
  await render()
  graph.resize()
  expect(graph.getContext).not.toHaveBeenCalled()
  expect(graph.schedule).not.toHaveBeenCalled()
  graph.resize()
  expect(graph.labels.has('ReviewGate')).toBe(true)
  expect(graph.schedule).toHaveBeenCalledOnce()
})

const origin = { clientX: 140, clientY: 304 }

it('触摸移动不点亮画布，也不改变登录卡的局部聚光位置', async () => {
  const graph = mockGraph()
  const canvas = await render()
  const card = app.get<HTMLElement>('.login-glass')
  vi.spyOn(card.element, 'getBoundingClientRect').mockReturnValue(new DOMRect(100, 240, 392, 470))
  await card.trigger('pointermove', { ...origin, pointerType: 'mouse' })
  const touch = { clientX: 175, clientY: 330, pointerType: 'touch' }
  await card.trigger('pointermove', touch)
  expect(card.element.style.getPropertyValue('--card-mx')).toBe('40px')
  expect(card.element.style.getPropertyValue('--card-my')).toBe('64px')
  graph.advance(0)
  await canvas.trigger('pointermove', touch)
  graph.advance(200)
  expect(graph.arcs.some(a => a.radius === 1.7)).toBe(false)
  expect(graph.labels.get('Table.update')!.alpha).toBe(0.73)
})

it.each(['pointerleave', 'pointercancel'])('悬停高亮邻近节点与连线，%s 后光晕衰减消失', async event => {
  const graph = mockGraph()
  const canvas = await render()
  graph.advance(0)
  await canvas.trigger('pointermove', { ...origin, pointerType: 'mouse' })
  graph.advance(280)
  const cursor = () => graph.arcs.find(a => a.radius === 1.7)
  expect(cursor()).toMatchObject({ x: 140, y: 304 })
  expect(graph.labels.get('Table.update')!.alpha).toBeGreaterThan(0.95)
  expect(graph.labels.get('upsert')!.alpha).toBe(0.73)
  expect(graph.lines.some(l => l.x === 140 && l.y === 304 && l.alpha > 0.45)).toBe(true)
  expect(graph.lines.some(l => l.width > 1.3 && l.alpha > 0.7)).toBe(true)
  await canvas.trigger(event)
  graph.advance(1100)
  expect(cursor()).toBeUndefined()
  expect(graph.labels.get('Table.update')!.alpha).toBeCloseTo(0.73, 2)
  expect(graph.lines.some(l => l.width > 1.3)).toBe(false)
})

it('点击背景连续传播三跳，外环与回波扩散后回收', async () => {
  const graph = mockGraph()
  const canvas = await render()
  graph.advance(0)
  await canvas.trigger('click', origin)
  const pulses = () => graph.arcs.filter(a => a.radius === 2.1)
  const rings = () => graph.arcs.filter(a => a.x === 140 && a.y === 304)
  // 高速脉冲半径为 2.1，普通流光半径为 1.4。依次采样每个 110ms 区间的中点。
  graph.advance(55)
  expect(pulses().length).toBeGreaterThan(0)
  const initial = rings()[0].radius
  expect(initial).toBeGreaterThan(0)
  for (let hop = 2; hop <= 3; hop++) {
    graph.advance(110)
    expect(pulses().length).toBeGreaterThan(0)
  }
  const radii = [...new Set(rings().map(a => a.radius))]
  expect(radii).toHaveLength(2)
  expect(Math.min(...radii)).toBeGreaterThan(initial)
  graph.advance(110)
  expect(pulses()).toHaveLength(0)
  graph.advance(1350 - 385 - 1)
  expect(rings().length).toBeGreaterThan(0)
  graph.advance(1)
  expect(rings()).toHaveLength(0)
})

it('连续点击只保留最近六条波纹', async () => {
  const graph = mockGraph()
  const canvas = await render()
  graph.advance(0)
  for (let x = 100; x <= 700; x += 100) await canvas.trigger('click', { clientX: x, clientY: 200 })
  graph.advance(160)
  const centers = graph.arcs.filter(a => a.y === 200).map(a => a.x)
  expect([...new Set(centers)]).toEqual([200, 300, 400, 500, 600, 700])
})

it('主题与页面同步，减弱动态时停帧、清除交互并静态重绘，关闭后恢复循环', async () => {
  const graph = mockGraph()
  const canvas = await render()
  const toggle = app.get('.auth-topbar .theme-toggle')
  function checkTheme(theme: string) {
    expect(document.documentElement.dataset.theme).toBe(theme)
    expect(app.get('.impact-landing').attributes('data-theme')).toBe(theme)
  }
  checkTheme('light')
  const light = graph.labels.get('AST')!.color
  graph.advance(0)
  await toggle.trigger('click')
  checkTheme('dark')
  graph.advance(280)
  expect(graph.labels.get('AST')!.color).not.toBe(light)
  await canvas.trigger('pointermove', origin)
  await canvas.trigger('click', origin)
  graph.advance(120)
  graph.motion.change(true)
  expect(graph.cancel).toHaveBeenCalledOnce()
  expect(graph.arcs.some(a => a.x === 140 && a.y === 304)).toBe(false)
  graph.ctx.clearRect.mockClear()
  graph.schedule.mockClear()
  await canvas.trigger('pointermove', origin)
  await canvas.trigger('click', origin)
  await app.get('.login-glass').trigger('pointermove', origin)
  expect(app.get<HTMLElement>('.login-glass').element.style.getPropertyValue('--card-mx')).toBe('')
  await toggle.trigger('click')
  checkTheme('light')
  expect(graph.ctx.clearRect).toHaveBeenCalledOnce()
  expect(graph.labels.get('AST')!.color).toBe(light)
  expect(graph.schedule).not.toHaveBeenCalled()
  graph.motion.change(false)
  graph.advance(80)
  expect(graph.schedule).toHaveBeenCalledTimes(3)
  expect(graph.arcs.some(a => a.x === 140 && a.y === 304)).toBe(false)
})

it('源码、单元测试和端到端测试均无图形表情字符', () => {
  const files = Object.keys(import.meta.glob(['/src/**/*.{ts,vue,css}', '/tests/**/*.ts', '/e2e/**/*.ts'], { query: '?raw' }))
  // Vite 自动排除调用 glob 的文件。
  files.push('/tests/LandingShowcase.test.ts')
  expect(files).toEqual(expect.arrayContaining([
    '/src/App.vue', '/src/main.ts', '/src/style.css', '/tests/App.test.ts', '/e2e/workspace.spec.ts',
  ]))
  const violations = files.filter(file => /\p{Extended_Pictographic}/u.test(readFileSync(file.slice(1), 'utf8')))
  expect(violations).toEqual([])
})
