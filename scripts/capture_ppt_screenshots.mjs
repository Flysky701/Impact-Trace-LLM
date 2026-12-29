// Run from the worktree with node scripts/capture_ppt_screenshots.mjs.
// Uses frontend/dist and the Python test environment from backend/requirements.lock.
import assert from 'node:assert/strict'
import { execFileSync, spawn, spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { delimiter, dirname, join, resolve } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'

const repoRoot = fileURLToPath(new URL('../', import.meta.url))
const require = createRequire(join(repoRoot, 'frontend/package.json'))
const { chromium, expect: playwrightExpect } = require('@playwright/test')
const expect = playwrightExpect.configure({ timeout: 20_000 })
const mainRoot = String.raw`D:\WorkSpace\Impact-Trace-LLM`
const tinydb = resolve(process.env.TINYDB_REPO || join(mainRoot, 'data/local/tinydb'))
const output = resolve(process.env.PPT_SCREENSHOT_DIR || join(mainRoot, 'reports/generated/ppt-assets/screenshots'))
const baseRef = '8a2dc204'
const headRef = '76d21d26'

function findPython() {
  if (process.env.IMPACT_PYTHON) return process.env.IMPACT_PYTHON
  const git = spawnSync('git', ['rev-parse', '--git-common-dir'], { cwd: repoRoot, encoding: 'utf8' })
  const roots = [repoRoot]
  if (git.status === 0) roots.push(dirname(resolve(repoRoot, git.stdout.trim())))
  const venv = roots.flatMap(root => [join(root, '.venv/Scripts/python.exe'), join(root, '.venv/bin/python')])
  return venv.find(existsSync) || (spawnSync('python', ['--version']).status === 0 ? 'python' : 'python3')
}

function browserOptions() {
  const executablePath = process.env.PLAYWRIGHT_EXECUTABLE_PATH
  if (executablePath) return { executablePath }
  const edge = process.platform === 'win32' && ['ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA']
    .some(key => process.env[key] && existsSync(join(process.env[key], 'Microsoft/Edge/Application/msedge.exe')))
  return { channel: process.env.PLAYWRIGHT_CHANNEL || (edge ? 'msedge' : undefined) }
}

const python = findPython()

function prepareCopy(root) {
  const copy = join(root, 'tinydb-review')
  const run = (cwd, command, args) => execFileSync(command, args, {
    cwd, encoding: 'utf8', windowsHide: true,
    env: {
      ...process.env, GIT_OPTIONAL_LOCKS: '0', PYTEST_DISABLE_PLUGIN_AUTOLOAD: '1',
      COVERAGE_FILE: join(root, '.coverage'), IMPACT_LLM_API_KEY: '',
    },
  }).trim()
  const bundle = join(root, 'tinydb.bundle')
  run(tinydb, 'git', ['bundle', 'create', bundle, 'HEAD'])
  run(root, 'git', ['clone', '--quiet', '--no-checkout', bundle, copy])
  const git = (...args) => run(copy, 'git', ['-c', 'core.autocrlf=false', ...args])
  git('checkout', '-qb', 'fix/unique-doc-ids', headRef)
  const head = git('rev-parse', 'HEAD')
  const base = git('rev-parse', baseRef)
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
    '--cov=tinydb', '--cov-branch', `--cov-report=xml:${report}`))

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
  git('add', '--', table, tests)
  git('-c', 'user.name=Developer', '-c', 'user.email=developer@example.test', '-c', 'commit.gpgsign=false',
    'commit', '-qm', 'Deduplicate requested document IDs before updates')
  const aiHead = git('rev-parse', 'HEAD')

  // A follow-up fix stays uncommitted for the Git pane. All writes target the clone.
  edit(table, ids, `# Remove each document once, preserving the requested order.
            ${unique}`)
  edit(tests, 'def test_remove_ids_mixed', `def test_remove_ids_repeated(db: TinyDB):
    assert db.remove(doc_ids=[2, 99, 2, 1]) == [2, 1]
    assert len(db) == 1


def test_remove_ids_mixed`)
  git('add', '--', table)
  return { copy, base, head, aiHead, report, passed: passed[1] }
}

// Bind a private loopback port before reporting it to Node. Let uvicorn release SQLite
// itself on shutdown, including on Windows where the venv launcher has a child process.
function startServer(root) {
  const child = spawn(python, ['-B', '-c', `
from pathlib import Path
from threading import Thread
from time import sleep
import sys, uvicorn
from backend.app.bootstrap import bootstrap

root = Path(sys.argv[1])
bootstrap(credential_file=root / 'demo-credentials.txt')
config = uvicorn.Config('backend.app.main:create_app', factory=True, host='127.0.0.1', port=0, log_level='warning')
server = uvicorn.Server(config)
sock = config.bind_socket()
(root / 'port').write_text(str(sock.getsockname()[1]))

def watch_stop():
    while not (root / 'stop').exists():
        sleep(0.1)
    server.should_exit = True

Thread(target=watch_stop, daemon=True).start()
server.run(sockets=[sock])
`, root], {
    cwd: repoRoot, windowsHide: true, stdio: 'inherit',
    env: {
      ...process.env, IMPACT_DATABASE_URL: `sqlite:///${join(root, 'screens.db').replaceAll('\\', '/')}`,
      IMPACT_REPOSITORY_ROOTS: [dirname(tinydb), root].join(delimiter),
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
          const url = `http://127.0.0.1:${readFileSync(port, 'utf8')}`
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

async function post(page, path, data) {
  const response = await page.request.post('/api' + path, {
    headers: { 'X-Requested-With': 'ImpactTrace' }, data,
  })
  if (!response.ok()) throw new Error(`${path}: ${response.status()} ${await response.text()}`)
  return response.json()
}

async function frames(page) {
  await page.evaluate(async () => {
    await document.fonts.ready
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))
  })
}

async function align(page, locator, offset = 65) {
  await frames(page)
  await locator.evaluate((element, y) => window.scrollBy(0, element.getBoundingClientRect().top - y), offset)
}

// Drag the real shared camera to keep the modified branch readable in both panes.
async function focusChange(page, flow, target, xFraction) {
  await align(page, flow)
  const canvas = await flow.locator('[data-revision="base"] svg').boundingBox()
  const node = await target.boundingBox()
  const x = canvas.x + canvas.width * xFraction
  const y = canvas.y + canvas.height * 0.39
  const dx = x - (node.x + node.width / 2)
  const dy = y - (node.y + node.height / 2)
  const startX = canvas.x + canvas.width * (dx > 0 ? 0.08 : 0.78)
  const startY = canvas.y + canvas.height * (dy > 0 ? 0.1 : 0.9)
  await page.mouse.move(startX, startY)
  await page.mouse.down()
  await page.mouse.move(startX + dx, startY + dy, { steps: 8 })
  await page.mouse.up()
  await expect(target).toBeInViewport()
}

async function capture(browser, baseURL, root, data) {
  const page = await browser.newPage({
    baseURL, viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2,
    locale: 'zh-CN', colorScheme: 'light', reducedMotion: 'reduce',
  })
  page.setDefaultTimeout(20_000)
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  const pending = new Set()
  page.on('request', request => { if (request.url().startsWith(baseURL + '/api/')) pending.add(request) })
  page.on('requestfinished', request => pending.delete(request))
  page.on('requestfailed', request => pending.delete(request))
  async function settled() {
    await frames(page)
    await expect.poll(() => pending.size).toBe(0)
    await frames(page)
  }
  const button = name => page.getByRole('button', { name, exact: true })
  const files = []
  async function shot(name) {
    await page.mouse.move(1, 1)
    await settled()
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
    await expect(page.locator('[role="status"]').filter({ hasText: /正在|加载中/ })).toHaveCount(0)
    await expect(page.getByRole('alert')).toHaveCount(0)
    const path = join(output, name)
    const png = await page.screenshot({ path, animations: 'disabled', caret: 'hide', scale: 'device' })
    const dimensions = [png.readUInt32BE(16), png.readUInt32BE(20)]
    assert.equal(png.toString('hex', 0, 8), '89504e470d0a1a0a')
    assert.deepEqual(dimensions, files.length === 9 ? [780, 1688] : [2880, 1800])
    assert(png.length > 10_000, `${name} 内容过少`)
    assert.deepEqual(errors, [])
    files.push(name)
    console.log(`${name}  ${dimensions.join(' × ')}  ${Math.round(png.length / 1024)} KiB`)
  }

  await page.goto('/')
  await expect(page.getByRole('heading', { name: '登录代码审阅工作台' })).toBeVisible()
  await shot('01-login.png')
  const credentials = Object.fromEntries(readFileSync(join(root, 'demo-credentials.txt'), 'utf8')
    .trim().split(/\r?\n/).map(line => line.split(': ')))
  await page.getByLabel('用户名').fill('developer')
  await page.getByLabel('密码').fill(credentials.developer)
  await button('登录').click()
  await expect(button('+ 接入仓库')).toBeEnabled()
  await expect(page.locator('.ai-status-btn')).toHaveText('AI 模型 · 未配置')
  const users = await (await page.request.get('/api/users/assignable')).json()
  const reviewer_id = users.find(user => user.username === 'reviewer').id
  const project = await post(page, '/projects', { name: 'TinyDB', repository_path: tinydb, reviewer_id })
  await page.reload()
  const topology = page.locator('.architecture-view')
  const drillTinyDB = async () => {
    const footer = topology.locator('.topology-node[data-id="tinydb"] .topology-drill')
    await expect(footer).toHaveAccessibleName(/进入内部 · \d+ 个子域/)
    await footer.click()
    await expect(topology.locator('.topology-level')).toHaveText('子域结构')
    const crumbs = topology.getByRole('navigation', { name: '拓扑层级' }).getByRole('button')
    await expect(crumbs).toHaveCount(2)
    await expect(crumbs.last()).toHaveAttribute('aria-current', 'location')
  }
  await drillTinyDB()
  await expect(topology.locator('.topology-edge path').first()).toBeVisible()
  await button('适应画布').click()
  await shot('02-topology-overview.png')

  const analysis = await post(page, `/projects/${project.id}/analyses`, {
    task_type: 'commit_compare', title: 'TinyDB · 更新和删除时跳过缺失的文档 ID',
    base_ref: baseRef, head_ref: headRef, use_llm: false,
  })
  assert.equal(analysis.base_sha, data.base)
  assert.equal(analysis.head_sha, data.head)
  assert.notEqual(analysis.status, 'failed', analysis.error_message)
  await page.goto(`/#/projects/${project.id}/pulls/${analysis.id}`)
  await button('前后流程图 Diff').click()
  const flow = page.locator('.flow-diff-canvas').filter({ has: page.getByText('Table.update', { exact: true }) })
  const graphButton = name => flow.getByRole('button', { name, exact: true })
  const target = flow.locator('[data-revision="head"] .flow-card').filter({ hasText: 'updated_ids: List[int] = []' })
  await graphButton('适应画布').click()
  await target.click()
  await expect(page).toHaveURL(`/#/projects/${project.id}/code`)
  await expect(page.getByLabel('切换分支或版本')).toHaveValue(data.head)
  const highlighted = page.locator('.code-line-row.highlighted')
  await expect(highlighted).toContainText('updated_ids: List[int] = []')
  await highlighted.locator('.line-add').click()
  await button(/^问题批注/).click()
  await button('+ 新建批注').click()
  await page.locator('[name="noteKind"]').selectOption('note')
  await page.locator('[name="noteTitle"]').fill('新增逻辑 · 只返回实际更新的 ID')
  await page.locator('[name="noteContent"]').fill(
    '新版先保存请求列表，再在写入时筛选仍存在的文档。若所有 ID 都已失效，update 返回空列表，upsert 会转入插入分支。')
  await button('保存批注').click()
  await expect(page.locator('.drawer-note')).toContainText('只返回实际更新的 ID')
  await page.evaluate(() => window.scrollTo(0, 0))
  await expect(highlighted).toBeInViewport()
  await shot('03-code-explorer.png')

  await button('← 返回合并请求').click()
  await expect(page).toHaveURL(`/#/projects/${project.id}/pulls/${analysis.id}`)
  const caller = page.locator('.pr-caller').filter({ hasText: 'Table.update → Table.upsert' })
  await expect(caller.locator('.badge')).toHaveText('自身也有改动')
  await expect(page.locator('.topology-card.changed')).toContainText('1 个改动文件')
  // Limit empty canvas space and, later, the long test list for a single slide.
  // Only viewport heights change. All labels, rows and graph nodes come from the app.
  const compactCanvas = await page.addStyleTag({ content: '.pr-section .topology-svg { height: 210px }' })
  await align(page, page.locator('.pr-detail-heading'))
  await expect(caller).toBeInViewport({ ratio: 1 })
  await shot('04-tinydb-impact.png')
  await compactCanvas.evaluate(style => style.remove())

  await button('前后流程图 Diff').click()
  await graphButton('前后对照').click()
  await expect(flow.locator('svg.flow-svg')).toHaveCount(2)
  for (const side of ['base', 'head']) {
    await expect(flow.locator(`[data-revision="${side}"] .flow-edge path`).first()).toHaveAttribute('d', /^M /)
  }
  const oldIds = flow.locator('[data-revision="base"] .flow-card').filter({ hasText: 'updated_ids = list(doc_ids)' })
  await focusChange(page, flow, oldIds, 0.83)
  await expect(target).toBeInViewport()
  await shot('05-flow-diff-compare.png')

  await graphButton('旧图标红').click()
  await expect(flow).toHaveAttribute('data-mode', 'old_marked')
  await expect(flow.locator('.flow-node.status-modified').first()).toBeVisible()
  await expect(flow.locator('.flow-edge.status-deleted').first()).toBeVisible()
  const added = flow.locator('.flow-notes')
  if (await added.count()) {
    await focusChange(page, flow, added.first(), 0.4)
  } else {
    // Some analyzer versions mark both new statements as ambiguous. Show the real
    // developer's line note in that case, without injecting any graph annotations.
    console.warn('Table.update 未生成 addedAfterNotes，使用第 3 张中保存的源码批注。')
    await focusChange(page, flow, oldIds, 0.52)
    await button(/^问答与批注/).click()
    await button(/^问题批注/).click()
    await expect(page.locator('.drawer-note')).toContainText('只返回实际更新的 ID')
  }
  await shot('06-flow-diff-old-marked.png')
  if (await page.locator('.inspector-drawer').count()) await button('关闭详情抽屉').click()

  await button('检查与覆盖率').click()
  const form = page.getByRole('form', { name: '导入覆盖率报告' })
  await expect(form.getByLabel('绑定提交 SHA')).toHaveValue(data.head)
  await form.getByLabel('选择本地文件').setInputFiles(data.report)
  await expect(form.getByRole('status')).toHaveText('已加载 coverage.xml')
  await form.getByLabel('报告来源').fill('pytest · test_update_ids / test_remove_ids')
  await form.getByLabel('统计范围').fill('tinydb/ · 指定 ID 的更新和删除')
  await form.getByLabel('报告格式').selectOption('cobertura_xml')
  await form.getByRole('button', { name: '导入覆盖率报告' }).click()
  await expect(page.getByText('版本匹配', { exact: true })).toBeVisible()
  await expect(page.locator('.uncovered .code-chip').first()).toBeVisible()
  await expect(page.locator('.test-link').first()).toBeVisible()
  await expect(page.locator('.suggestions li').first()).toBeVisible()
  const compactTests = await page.addStyleTag({ content: '.checks-view .test-list { max-height: 126px; overflow-y: auto }' })
  await page.getByText('test_update_ids_missing', { exact: true }).evaluate(node => {
    node.closest('li').scrollIntoView({ block: 'start' })
  })
  await align(page, page.locator('.checks-view'))
  await expect(page.locator('.diagnostic-counts')).toBeInViewport()
  await shot('07-checks-coverage.png')
  await compactTests.evaluate(style => style.remove())

  const writable = await post(page, '/projects', { name: 'TinyDB · 开发副本', repository_path: data.copy, reviewer_id })
  const task = await post(page, `/projects/${writable.id}/analyses`, {
    task_type: 'ai_change', base_ref: data.head, head_ref: data.aiHead, use_llm: false,
    title: 'Table.update · 重复的文档 ID 只处理一次',
    user_prompt: '调用 update 时，重复 ID 只更新一次，返回值保留首次出现的顺序。继续跳过缺失 ID，并补充回归用例。',
    raw_log: [
      '01  读取 tinydb/table.py，定位 doc_ids 分支。',
      '02  用 dict.fromkeys 按原顺序去重，补充重复与缺失 ID 混合用例。',
      `03  pytest -k test_update_ids_repeated，${data.passed} 项通过。`,
    ].join('\n'),
    raw_log_source: '本地脚本 · Git 副本与 pytest 输出', missing_stages: '未执行全量回归和性能测试。',
  })
  assert.notEqual(task.status, 'failed', task.error_message)
  await page.goto(`/#/projects/${writable.id}/pulls/${task.id}`)
  // Re-read the project list after registering the clone through the API.
  await page.reload()
  await expect(page.locator('.pr-log')).toContainText('dict.fromkeys')
  async function switchTo(user) {
    // Signing refreshes the task list. Finish requests made with the previous cookie.
    await settled()
    await page.getByLabel('快速切换账号').selectOption({ label: user })
    await expect(page.locator('.user-chip')).toContainText(user)
    await expect(page.locator('.pr-log')).toContainText('dict.fromkeys')
  }
  async function sign(role, verdict, comment, reason) {
    await switchTo(role)
    await button('审阅签署').click()
    await page.getByLabel('审阅结论').selectOption(verdict)
    await page.getByLabel('测试结果').selectOption('not_run')
    await page.getByLabel('审阅意见').fill(comment)
    await page.getByLabel('未执行原因').fill(reason)
    await button('提交审阅').click()
    await expect(page.locator('.pr-review').first()).toContainText(comment)
  }
  await sign('reviewer', 'attention', '更新路径已按首次出现的顺序去重，建议删除路径同步处理重复 ID。',
    '已核对差异和开发者的测试记录，本轮未独立复跑。')
  await sign('admin', 'approved', '更新逻辑符合任务要求，删除路径的改动单独提交。',
    '本轮复核仅检查变更范围，沿用开发者的定向测试结果。')
  await switchTo('developer')
  await button(/^审核与测试/).click()
  await expect(page.locator('.pr-review strong')).toHaveText(['admin', 'reviewer'])
  await expect(page.locator('.pr-review .badge-amber')).toHaveText(['手动记录，平台未执行', '手动记录，平台未执行'])
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  await expect(page.locator('.pr-log')).toBeInViewport({ ratio: 1 })
  await expect(page.locator('.pr-review').last()).toBeInViewport({ ratio: 1 })
  await shot('08-ai-change-and-review.png')

  await button('提交与分支').click()
  await page.getByLabel('提交说明').fill('删除文档前按顺序去重，避免重复 ID 导致二次删除')
  await expect(page.locator('.git-right .diff-line.add').last()).toContainText('dict.fromkeys')
  await expect(page.locator('.git-left .git-fname')).toHaveText(['tinydb/table.py', 'tests/test_tinydb.py'])
  await page.evaluate(() => window.scrollTo(0, 0))
  await shot('09-git-and-admin.png')

  await page.setViewportSize({ width: 390, height: 844 })
  await button('TinyDB').click()
  await drillTinyDB()
  await button('纵向 TB').click()
  await button('适应画布').click()
  await page.evaluate(() => window.scrollTo(0, 0))
  await expect(topology.locator('.topology-svg')).toBeInViewport()
  await expect(page.getByRole('navigation', { name: '仓库视图' })).toBeInViewport()
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), '移动端横向溢出')
  await shot('10-mobile-responsive.png')
  assert.equal(files.length, 10)
  await page.close()
  assert.deepEqual(errors, [])
  console.log(`已保存 ${files.length} 张实机截图到 ${output}`)
}

async function main() {
  assert(existsSync(join(repoRoot, 'frontend/dist/index.html')), '请先在 frontend 中运行 npm run build')
  mkdirSync(output, { recursive: true })
  const root = mkdtempSync(join(tmpdir(), 'impact-ppt-'))
  let server, browser
  async function cleanup() {
    try { await browser?.close() }
    finally {
      await server?.close()
      rmSync(root, { recursive: true, force: true, maxRetries: 5 })
    }
  }
  let stopping
  const stop = () => stopping ??= cleanup()
  process.once('SIGINT', stop)
  process.once('SIGTERM', stop)
  try {
    const data = prepareCopy(root)
    server = startServer(root)
    const url = await server.ready()
    browser = await chromium.launch({ ...browserOptions(), headless: true, handleSIGINT: false, handleSIGTERM: false })
    await capture(browser, url, root, data)
  } finally {
    await stop()
  }
}

await main()
