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
const tinydb = resolve(process.env.TINYDB_REPO || join(local, 'tinydb'))
const output = resolve(process.env.PPT_SCREENSHOT_DIR || join(repoRoot, 'reports/generated/ppt-assets/screenshots-v2'))
const onlyLanding = process.argv.includes('--only-landing') || process.env.PPT_ONLY_LANDING === '1'
const baseRef = '8a2dc204'
const headRef = '76d21d26'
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
  const copy = join(root, 'tinydb-review')
  // File-backed stdout also works where Windows disallows Node's child-process pipes.
  const log = join(root, 'prepare.log')
  function run(cwd, command, args) {
    const fd = openSync(log, 'w')
    try {
      execFileSync(command, args, {
        cwd, stdio: ['ignore', fd, 'inherit'], windowsHide: true,
        env: {
          ...process.env, GIT_OPTIONAL_LOCKS: '0', PYTEST_DISABLE_PLUGIN_AUTOLOAD: '1',
          COVERAGE_FILE: join(root, '.coverage'), IMPACT_LLM_API_KEY: '', PYTHONUTF8: '1',
        },
      })
    } catch (error) {
      console.error(readFileSync(log, 'utf8'))
      throw error
    } finally { closeSync(fd) }
    return readFileSync(log, 'utf8').trim()
  }
  const bundle = join(root, 'tinydb.bundle')
  run(tinydb, 'git', ['bundle', 'create', bundle, 'HEAD'])
  run(root, 'git', ['clone', '--quiet', '--no-checkout', bundle, copy])
  const git = (...args) => run(copy, 'git', ['-c', 'core.autocrlf=false', ...args])
  git('checkout', '-qb', 'fix/unique-doc-ids', headRef)
  const head = git('rev-parse', 'HEAD')
  const base = git('rev-parse', baseRef)
  const fullReport = join(root, 'full.xml')
  const report = join(root, 'coverage.xml')
  // Give the JSON storage fixture a private directory per case, alongside the clone.
  const pytest = (pattern, ...options) => run(copy, python, ['-B', '-c', `
import sys, pytest
from pathlib import Path
from uuid import uuid4

@pytest.fixture
def tmp_path():
    path = Path.cwd().parent / uuid4().hex
    path.mkdir()
    return path

sys.exit(pytest.main(sys.argv[1:], plugins=[sys.modules[__name__]]))
`, '-q', '--tb=short', '-x', '-p', 'no:cacheprovider', '-o', 'addopts=', ...options, 'tests/test_tinydb.py', '-k', pattern])
  // Measure the unmodified head in the clone. Leave upsert outside the selected tests.
  console.log(pytest('test_update_ids or test_remove_ids', '-p', 'pytest_cov.plugin',
    '--cov=tinydb', '--cov-branch', `--cov-report=xml:${fullReport}`))

  // The published Case B used the 80-line diff preview (through table.py L632).
  // Export that scope from the same coverage.py run, before editing the clone.
  // Keep the complete report too: current main includes the rest of Table.remove.
  const previewEnd = Number(run(copy, python, ['-B', '-c', `
from pathlib import Path
import coverage, difflib, re, subprocess, sys
sys.path.insert(0, sys.argv[1])
from backend.app.git_service import added_lines

table = Path("tinydb/table.py")
before = subprocess.check_output(["git", "show", sys.argv[2] + ":tinydb/table.py"], encoding="utf-8")
lines = table.read_text(encoding="utf-8").splitlines(keepends=True)
diff = difflib.unified_diff(before.splitlines(), [line.rstrip("\\n") for line in lines], n=2, lineterm="")
end = max(added_lines("\\n".join(list(diff)[:80])))
cov = coverage.Coverage(source=["tinydb"], config_file=False)
cov.load()
cov.exclude(re.escape("".join(lines[end:])))
assert max(cov.analysis2(str(table))[1]) == end
cov.xml_report(morfs=[str(table)], outfile=sys.argv[3])
print(end)
`, repoRoot, base, report]))
  assert.equal(previewEnd, 632)

  const table = 'tinydb/table.py'
  const tests = 'tests/test_tinydb.py'
  function edit(path, before, after) {
    const file = join(copy, path)
    const source = readFileSync(file, 'utf8')
    assert(source.includes(before), `无法定位 ${path} 的目标代码`)
    writeFileSync(file, source.replace(before, after))
  }
  const ids = 'requested_ids = list(doc_ids)'
  const unique = 'requested_ids = list(dict.fromkeys(doc_ids))'
  edit(table, ids, unique)
  edit(tests, 'def test_update_ids_mixed', `def test_update_ids_repeated(db: TinyDB):
    assert db.update({'int': 9}, doc_ids=[2, 99, 2, 1]) == [2, 1]


def test_update_ids_mixed`)
  const result = pytest('test_update_ids_repeated')
  const passed = result.match(/(\d+) passed/)
  assert(passed, result)
  // The AI change analysis reads WORKTREE. Keep the measured commit intact.
  return { copy, base, head, fullReport, report, previewEnd, passed: passed[1] }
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
      IMPACT_REPOSITORY_ROOTS: onlyLanding ? root : [...new Set([clones, local, dirname(tinydb), root])].join(delimiter),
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

async function registerProject(page, name, repository_path, users, reviewer = false) {
  const project = await api(page, 'POST', '/projects', { name, repository_path })
  assert.equal(project.my_access, 'maintainer')
  for (const user of users) {
    if (user.username === 'Admin') continue
    // Only contributors can sign. Teacher1 is a viewer outside the writable copy.
    const canSign = reviewer && user.username === 'Teacher1'
    const access_level = user.role === 'developer' || canSign ? 'collaborator' : 'viewer'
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

async function exploreLanding(page) {
  const toggle = page.locator('.auth-topbar .theme-toggle')
  const canvas = page.locator('.impact-landing[data-theme="dark"] canvas')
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
  async function shot(name, theme = 'dark', { focus, interact } = {}) {
    if (focus) await focus.hover()
    else if (!interact) await page.mouse.move(1, 1)
    await settled()
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
    await expect(page.locator('[role="status"]').filter({ hasText: /正在|加载中/ })).toHaveCount(0)
    await expect(page.locator('[role="alert"], .spinner, [aria-busy="true"], .qa-thinking')).toHaveCount(0)
    // Finish all waits before the click so the screenshot catches the third hop.
    if (interact) await interact(page)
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
    assert.equal(files.length, onlyLanding ? 1 : 12)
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
  const register = (name, path, reviewer) => registerProject(page, name, path, users, reviewer)
  let desktop
  if (!onlyLanding) {
    assert.deepEqual(Object.fromEntries(users.map(u => [u.username, u.role])), roles)
    await register('LimingjieNN', join(clones, 'LimingjieNN'))
    desktop = await register('LimingjieDesktop', join(clones, 'LimingjieDesktop'))
  }
  await settled()
  await button('退出').click()
  await expect(page.locator('.auth-stage .login-glass form')).toBeVisible()
  await shot('01-landing-hero-dark.png', 'dark', { interact: exploreLanding })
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
  await expect(rows.locator('strong')).toHaveText(Object.keys(roles))
  await expect(rows.first().locator('.badge')).toHaveText('所有者 · 可维护')
  for (const [index, user] of users.entries()) {
    const row = rows.nth(index)
    if (user.username !== 'Admin') {
      await expect(row.locator('select')).toHaveValue(user.role === 'developer' ? 'collaborator' : 'viewer')
    }
    await visible(row)
  }
  await shot('06-rbac-admin-modal.png')
  await button('关闭成员与权限').click()
  await button('切换明暗主题').click()
  const project = await register('TinyDB', tinydb)
  const writable = await register('TinyDB · 开发副本', data.copy, true)
  await login('Student1')
  const analysis = await analyze(page, project, {
    task_type: 'commit_compare', title: 'TinyDB · 更新和删除时跳过缺失的文档 ID',
    base_ref: baseRef, head_ref: headRef,
  })
  assert.equal(analysis.base_sha, data.base)
  assert.equal(analysis.head_sha, data.head)
  await page.goto(`/#/projects/${project}/pulls/${analysis.id}`)
  const caller = page.locator('.pr-caller').filter({ hasText: 'Table.update → Table.upsert' })
  await expect(caller.locator('.badge')).toHaveText('自身也有改动')
  await expect(page.locator('.topology-card.changed')).toContainText('1 个改动文件')
  // Keep the actual cards, rows and labels. Limit the graph and list viewports for the slides.
  const compactCanvas = await page.addStyleTag({ content: '.pr-section .topology-svg { height: 268px }' })
  await frames(page)
  await button('适应画布').click()
  await align(page, page.locator('.pr-detail-heading'))
  await checkCanvas(page.locator('.topology-svg'))
  await visible(page.locator('.pr-tabs'), caller)
  await shot('07-tinydb-impact.png', 'light')
  await compactCanvas.evaluate(style => style.remove())

  await button('前后流程图 Diff').click()
  const flow = page.locator('.flow-diff-canvas').filter({ has: page.getByText('Table.update', { exact: true }) })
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
  await fitFlow('前后对照')
  await expect(flow).toHaveAttribute('data-mode', 'compare')
  const oldIds = flow.locator('[data-revision="base"] .flow-card').filter({ hasText: 'updated_ids = list(doc_ids)' })
  const newIds = flow.locator('[data-revision="head"] .flow-card').filter({ hasText: 'updated_ids: List[int] = []' })
  await visible(oldIds, newIds)
  await shot('08-flow-diff-compare.png', 'light', { focus: oldIds })

  const singlePane = await page.addStyleTag({ content: '.flow-diff-canvas[data-mode="old_marked"] .flow-svg { height: 581px }' })
  await fitFlow('旧图标红')
  await expect(flow).toHaveAttribute('data-mode', 'old_marked')
  await visible(flow.locator('.flow-node.status-modified').first(), flow.locator('.flow-edge.status-deleted').first())
  await shot('09-flow-diff-old-marked.png', 'light')
  await singlePane.evaluate(style => style.remove())

  const coverageSource = 'pytest · test_update_ids / test_remove_ids'
  await api(page, 'POST', `/projects/${project}/coverage`, {
    revision: data.head, source_name: coverageSource, scope: 'tinydb/ · 完整差异',
    format: 'cobertura_xml', content: readFileSync(data.fullReport, 'utf8'),
  })
  const { coverage } = await api(page, 'GET', `/projects/${project}/analyses/${analysis.id}/checks`)
  const full = `${coverage.changedCoveredCount}/${coverage.changedExecutableCount} · ${coverage.changedLineRate}%`
  console.log(`TinyDB 完整差异 ${full}`)
  await button('检查与覆盖率').click()
  await button('导入覆盖率报告').click()
  const form = page.getByRole('form', { name: '导入覆盖率报告' })
  await expect(form.getByLabel('绑定提交 SHA')).toHaveValue(data.head)
  await form.getByLabel('选择本地文件').setInputFiles(data.report)
  await expect(form.getByRole('status')).toHaveText('已加载 coverage.xml')
  await form.getByLabel('报告来源').fill(coverageSource)
  await form.getByLabel('统计范围').fill(`案例 B · table.py L1–${data.previewEnd}（完整差异 ${full}）`)
  await form.getByLabel('报告格式').selectOption('cobertura_xml')
  await form.getByRole('button', { name: '导入覆盖率报告' }).click()
  await expect(page.getByText('版本匹配', { exact: true })).toBeVisible()
  await expect(page.locator('.metrics strong').first()).toHaveText('83.3%')
  await expect(page.locator('.metrics > div').first()).toContainText('5 / 6 行')
  console.log(`TinyDB 案例 B 预览至 L${data.previewEnd}，5/6 · 83.3%`)
  await button('收起导入表单').click()
  await expect(page.locator('.uncovered .code-chip')).toHaveText('L598')
  await expect(page.locator('.suggestions li').first()).toBeVisible()
  const compactTests = await page.addStyleTag({ content: `
    .checks-view .test-list { max-height: 120px; overflow-y: auto }
    .checks-view .stack-md, .checks-view.stack-md { gap: 8px }
    .checks-view .pad-md, .checks-view .card-head { padding-block: 8px }
  ` })
  await page.getByText('test_update_ids_missing', { exact: true }).evaluate(node => {
    node.closest('li').scrollIntoView({ block: 'start' })
  })
  await align(page, page.locator('.checks-view'))
  await visible(page.locator('.checks-view'), page.locator('.diagnostic-counts'))
  await shot('10-checks-coverage.png', 'light')
  await compactTests.evaluate(style => style.remove())

  const task = await analyze(page, writable, {
    task_type: 'ai_change', base_ref: data.head, head_ref: 'WORKTREE',
    title: 'Table.update · 重复的文档 ID 只处理一次',
    user_prompt: '调用 update 时，重复 ID 只更新一次，返回值保留首次出现的顺序。继续跳过缺失 ID，并补充回归用例。',
    raw_log: [
      '01  读取 tinydb/table.py，定位 doc_ids 分支。',
      '02  用 dict.fromkeys 按原顺序去重，补充重复与缺失 ID 混合用例。',
      `03  pytest -k test_update_ids_repeated，${data.passed} 项通过。`,
    ].join('\n'),
    raw_log_source: '本地脚本 · Git 副本与 pytest 输出', missing_stages: '未执行全量回归和性能测试。',
  })
  const reviewURL = `/#/projects/${writable}/pulls/${task.id}`
  await login('Teacher1')
  await page.goto(reviewURL)
  await expect(page.locator('.user-name')).toHaveText('Teacher1')
  await button('审阅签署').click()
  await page.getByLabel('审阅结论').selectOption('approved')
  await page.getByLabel('测试结果').selectOption('not_run')
  await page.getByLabel('审阅意见').fill('更新路径已按首次出现的顺序去重，重复和缺失 ID 的混合用例符合预期。')
  await page.getByLabel('未执行原因').fill('已核对差异及开发者的定向测试记录，本轮未独立复跑。')
  await button('提交审阅').click()
  await expect(page.locator('.pr-review strong')).toHaveText('Teacher1')

  // The freeze notice is rendered only for users who can run analyses.
  await login('Student1')
  await page.goto(reviewURL)
  await button(/^审核与测试/).click()
  const frozen = page.getByText('报告已审核冻结，请点击重新分析生成新任务')
  const log = page.locator('.pr-log')
  await expect(log).toContainText('dict.fromkeys')
  await expect(log).toContainText(task.raw_log_source)
  await expect(log).toContainText(task.missing_stages)
  await expect(page.locator('.pr-review strong')).toHaveText('Teacher1')
  await expect(page.locator('.pr-review .badge-amber')).toHaveText('手动记录，平台未执行')
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  await visible(frozen, log, page.locator('.pr-review'))
  await shot('11-ai-change-and-review.png', 'light')

  await button('切换明暗主题').click()
  await button('LimingjieNN').click()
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
