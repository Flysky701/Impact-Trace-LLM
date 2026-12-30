// Run from the worktree with node scripts/capture_ppt_screenshots.mjs.
// Add --only-landing to refresh just the guest page without preparing any repositories.
// Uses frontend/dist and the Python test environment from backend/requirements.lock.
import assert from 'node:assert/strict'
import { execFileSync, spawn, spawnSync } from 'node:child_process'
import { closeSync, existsSync, mkdirSync, mkdtempSync, openSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { delimiter, dirname, join, resolve } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'

const repoRoot = fileURLToPath(new URL('../', import.meta.url))
const require = createRequire(join(repoRoot, 'frontend/package.json'))
let chromium, expect
const local = join(repoRoot, 'data/local')
const clones = join(local, 'clones')
const nn = join(clones, 'LimingjieNN')
const output = resolve(process.env.PPT_SCREENSHOT_DIR || join(repoRoot, 'reports/generated/ppt-assets/screenshots-v2'))
const onlyLanding = process.argv.includes('--only-landing') || process.env.PPT_ONLY_LANDING === '1'
const baseRef = '5a580f70'
const headRef = '16439f12'
const roles = { Admin: 'admin', Student1: 'developer', Student2: 'developer', Teacher1: 'reviewer', Teacher2: 'reviewer' }
const password = '123456'

function findPython() {
  if (process.env.IMPACT_PYTHON) return process.env.IMPACT_PYTHON
  const git = spawnSync('git', ['rev-parse', '--git-common-dir'], { cwd: repoRoot, encoding: 'utf8' })
  const roots = [repoRoot]
  if (git.status === 0) roots.push(dirname(resolve(repoRoot, git.stdout.trim())))
  const venv = roots.flatMap(root => [join(root, '.venv/Scripts/python.exe'), join(root, '.venv/bin/python')])
  return venv.find(existsSync) || (spawnSync('python', ['--version'], { stdio: 'ignore' }).status === 0 ? 'python' : 'python3')
}

function browserOptions() {
  const executablePath = process.env.PLAYWRIGHT_EXECUTABLE_PATH
  if (executablePath) return { executablePath }
  if (process.env.PLAYWRIGHT_CHANNEL) return { channel: process.env.PLAYWRIGHT_CHANNEL }
  const edge = ['ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA']
    .map(key => process.env[key] && join(process.env[key], 'Microsoft/Edge/Application/msedge.exe'))
    .find(path => path && existsSync(path))
  return { executablePath: edge }
}

async function launchBrowser(root) {
  const options = browserOptions()
  try {
    const browser = await chromium.launch({ ...options, headless: true, handleSIGINT: false, handleSIGTERM: false })
    return { browser, close: () => browser.close() }
  } catch (error) {
    if (process.platform !== 'win32' || !error.message.includes('spawn EPERM') || options.channel) throw error
  }

  // Restricted Windows sessions can deny Playwright's debugging pipe. Use only
  // the loopback WebSocket advertised by our own fresh profile in that case.
  const profile = join(root, 'browser')
  const endpoint = join(profile, 'DevToolsActivePort')
  const child = spawn(options.executablePath || chromium.executablePath(), [
    '--headless', '--no-first-run', '--no-default-browser-check', '--disable-background-networking',
    '--disable-extensions', '--disable-sync', '--hide-scrollbars', '--remote-debugging-port=0',
    '--single-process', '--no-startup-window', '--disable-gpu', '--no-proxy-server',
    '--js-flags=--jitless',
    '--disable-features=AudioServiceOutOfProcess,SpareRendererForSitePerProcess',
    `--user-data-dir=${profile}`,
  ], { windowsHide: true, stdio: 'ignore' })
  const closed = new Promise(resolve => child.once('close', resolve))
  let browser
  async function close() {
    if (browser?.isConnected()) {
      const session = await browser.newBrowserCDPSession()
      await session.send('Browser.close').catch(() => {})
    } else child.kill()
    await closed
  }
  try {
    await expect.poll(() => existsSync(endpoint) || child.exitCode !== null).toBe(true)
    assert.equal(child.exitCode, null, '当前环境限制浏览器管道，请用 PLAYWRIGHT_EXECUTABLE_PATH 指定 Chromium headless_shell.exe')
    const [port, path] = readFileSync(endpoint, 'utf8').split(/\r?\n/)
    assert(Number(port) > 0 && Number(port) !== 8765)
    browser = await chromium.connectOverCDP(`ws://127.0.0.1:${port}${path}`)
    return { browser, close }
  } catch (error) {
    await close()
    throw error
  }
}

const python = findPython()

function prepareCopy(root) {
  // File-backed stdout also works where Windows disallows Node's child-process pipes.
  const log = join(root, 'prepare.log')
  function run(cwd, command, args) {
    const fd = openSync(log, 'w')
    try {
      execFileSync(command, args, {
        cwd, stdio: ['ignore', fd, 'inherit'], windowsHide: true,
        env: {
          ...process.env, GIT_OPTIONAL_LOCKS: '0',
          IMPACT_LLM_API_KEY: '', PYTHONUTF8: '1',
        },
      })
    } catch (error) {
      console.error(readFileSync(log, 'utf8'))
      throw error
    } finally { closeSync(fd) }
    return readFileSync(log, 'utf8').trim()
  }
  const desktop = join(clones, 'LimingjieDesktop')
  const head = run(desktop, 'git', ['rev-parse', headRef])
  const base = run(desktop, 'git', ['rev-parse', headRef + '^'])
  assert(base.startsWith(baseRef))
  // JaCoCo XML from AppUpdateCheckerTest at headRef. Remove the external DTD before import.
  const report = resolve(process.env.PPT_UPDATE_COVERAGE || join(repoRoot, 'reports/generated/ppt-assets/screenshots-v2/coverage.xml'))
  const xml = readFileSync(report, 'utf8')
  assert(xml.includes('AppUpdateChecker.kt') && !xml.includes('<!DOCTYPE'), '需要检查更新的 JaCoCo 报告')
  return { base, head, report }
}

// Bind a private loopback port before reporting it to Node. Let uvicorn release SQLite
// itself on shutdown, including on Windows where the venv launcher has a child process.
function startServer(root) {
  const child = spawn(python, ['-B', '-c', `
from pathlib import Path
from threading import Thread
from time import sleep
import json, socket, sys, uvicorn
from backend.app.config import Settings
from backend.app.models import User, database
from backend.app.security import PASSWORDS

root = Path(sys.argv[1])
settings = Settings.from_env()
engine, sessions = database(settings.database_url)
with sessions.begin() as db:
    for name, role in json.loads(sys.argv[2]).items():
        db.add(User(username=name, role=role, password_hash=PASSWORDS.hash(sys.argv[3])))
engine.dispose()

sock = socket.socket()
try:
    sock.bind(('127.0.0.1', 18777))
except OSError:
    sock.bind(('127.0.0.1', 0))
port = sock.getsockname()[1]
config = uvicorn.Config('backend.app.main:create_app', factory=True, host='127.0.0.1', port=port, log_level='warning')
server = uvicorn.Server(config)
(root / 'port').write_text(str(port))

def watch_stop():
    while not (root / 'stop').exists():
        sleep(0.1)
    server.should_exit = True

Thread(target=watch_stop, daemon=True).start()
server.run(sockets=[sock])
`, root, JSON.stringify(roles), password], {
    cwd: repoRoot, windowsHide: true, stdio: 'inherit',
    env: {
      ...process.env, IMPACT_DATABASE_URL: `sqlite:///${join(root, 'screens.db').replaceAll('\\', '/')}`,
      IMPACT_REPOSITORY_ROOTS: onlyLanding ? root : [...new Set([clones, local, root])].join(delimiter),
      GIT_OPTIONAL_LOCKS: '0', PYTHONUTF8: '1',
      IMPACT_MODE: 'local', IMPACT_LLM_API_KEY: '', IMPACT_PUBLIC_URL: '', IMPACT_SECURE_COOKIES: '0',
    },
  })
  let failure
  const closed = new Promise(resolve => {
    child.once('error', err => { failure = err })
    child.once('close', resolve)
  })
  return {
    async ready() {
      const port = join(root, 'port')
      for (let i = 0; i < 200; i++) {
        if (failure) throw failure
        assert.equal(child.exitCode, null, '临时后端已退出')
        if (existsSync(port)) {
          const number = Number(readFileSync(port, 'utf8'))
          assert(number > 0 && number !== 8765, '临时后端端口无效')
          const url = `http://127.0.0.1:${number}`
          const response = await fetch(url + '/api/health', { signal: AbortSignal.timeout(1000) }).catch(() => null)
          if (response?.ok) return url
        }
        await delay(150)
      }
      throw new Error('等待临时后端启动超时')
    },
    async close() {
      writeFileSync(join(root, 'stop'), '')
      await closed
    },
  }
}

async function api(page, method, path, data) {
  const response = await page.request.fetch('/api' + path, {
    method, headers: { 'X-Requested-With': 'ImpactTrace' }, data, timeout: 90_000,
  })
  if (!response.ok()) throw new Error(`${path}: ${response.status()} ${await response.text()}`)
  return response.json()
}

async function registerProject(page, name, repository_path, users) {
  const project = await api(page, 'POST', '/projects', { name, repository_path })
  assert.equal(project.my_access, 'maintainer')
  for (const user of users) {
    if (user.username === 'Admin') continue
    if (user.username === 'Student2' && name !== 'LimingjieNN') continue
    if (user.username === 'Teacher2' && name !== 'LimingjieDesktop') continue
    const access_level = user.username === 'Student1' ? 'maintainer'
      : user.username === 'Teacher2' ? 'viewer' : 'collaborator'
    const member = await api(page, 'PUT', `/projects/${project.id}/members`, { user_id: user.id, access_level })
    assert.equal(member.access_level, access_level)
  }
  return project.id
}

async function analyze(page, projectId, data) {
  const task = await api(page, 'POST', `/projects/${projectId}/analyses`, { ...data, use_llm: false })
  assert.notEqual(task.status, 'failed', task.error_message)
  assert.equal(task.llm_status, 'not_requested')
  return task
}

async function frames(page) {
  await page.evaluate(async () => {
    await document.fonts.ready
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))
  })
}

async function align(page, locator, offset = 62) {
  await frames(page)
  await locator.evaluate((element, y) => window.scrollBy(0, element.getBoundingClientRect().top - y), offset)
}

async function visible(...locators) {
  for (const locator of locators) await expect(locator).toBeInViewport({ ratio: 1, timeout: 3000 })
}

async function checkCanvas(svg) {
  await visible(svg)
  const clipped = await svg.evaluate(canvas => {
    const box = canvas.getBoundingClientRect()
    return [...canvas.querySelectorAll('foreignObject')].filter(node => {
      const rect = node.getBoundingClientRect()
      return rect.left < box.left || rect.right > box.right || rect.top < box.top || rect.bottom > box.bottom
    }).map(node => node.dataset.id)
  })
  assert.deepEqual(clipped, [], '画布中存在被裁切的节点')
}

async function exploreLanding(page, theme) {
  const toggle = page.locator('.auth-topbar .theme-toggle')
  const canvas = page.locator(`.impact-landing[data-theme="${theme}"] canvas`)
  const card = page.locator('.login-glass')
  await expect(page.locator('.landing-switcher')).toHaveCount(0)
  await expect(page.locator('.graph-hint')).toHaveCount(0)
  await expect(page.locator('.auth-topbar button')).toHaveCount(1)
  await visible(toggle, canvas, card)
  for (const element of [toggle, canvas, card]) await expect(element).toBeVisible()
  assert.deepEqual(await page.evaluate(() => [innerWidth, innerHeight, document.documentElement.scrollWidth]),
    [1440, 900, 1440], '首页视口尺寸错误或横向溢出')
  const field = await canvas.boundingBox()
  const box = await card.boundingBox()
  assert(Math.abs(box.x + box.width / 2 - 720) < 1 &&
    Math.abs(box.y + box.height / 2 - field.y - field.height / 2) < 1, '登录卡未在星图中居中')

  // Keep both targets on the canvas, clear of the card and the node labels.
  const right = [1167, Math.round(field.y + field.height * 0.59)]
  const left = [255, Math.round(field.y + field.height * 0.45)]
  for (const point of [right, left]) {
    assert(await canvas.evaluate((el, [x, y]) => document.elementFromPoint(x, y) === el, point))
  }
  await page.mouse.move(...right)
  await delay(280)
  await page.mouse.click(...left)
  await page.mouse.move(...right)
  await delay(270)
}

async function capture(browser, baseURL, data) {
  const page = await browser.newPage({
    baseURL, viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: 'zh-CN',
    reducedMotion: 'no-preference',
    storageState: { cookies: [], origins: [{ origin: baseURL, localStorage: [
      { name: 'impacttrace-theme', value: 'dark' },
      { name: 'impacttrace-sidebar-collapsed', value: 'false' },
    ] }] },
  })
  await page.route('**/favicon.ico', route => route.fulfill({ status: 204, body: '' }))
  page.setDefaultTimeout(20_000)
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', message => {
    if (message.type() === 'error') errors.push(`${message.text()} ${message.location().url}`)
  })
  const pending = new Set()
  page.on('request', request => { if (request.url().startsWith(baseURL + '/api/')) pending.add(request) })
  page.on('requestfinished', request => pending.delete(request))
  page.on('requestfailed', request => pending.delete(request))
  async function settled() {
    await frames(page)
    await expect.poll(() => pending.size, { timeout: 90_000 }).toBe(0)
    await page.waitForLoadState('networkidle')
    await page.evaluate(() => Promise.all(document.getAnimations()
      .filter(animation => Number.isFinite(animation.effect.getComputedTiming().endTime))
      .map(animation => animation.finished.catch(() => {}))))
    await frames(page)
    assert.equal(pending.size, 0)
    assert.deepEqual(errors, [])
  }
  const button = name => page.getByRole('button', { name, exact: true })
  const files = []
  async function shot(name, theme = 'light', { focus, interact } = {}) {
    if (focus) await focus.hover()
    else if (!interact) await page.mouse.move(1, 1)
    await settled()
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
    await expect(page.locator('[role="status"]').filter({ hasText: /正在|加载中/ })).toHaveCount(0)
    const alerts = page.locator('[role="alert"], .spinner, [aria-busy="true"], .qa-thinking').filter({ hasNotText: '影响传播已截断' })
    if (name === '10-checks-coverage.png') {
      // The Kotlin parser reports partial results for this historical revision.
      await expect(alerts).toHaveCount(1)
      await expect(alerts).toContainText('解析失败文件')
      await expect(alerts).toContainText('DesktopAppGraph.kt')
    } else await expect(alerts).toHaveCount(0)
    // Finish all waits before the click so the screenshot catches the third hop.
    if (interact) await interact(page, theme)
    const png = await page.screenshot({ animations: interact ? 'allow' : 'disabled', caret: 'hide', scale: 'device' })
    assert.equal(png.toString('hex', 0, 8), '89504e470d0a1a0a')
    assert.equal(png.toString('ascii', 12, 16), 'IHDR')
    const dimensions = [png.readUInt32BE(16), png.readUInt32BE(20)]
    const mobile = name.startsWith('12-')
    assert.deepEqual(dimensions, mobile ? [780, 1688] : [2880, 1800])
    assert(png.length > (mobile ? 30_000 : 80_000), `${name} 内容过少`)
    assert.deepEqual(errors, [])
    writeFileSync(join(output, name), png)
    files.push(name)
    console.log(`${name}  ${dimensions.join(' × ')}  ${png.length} bytes`)
  }

  async function finish() {
    assert.equal(files.length, onlyLanding ? 2 : 13)
    await page.close()
    assert.deepEqual(errors, [])
    console.log(`已保存 ${files.length} 张实机截图到 ${output}，pageerror 和 console error 均为 0`)
  }

  async function login(username) {
    // Finish all requests with the old cookie before replacing the session.
    if (page.url() !== 'about:blank') {
      await settled()
      await page.goto('about:blank')
    }
    const user = await api(page, 'POST', '/auth/login', { username, password })
    assert.equal(user.role, roles[username])
  }

  // Mount with a valid session, then log out to show the actual guest page
  // without causing an anonymous /auth/me 401 in the browser console.
  await login('Admin')
  await page.goto('/')
  await expect(page.locator('.user-name')).toHaveText('Admin')
  const users = onlyLanding ? [] : await api(page, 'GET', '/users/assignable')
  const register = (name, path) => registerProject(page, name, path, users)
  let desktop, project
  if (!onlyLanding) {
    assert.deepEqual(Object.fromEntries(users.map(u => [u.username, u.role])), roles)
    await register('LimingjieNN', nn)
    desktop = await register('LimingjieDesktop', join(clones, 'LimingjieDesktop'))
    project = desktop
  }
  await settled()
  await button('退出').click()
  await expect(page.locator('.auth-stage .login-glass form')).toBeVisible()
  await shot('01-landing-hero-dark.png', 'dark', { interact: exploreLanding })
  await page.locator('.auth-topbar .theme-toggle').click()
  await shot('01-landing-hero-light.png', 'light', { interact: exploreLanding })
  if (onlyLanding) return finish()

  await page.getByLabel('用户名').fill('Student1')
  await page.getByLabel('密码').fill(password)
  await button('登录').click()
  await expect(page.locator('.ai-status-btn')).toHaveText('AI 模型 · 未配置')
  await expect(page.locator('.user-name')).toHaveText('Student1')
  await expect(page.locator('.user-role')).toHaveText('开发者')
  await expect(page.locator('.workspace-sidebar')).toHaveCSS('width', '228px')
  const repos = page.locator('.repo-item')
  await expect(repos).toHaveText(['LimingjieDesktop', 'LimingjieNN'])
  await visible(repos.first(), repos.last(), page.locator('.user-chip'))

  const topology = page.locator('.architecture-view')
  const cards = topology.locator('.topology-node')
  const drills = cards.locator('.topology-drill')
  async function fitTopology() {
    await frames(page)
    await button('适应画布').click()
    await page.evaluate(() => window.scrollTo(0, 0))
    await settled()
    await checkCanvas(topology.locator('.topology-svg'))
  }
  await expect(page.locator('.repo-name')).toHaveText('LimingjieDesktop')
  await settled()
  await expect(cards).toHaveCount(6)
  await expect(drills.filter({ hasText: /进入内部 · \d+ 个子域/ })).toHaveCount(6)
  await fitTopology()
  await shot('02-limingjie-desktop-topology.png')

  const hub = '桌面界面与总控中枢'
  await cards.filter({ hasText: hub }).locator('.topology-drill').click()
  await expect(topology.locator('.topology-level')).toHaveText('子域结构')
  await expect(topology.locator('.topology-crumbs button')).toHaveText(['全仓全景', hub])
  await expect(drills.first()).toHaveText(/展开内部 · \d+ 个文件/)
  await fitTopology()
  await shot('03-limingjie-desktop-drilldown.png')

  await button('数据模型拓扑').click()
  await expect(cards).toHaveCount(10)
  await expect(topology.locator('.topology-edge')).toHaveCount(9)
  await expect(topology.locator('.topology-fields li').first()).toBeVisible()
  await expect(topology.locator('.topology-edge[aria-label*="外键"] path').first()).toHaveAttribute('d', /^M /)
  await button('纵向 TB').click()
  await fitTopology()
  await shot('04-limingjie-room-er.png')

  await button('LimingjieNN').click()
  await expect(page.locator('.repo-name')).toHaveText('LimingjieNN')
  await button('收起侧边栏').click()
  await button('代码仓库').click()
  const source = 'src/labyrinth_nn/models/critic.py'
  await page.locator('[name="fileSearch"]').fill('critic.py')
  await button(source).click()
  await expect(page.locator('.code-box .mono-path')).toHaveText(source)
  const attention = page.locator('.code-line-row').filter({ hasText: 'class MultiHeadAttention(' })
  await attention.evaluate(row => { row.closest('.code-scroll').scrollTop = row.offsetTop - row.parentElement.offsetTop })
  await attention.locator('.line-add').click()
  await button('对话问答').click()
  await expect(page.locator('.prompt-chips button')).toHaveCount(3)
  await expect(page.locator('.chat-composer textarea')).toHaveValue('')
  await page.evaluate(() => window.scrollTo(0, 0))
  await settled()
  await visible(page.locator('.chat-session-bar'), page.locator('.prompt-chips'), page.locator('.chat-composer'))
  await shot('05-limingjie-nn-and-chat.png')
  await button('关闭详情抽屉').click()
  await button('展开侧边栏').click()

  await login('Admin')
  await page.goto('/')
  await expect(page.locator('.user-name')).toHaveText('Admin')
  await button('成员与权限').click()
  const modal = page.getByRole('dialog', { name: '成员与权限' })
  await expect(modal.locator('[name="accessProject"]')).toHaveValue(String(desktop))
  const rows = modal.locator('.access-list li')
  await expect(rows.locator('strong')).toHaveText(['Admin', 'Student1', 'Teacher1', 'Teacher2'])
  await expect(rows.first().locator('.badge')).toHaveText('所有者 · 可维护')
  for (const [index, user] of users.filter(u => u.username !== 'Student2').entries()) {
    const row = rows.nth(index)
    if (user.username !== 'Admin') {
      await expect(row.locator('select')).toHaveValue(['', 'maintainer', 'collaborator', 'viewer'][index])
    }
    await visible(row)
  }
  await shot('06-rbac-admin-modal.png')
  await button('关闭成员与权限').click()
  await login('Student1')
  const analysis = await analyze(page, project, {
    task_type: 'commit_compare', title: '新增检查更新功能：设置页手动检查与启动时自动检查',
    base_ref: baseRef, head_ref: headRef,
  })
  assert.equal(analysis.base_sha, data.base)
  assert.equal(analysis.head_sha, data.head)
  await page.goto(`/#/projects/${project}/pulls/${analysis.id}`)
  const caller = page.locator('.pr-caller').filter({ hasText: 'DesktopAppGraph.performAppUpdateCheck → DesktopAppGraph.requestAppUpdateCheck' })
  await expect(caller).toContainText('requestAppUpdateCheck')
  const compactCanvas = await page.addStyleTag({ content: `
    .pr-section .topology-svg { height: 150px }
    .pr-callers { max-height: 150px; overflow-y: auto }
  ` })
  await frames(page)
  await button('适应画布').click()
  await align(page, page.locator('.pr-detail-heading'))
  await caller.evaluate(el => { el.parentElement.scrollTop = Math.floor(el.getBoundingClientRect().top - el.parentElement.getBoundingClientRect().top) - 2 })
  await caller.scrollIntoViewIfNeeded()
  await visible(caller, page.locator('.pr-caller').filter({ hasText: 'performAppUpdateCheck → DesktopAppGraph.start' }))
  await shot('07-update-impact.png')
  await compactCanvas.evaluate(style => style.remove())

  await button('前后流程图 Diff').click()
  const flow = page.locator('.flow-diff-canvas').filter({ has: page.getByText('DesktopAppGraph.start', { exact: true }) })
  const graphButton = name => flow.getByRole('button', { name, exact: true })
  async function fitFlow(mode) {
    await graphButton(mode).click()
    await frames(page)
    await graphButton('适应画布').click()
    await align(page, flow)
    await visible(flow)
    for (const svg of await flow.locator('.flow-svg').all()) await checkCanvas(svg)
  }
  await expect(flow.locator('svg.flow-svg')).toHaveCount(2)
  for (const side of ['base', 'head']) {
    await expect(flow.locator(`[data-revision="${side}"] .flow-edge path`).first()).toHaveAttribute('d', /^M /)
  }
  const compactFlow = await page.addStyleTag({ content: '.flow-diff-canvas .flow-svg { height: 505px }' })
  await fitFlow('前后对照')
  await expect(flow).toHaveAttribute('data-mode', 'compare')
  await shot('08-start-compare.png', 'light')
  const newIds = flow.locator('[data-revision="head"] .flow-card').filter({ hasText: 'startupUpdates &&' })
  await visible(newIds.first())
  async function focusRule() {
    const box = await flow.locator('svg.flow-svg').last().boundingBox()
    const node = await newIds.first().boundingBox()
    const x = box.x + box.width / 2, y = box.y + box.height / 2
    await page.mouse.move(node.x + node.width / 2, node.y + node.height / 2)
    await page.mouse.down()
    await page.mouse.move(x, y, { steps: 12 })
    await page.mouse.up()
    await frames(page)
    for (let n = 0; n < 14 && parseInt(await flow.locator('.flow-scale').innerText()) < 109; n++) {
      await graphButton('放大').click()
      await frames(page)
    }
    await visible(newIds.first())
  }
  await focusRule()
  await shot('09-auto-check.png', 'light', { focus: newIds.first() })

  await compactFlow.evaluate(style => style.remove())
  const coverageSource = 'JaCoCo · AppUpdateCheckerTest'
  await button('检查与覆盖率').click()
  await button('导入覆盖率报告').click()
  const form = page.getByRole('form', { name: '导入覆盖率报告' })
  await expect(form.getByLabel('绑定提交 SHA')).toHaveValue(data.head)
  await form.getByLabel('选择本地文件').setInputFiles(data.report)
  await expect(form.getByRole('status')).toHaveText('已加载 coverage.xml')
  await form.getByLabel('报告来源').fill(coverageSource)
  await form.getByLabel('统计范围').fill('桌面端 app 与 platform 模块')
  await form.getByLabel('报告格式').selectOption('auto')
  await form.getByRole('button', { name: '导入覆盖率报告' }).click()
  await expect(page.getByText('版本匹配', { exact: true })).toBeVisible()
  const { coverage } = await api(page, 'GET', `/projects/${project}/analyses/${analysis.id}/checks`)
  console.log('覆盖率', coverage.changedCoveredCount, coverage.changedExecutableCount, coverage.changedLineRate)
  const impact = analysis.result.impactRadius.find(item => item.chain === 'DesktopAppGraph.performAppUpdateCheck → DesktopAppGraph.start')
  const graph = analysis.result.flowComparisons.find(item => item.symbolName === 'DesktopAppGraph.start').flowGraph
  writeFileSync(join(output, 'update-case.json'), JSON.stringify({ base: data.base, head: data.head, impact, parseErrors: analysis.result.diagnostics.parseErrorFiles,
    nodes: [graph.base.nodes.length, graph.head.nodes.length], edges: [graph.base.edges.length, graph.head.edges.length],
    hit: coverage.changedCoveredCount, count: coverage.changedExecutableCount, rate: coverage.changedLineRate }, null, 2))
  if (await form.isVisible()) await button('收起导入表单').click()
  const compactTests = await page.addStyleTag({ content: `
    .checks-view .test-list { max-height: 120px; overflow-y: auto }
    .checks-view .stack-md, .checks-view.stack-md { gap: 8px }
    .checks-view .pad-md, .checks-view .card-head { padding-block: 8px }
  ` })
  await align(page, page.locator('.checks-view'))
  await visible(page.locator('.metrics'), page.locator('.report-meta'))
  await shot('10-checks-coverage.png', 'light')
  await compactTests.evaluate(style => style.remove())

  const task = await analyze(page, project, {
    task_type: 'ai_change', base_ref: data.base, head_ref: data.head,
    title: '检查更新 · 审阅练习',
    user_prompt: '在设置页增加检查更新按钮，并支持启动时自动检查。检查失败时怎么提示用户？',
    raw_log: [
      '01  核对设置页的手动检查按钮和启动时的自动检查条件。',
      '02  对照 AppUpdateChecker 的版本比较和备用下载源逻辑。',
      '03  本机运行 AppUpdateCheckerTest，8 项通过，网络响应由测试模拟。',
    ].join('\n'),
    raw_log_source: '课堂示例 · 根据提交差异和本机测试整理', missing_stages: '无原始模型对话，未执行全量回归。',
  })
  const reviewURL = `/#/projects/${project}/pulls/${task.id}`
  await login('Teacher1')
  await page.goto(reviewURL)
  await expect(page.locator('.user-name')).toHaveText('Teacher1')
  await button('审阅签署').click()
  await page.getByLabel('审阅结论').selectOption('approved')
  await page.getByLabel('测试结果').selectOption('not_run')
  await page.getByLabel('审阅意见').fill('已核对两个入口和版本比较测试。建议补测断网时的提示和启动行为。')
  await page.getByLabel('未执行原因').fill('已核对差异及开发者的定向测试记录，本轮未独立复跑。')
  await button('提交审阅').click()
  await expect(page.locator('.pr-review strong')).toHaveText('Teacher1')

  // The freeze notice is rendered only for users who can run analyses.
  await login('Student1')
  await page.goto(reviewURL)
  await button(/^审核与测试/).click()
  const frozen = page.getByText('报告已审核冻结，请点击重新分析生成新任务')
  const log = page.locator('.pr-log')
  await expect(log).toContainText('AppUpdateCheckerTest')
  await expect(log).toContainText(task.raw_log_source)
  await expect(log).toContainText(task.missing_stages)
  await expect(page.locator('.pr-review strong')).toHaveText('Teacher1')
  await expect(page.locator('.pr-review .badge-amber')).toHaveText('手动记录，平台未执行')
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  await visible(frozen, log, page.locator('.pr-review'))
  await shot('11-ai-change-and-review.png', 'light')

  await button('LimingjieNN').click()
  await button('架构拓扑').click()
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(cards).toHaveCount(2)
  await button('纵向 TB').click()
  await fitTopology()
  await expect(topology.locator('.topology-edge path').first()).toHaveAttribute('d', /^M /)
  await expect(page.locator('.workspace-sidebar')).toHaveCount(0)
  await visible(page.getByRole('navigation', { name: '仓库视图' }))
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), '移动端横向溢出')
  await shot('12-mobile-responsive.png')
  await finish()
}

async function main() {
  assert(existsSync(join(repoRoot, 'frontend/dist/index.html')), '请先在 frontend 中运行 npm run build')
  mkdirSync(output, { recursive: true })
  const root = mkdtempSync(join(tmpdir(), 'impact-ppt-'))
  // Playwright resolves its profile and artifact directories when loaded.
  Object.assign(process.env, { TMP: root, TEMP: root, TMPDIR: root, IMPACT_LLM_API_KEY: '' })
  let server, session
  async function cleanup() {
    try { await session?.close() }
    finally {
      try { await server?.close() }
      finally { rmSync(root, { recursive: true, force: true, maxRetries: 5 }) }
    }
  }
  let stopping
  const stop = () => stopping ??= cleanup()
  process.once('SIGINT', stop)
  process.once('SIGTERM', stop)
  try {
    const playwright = require('@playwright/test')
    chromium = playwright.chromium
    expect = playwright.expect.configure({ timeout: 20_000 })
    const data = onlyLanding ? null : prepareCopy(root)
    server = startServer(root)
    const url = await server.ready()
    console.log(`临时后端 ${url}`)
    session = await launchBrowser(root)
    await capture(session.browser, url, data)
  } finally {
    await stop()
  }
}

await main()
