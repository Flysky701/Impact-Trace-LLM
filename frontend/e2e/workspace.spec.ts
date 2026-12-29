import { expect, test as baseTest, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const root = process.env.IMPACT_E2E_ROOT!
const compareTitle = '批量更新时跳过缺失的文档'
const aiTitle = '记录更新与插入逻辑的调整'

function createRepository(dir: string) {
  const git = (...args: string[]) => execFileSync('git', ['-c', 'commit.gpgsign=false', ...args],
    { cwd: dir, encoding: 'utf8', windowsHide: true }).trim()
  git('init', '-q', '-b', 'main')
  git('config', 'user.name', 'Workspace Test')
  git('config', 'user.email', 'workspace@example.test')
  git('config', 'core.autocrlf', 'false')
  mkdirSync(join(dir, 'pkg'))
  mkdirSync(join(dir, 'tests'))
  writeFileSync(join(dir, 'pkg/storage.py'), `from dataclasses import dataclass


@dataclass
class Document:
    id: int
    value: str
`)
  const original = `from pkg.storage import Document


class Table:
    def __init__(self):
        self.rows = {1: Document(1, "initial")}

    def update(self, value, doc_ids):
        updated = []
        for doc_id in doc_ids:
            self.rows[doc_id].value = value
            updated.append(doc_id)
        return updated

    def upsert(self, value, doc_id):
        return self.update(value, [doc_id])

    def update_multiple(self, changes):
        return [self.update(value, ids) for value, ids in changes]
`
  const path = join(dir, 'pkg/table.py')
  writeFileSync(path, original)
  writeFileSync(join(dir, 'tests/test_table.py'), `from pkg.table import Table


def test_update_existing():
    table = Table()
    assert table.update("new", [1]) == [1]
    assert table.rows[1].value == "new"
`)
  git('add', 'pkg', 'tests')
  git('commit', '-qm', 'Add document updates')
  const base = git('rev-parse', 'HEAD')
  git('branch', 'baseline', base)
  const modified = original
    .replace('for doc_id in doc_ids:', `for doc_id in doc_ids:
            if doc_id not in self.rows:
                continue`)
    .replace('return self.update(value, [doc_id])', `updated = self.update(value, [doc_id])
        if not updated:
            self.rows[doc_id] = Document(doc_id, value)
        return updated or [doc_id]`)
  writeFileSync(path, modified)
  git('commit', '-qam', 'Skip missing documents and insert on upsert')
  const head = git('rev-parse', 'HEAD')

  // Only the existing-ID path runs. The new guard is covered, its continue is not.
  const coverage = (...args: string[]) => execFileSync(process.env.IMPACT_PYTHON!, ['-B', '-m', 'coverage', ...args], {
    cwd: dir, windowsHide: true,
    env: { ...process.env, COVERAGE_FILE: join(dir, '.coverage'), PYTEST_DISABLE_PLUGIN_AUTOLOAD: '1' },
  })
  coverage('run', '--branch', '--include=pkg/*', '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests/test_table.py')
  const report = join(dir, 'coverage.xml')
  coverage('xml', '-o', report)
  const missed = modified.split('\n').findIndex(line => line.trim() === 'continue') + 1
  return { dir, base, head, report, missed }
}

const test = baseTest.extend<{ repo: ReturnType<typeof createRepository> }>({
  repo: async ({}, use) => {
    const dir = mkdtempSync(join(root, 'repo-'))
    try { await use(createRepository(dir)) }
    finally { rmSync(dir, { recursive: true, force: true, maxRetries: 5 }) }
  },
})

async function login(page: Page, role: 'developer' | 'reviewer') {
  const credentials = Object.fromEntries(readFileSync(join(root, 'demo-credentials.txt'), 'utf8')
    .trim().split(/\r?\n/).map(line => line.split(': ')))
  await expect(page.getByRole('heading', { name: '登录代码审阅工作台' })).toBeVisible()
  await expect(page.locator('.workspace-sidebar')).toHaveCount(0)
  await page.getByLabel('用户名').fill(role)
  await page.getByLabel('密码', { exact: true }).fill(credentials[role])
  await page.getByRole('button', { name: '登录', exact: true }).click()
  const card = page.locator('.workspace-sidebar .sidebar-user-card')
  await expect(card.locator('.user-name')).toHaveText(role)
  await expect(card.locator('.user-role')).toHaveText(role === 'developer' ? '开发者' : '审核者')
  expect((await card.innerText()).split(role)).toHaveLength(2)
  await expect(page.getByLabel('快速切换账号')).toHaveCount(0)
}

test('开发者分析固定提交、导入覆盖率并交由审核者签署', async ({ repo, page }) => {
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  const button = (name: string | RegExp) => page.getByRole('button', { name, exact: true })
  const revision = page.getByLabel('切换分支或版本')
  const highlighted = page.locator('.code-line-row.highlighted')
  const openDraft = async (mode: string, title: string) => {
    await button('新建分析').click()
    await button(mode).click()
    await page.getByLabel('基准 SHA').fill(repo.base)
    await page.getByLabel('目标 SHA').fill(repo.head)
    await page.getByLabel('任务标题').fill(title)
    await expect(page.getByLabel('创建时立即生成 AI 解读')).not.toBeChecked()
  }

  const sidebar = page.locator('.workspace-sidebar')
  const repos = sidebar.getByRole('navigation', { name: '仓库列表' })
  const views = page.getByRole('navigation', { name: '仓库视图' })
  const checkPageWidth = async () => {
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  }
  const checkDesktop = async () => {
    await expect(sidebar).toHaveCSS('width', '228px')
    await expect(button('接入仓库')).toBeInViewport({ ratio: 1 })
    await expect(repos.getByRole('button', { name: 'LimingjieDesktop' })).toHaveAttribute('aria-pressed', 'true')
    for (const area of [sidebar.locator('.sidebar-repos'), repos, repos.locator('.repo-item span'), page.locator('.workspace-topbar'), page.locator('.repo-name')]) {
      expect(await area.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true)
    }
    await expect(page.locator('.workspace-topbar')).toHaveCSS('height', '48px')
    await expect(views.getByRole('button')).toHaveCount(4)
    await checkPageWidth()
  }

  await test.step('登录并接入本地工作副本', async () => {
    await page.goto('/')
    await login(page, 'developer')
    await button('接入仓库').click()
    await button('本地工作副本').click()
    await page.getByLabel('仓库名称').fill('LimingjieDesktop')
    await page.getByLabel('工作副本路径').fill(repo.dir)
    await page.getByLabel('审核者（可选）').selectOption({ label: 'reviewer' })
    await button('确认接入').click()
    await expect(page.locator('.architecture-toolbar')).toContainText(repo.head.slice(0, 8))
  })

  await test.step('桌面和 940px 窗口保留完整仓库名和接入入口，折叠时主区占满窗口', async () => {
    await checkDesktop()
    await button('收起侧边栏').click()
    await expect(sidebar).toHaveCount(0)
    await expect(page.locator('.workspace-topbar')).toHaveCSS('width', '1440px')
    await button('展开侧边栏').click()
    await expect(sidebar).toBeVisible()
    await page.setViewportSize({ width: 940, height: 800 })
    await checkDesktop()
    await page.setViewportSize({ width: 1440, height: 900 })
  })

  await test.step('下钻到组件和数据字段', async () => {
    const crumbs = page.getByRole('navigation', { name: '拓扑层级' }).getByRole('button')
    const level = page.locator('.topology-level')
    await expect(crumbs).toHaveText(['全仓全景'])
    await expect(level).toHaveText('全仓模块')
    const footer = page.locator('[data-id="pkg"] .topology-drill')
    await expect(footer).toHaveAccessibleName(/进入内部 · \d+ 个子域/)
    await footer.click()
    await expect(crumbs).toHaveCount(2)
    await expect(level).toHaveText('子域结构')
    await expect(page.locator('.topology-drill').first()).toHaveAccessibleName(/展开内部 · \d+ 个文件/)
    await page.locator('.topology-title').first().dblclick()
    await expect(crumbs).toHaveCount(3)
    await expect(level).toHaveText('文件明细')
    await expect(crumbs.last()).toHaveAttribute('aria-current', 'location')
    await expect(page.locator('.inspector-drawer')).toHaveCount(0)
    await expect(page.locator('.topology-node[data-id="pkg/table.py"]')).toBeVisible()
    await expect(page.getByRole('heading', { name: '核心组件的执行流程' })).toBeVisible()
    await button('数据模型拓扑').click()
    const document = page.locator('.topology-node[data-id="pkg/storage.py::Document"]')
    await expect(document.locator('.topology-fields')).toContainText('id · 主键')
    await expect(document.locator('.topology-fields')).toContainText('value')
  })

  await test.step('全仓问答支持多行草稿并显示本地分析回答', async () => {
    await button(/^问答与批注/).click()
    await expect(page.locator('.inspector-drawer')).toHaveCSS('top', '48px')
    const composer = page.locator('textarea[name=drawerQuestion]')
    await expect(page.locator('.chat-welcome .prompt-chips button')).toHaveCount(3)
    await expect(button('发送')).toBeDisabled()
    await composer.fill('Table.update')
    await composer.press('Shift+Enter')
    await composer.pressSequentially('doc_ids')
    await expect(composer).toHaveValue('Table.update\ndoc_ids')
    await button('发送').click()
    await expect(page.locator('.chat-question p')).toHaveText('Table.update\ndoc_ids')
    await expect(page.locator('.chat-markdown')).not.toBeEmpty()
    await expect(composer).toHaveValue('')
    await button('关闭详情抽屉').click()
    await expect(page.locator('.inspector-drawer')).toHaveCount(0)
  })

  await test.step('切换分支并从源码行锚点打开固定版本', async () => {
    await button('代码仓库').click()
    await revision.selectOption('baseline')
    await button('pkg').click()
    await button('table.py').click()
    await expect(page.locator('.code-table')).toContainText('return self.update(value, [doc_id])')
    await revision.selectOption('main')
    await button('table.py').click()
    await expect(page.locator('.code-table')).toContainText('if doc_id not in self.rows:')
    await button(`标注第 ${repo.missed} 行`).click()
    await button('当前详情').click()
    await button(`pkg/table.py:L${repo.missed}`).click()
    await expect(revision).toHaveValue(repo.head)
    await expect(highlighted.locator('.code-cell')).toHaveText('continue')
  })

  await test.step('固定双提交对比保留同时发生修改的调用方', async () => {
    await button('合并请求').click()
    await openDraft('固定双提交对比', compareTitle)
    await button('创建分析').click()
    await expect(page.locator('.pr-versions code')).toHaveText([repo.base, repo.head])
    await expect(page.locator('.pr-detail-heading')).toContainText('历史双提交对比')
    const upsert = page.locator('.pr-caller').filter({ hasText: 'Table.update → Table.upsert' })
    await expect(upsert.locator('.badge')).toHaveText('自身也有改动')
    await expect(page.locator('.pr-caller').filter({ hasText: 'Table.update → Table.update_multiple' })).toBeVisible()
    await expect(page.locator('.topology-card.changed')).toContainText('直接改动')
    await expect.poll(() => page.locator('.topology-svg').evaluate(svg => {
      const viewport = svg.getBoundingClientRect()
      const nodes = [...svg.querySelectorAll('.topology-node')].map(node => node.getBoundingClientRect())
      const x = (Math.min(...nodes.map(node => node.left)) + Math.max(...nodes.map(node => node.right))) / 2
      const y = (Math.min(...nodes.map(node => node.top)) + Math.max(...nodes.map(node => node.bottom))) / 2
      return Math.hypot(x - viewport.left - viewport.width / 2, y - viewport.top - viewport.height / 2)
    })).toBeLessThan(1)
  })

  await test.step('对照控制流、标红与原始旧图，并从旧图跳转到基准源码', async () => {
    await button('前后流程图 Diff').click()
    const flow = page.locator('.flow-diff-canvas').filter({ has: page.getByText('Table.update', { exact: true }) })
    await flow.getByRole('button', { name: '前后对照' }).click()
    await expect(flow).toHaveAttribute('data-mode', 'compare')
    for (const side of ['base', 'head']) {
      const svg = flow.locator(`[data-revision="${side}"] svg.flow-svg`)
      await expect(svg.locator('.flow-node .flow-card').first()).toBeVisible()
      await expect(svg.locator('.flow-edge path').first()).toHaveAttribute('d', /^M /)
    }
    await expect(flow.locator('.kind-branch.status-added')).toContainText('doc_id not in self.rows')
    await flow.getByRole('button', { name: '旧图标红' }).click()
    await expect(flow).toHaveAttribute('data-mode', 'old_marked')
    await expect(flow.locator('svg.flow-svg')).toHaveCount(1)
    await expect(flow.locator('.flow-notes').first()).toContainText('此处后续新增')
    await flow.getByRole('button', { name: '原始旧图' }).click()
    await expect(flow).toHaveAttribute('data-mode', 'base_raw')
    await expect(flow.locator('.flow-notes, .flow-status')).toHaveCount(0)
    await flow.getByRole('button', { name: '适应画布' }).click()
    const report = page.url()
    await flow.locator('.kind-loop .flow-card').click()
    await expect(page).toHaveURL(report.replace(/\/pulls\/\d+$/, '/code'))
    await expect(revision).toHaveValue(repo.base)
    await expect(highlighted.first()).toContainText('for doc_id in doc_ids:')
    await page.goBack()
    await expect(page).toHaveURL(report)
    await expect(page.locator('.pr-detail-heading')).toContainText(compareTitle)
    await page.goForward()
    await expect(revision).toHaveValue(repo.base)
    await expect(highlighted.first()).toContainText('for doc_id in doc_ids:')
    await button('返回合并请求').click()
  })

  await test.step('导入实测 Cobertura 报告，导出两种附件并定位未覆盖行', async () => {
    await button('检查与覆盖率').click()
    const form = page.getByRole('form', { name: '导入覆盖率报告' })
    await expect(form.getByLabel('绑定提交 SHA')).toHaveValue(repo.head)
    await form.getByLabel('报告格式').selectOption('cobertura_xml')
    await form.getByLabel('选择本地文件').setInputFiles(repo.report)
    await expect(form.getByRole('status')).toHaveText('已加载 coverage.xml')
    await form.getByRole('button', { name: '导入覆盖率报告' }).click()
    await expect(page.getByRole('region', { name: '覆盖率', exact: true }).locator('.badge')).toHaveText('版本匹配')
    const metric = page.locator('.metrics > div').filter({ hasText: '变更可执行行覆盖率' })
    await expect(metric.locator('strong')).toHaveText(/^[1-9]\d?\.\d%$/)
    await expect(page.locator('.report-meta')).toContainText(repo.head)
    await expect(page.getByRole('region', { name: '仓库已有测试线索' }).locator('.test-link')).toContainText('tests/test_table.py')
    await expect(page.getByRole('region', { name: '模型建议新增/补充测试' }).locator('.suggestions li').first()).toBeVisible()
    for (const [label, format, suffix] of [['Markdown', 'markdown', '.md'], ['JSON', 'json', '.json']]) {
      const response = page.waitForResponse(res => res.url().endsWith(`/export?format=${format}`))
      await button(`导出 ${label}`).click()
      const file = await response
      expect(file.status()).toBe(200)
      const disposition = await file.headerValue('content-disposition')
      expect(disposition).toMatch(/^attachment;/)
      expect(disposition).toContain(suffix)
    }
    await page.locator('.uncovered').getByTitle(`pkg/table.py:L${repo.missed}`).click()
    await expect(revision).toHaveValue(repo.head)
    await expect(highlighted.locator('.code-cell')).toHaveText('continue')
  })

  await test.step('记录 AI 操作材料并验证开发者只读审核区', async () => {
    await button('合并请求').click()
    await openDraft('AI 修改记录', aiTitle)
    const prompt = '更新时跳过不存在的文档，未命中时由 upsert 插入。'
    const log = '读取 pkg/table.py\n修改 Table.update 和 Table.upsert\n运行 tests/test_table.py'
    await page.getByLabel('用户原始修改要求').fill(prompt)
    await page.getByLabel('原始操作或对话记录').fill(log)
    await page.getByLabel('记录来源').fill('开发者本地操作记录')
    await page.getByLabel('缺失阶段说明').fill('未保留需求讨论')
    await button('创建分析').click()
    const record = page.getByRole('region', { name: 'AI 修改原始记录' })
    await expect(record.locator('.pr-form-refs p')).toHaveText([prompt, log, '开发者本地操作记录', '未保留需求讨论'])
    await button(/^审核与测试/).click()
    await expect(page.getByText(/开发者不可提交审核结论/)).toBeVisible()
    await expect(button(/^(审阅签署|提交审阅)$/)).toHaveCount(0)
  })

  await test.step('审核者无分析和导入权限，须说明未执行原因，签署后刷新保留历史', async () => {
    await button('退出').click()
    const configRequests: string[] = []
    page.on('request', request => {
      if (request.url().endsWith('/api/config')) configRequests.push(request.url())
    })
    await login(page, 'reviewer')
    await button('合并请求').click()
    const task = page.locator('.pr-list-item').filter({ hasText: aiTitle })
    await expect(task).toBeVisible()
    await expect(button('新建分析')).toHaveCount(0)
    await task.click()
    await button('检查与覆盖率').click()
    await expect(page.locator('.report-meta')).toContainText(repo.head)
    await expect(button(/导入覆盖率报告|收起导入表单|重新分析/)).toHaveCount(0)
    await expect(page.locator('.import-form')).toHaveCount(0)
    await button('审阅签署').click()
    const comment = '请补充缺失编号的回归用例。'
    const reason = '本次只核对源码和开发者导入的覆盖率，尚未复跑测试。'
    await page.getByLabel('审阅结论').selectOption('attention')
    await page.getByLabel('审阅意见').fill(comment)
    await page.getByLabel('测试结果').selectOption('not_run')
    await expect(button('提交审阅')).toBeDisabled()
    await page.getByLabel('未执行原因').fill(reason)
    await button('提交审阅').click()
    const review = page.locator('.pr-review')
    await expect(review).toContainText('手动记录，平台未执行')
    await expect(review.locator('strong')).toHaveText('reviewer')
    await expect(review.locator('p')).toHaveText([comment, reason])
    await page.reload()
    await expect(page.locator('.pr-detail-heading')).toContainText('审阅 · 需关注')
    await button(/^审核与测试\s*1$/).click()
    await expect(review.locator('p')).toHaveText([comment, reason])
    await expect(review.getByText('未执行', { exact: true })).toBeVisible()
    expect(configRequests).toEqual([])
  })

  await test.step('退出后以开发者重新登录，进入同一合并请求验证冻结状态', async () => {
    await button('退出').click()
    await login(page, 'developer')
    await button('合并请求').click()
    await page.locator('.pr-list-item').filter({ hasText: aiTitle }).click()
    await expect(page.getByText('报告已审核冻结，请点击重新分析生成新任务')).toBeVisible()
    await expect(button('AI 解读')).toBeDisabled()
    await expect(button('基于此任务重新分析（重试）')).toBeEnabled()
  })

  await test.step('移动端顶栏与标题在首屏，侧边栏可通过遮罩和选择仓库关闭', async () => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.evaluate(() => window.scrollTo(0, 0))
    await expect(sidebar).toHaveCount(0)
    await expect(views).toBeInViewport({ ratio: 1 })
    await expect(views.getByRole('button')).toHaveCount(4)
    await expect(page.getByRole('main').getByRole('heading', { name: new RegExp(aiTitle) })).toBeInViewport({ ratio: 1 })
    await checkPageWidth()
    const backdrop = page.locator('.sidebar-backdrop')
    await button('展开侧边栏').click()
    await expect(sidebar).toBeInViewport({ ratio: 1 })
    await expect(button('接入仓库')).toBeVisible()
    await backdrop.click()
    await expect(sidebar).toHaveCount(0)
    await button('展开侧边栏').click()
    await repos.getByRole('button', { name: 'LimingjieDesktop' }).click()
    await expect(sidebar).toHaveCount(0)
    await expect(backdrop).toHaveCount(0)
    await expect(page.locator('.architecture-toolbar')).toContainText(repo.head.slice(0, 8))
    await checkPageWidth()
  })
  expect(errors).toEqual([])
})
