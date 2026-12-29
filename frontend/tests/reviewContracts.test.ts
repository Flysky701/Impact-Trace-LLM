import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api, type AnalysisDetail, type ChecksPayload } from '../src/api'
import App from '../src/App.vue'
import ChecksView from '../src/components/ChecksView.vue'
import OverviewView from '../src/components/OverviewView.vue'
import ReviewView from '../src/components/ReviewView.vue'
import { anchor, appPath, lineNote, topology } from './topologyFixture'

vi.mock('../src/api', async original => ({ ...await original<typeof import('../src/api')>(), api: vi.fn() }))
const request = vi.mocked(api)
enableAutoUnmount(afterEach)
beforeEach(() => { request.mockReset() })
afterEach(() => window.history.replaceState(null, '', '/'))

const base = 'a'.repeat(40)
const head = 'b'.repeat(40)
const diagnostics: ChecksPayload['diagnostics'] = {
  changedFileCount: 1, changedFlowCount: 0, impactCount: 0, parseErrorFiles: 0, parseErrorFilePaths: [],
  skippedFiles: [], unresolvedCallCount: 0, unresolvedCalls: [], truncated: false,
}
const task = {
  id: 7, project_id: 1, created_by: 1, task_type: 'commit_compare', title: '检查变更', user_prompt: '',
  base_ref: base, head_ref: head, base_sha: base, head_sha: head, status: 'completed', llm_status: 'not_requested',
  headline: '变更', diagnostics, review_count: 0, latest_verdict: null, created_at: 1, reviews: [], raw_log: '',
  result: {
    baseSha: base, headSha: head, headCommit: head, language: 'python', diagnostics,
    plainSummary: { mode: 'heuristic', model: '', headline: '变更', beforeVsAfter: '', testSuggestions: [],
      riskPoints: [{ title: '检查空值', detail: '核对调用方', anchors: [anchor] }] },
    flowComparisons: [], impactRadius: [],
    fileChanges: [{ path: appPath, status: 'modified', additions: 1, deletions: 1, diff: '@@ -2 +2 @@\n-old()\n+new()' }],
  },
} satisfies AnalysisDetail
const checks: ChecksPayload = {
  task_id: task.id, base_sha: base, head_sha: head, diagnostics, suggestedTests: [], existingTests: [],
  coverage: {
    status: 'not_applicable', statusLabel: '不适用', reason: '', report: null, overallLineRate: null,
    overallBranchRate: null, changedLineRate: null, changedExecutableCount: 0, changedCoveredCount: 0,
    uncoveredFiles: [], missingFiles: [],
  },
}

async function click(wrapper: VueWrapper, text: string) {
  const button = wrapper.findAll('button').find(item => item.text().startsWith(text))
  expect(button, text).toBeDefined()
  await button!.trigger('click')
  await flushPromises()
}

async function openReview(detail: AnalysisDetail, payload = checks) {
  request.mockResolvedValueOnce(detail).mockResolvedValueOnce(payload)
  const wrapper = mount(ReviewView, { props: {
    projectId: 1, initialTaskId: task.id, canWrite: true, canReview: true, llmConfigured: true,
    commits: [], analyses: [detail],
  } })
  await flushPromises()
  return wrapper
}

it('预览已截断时仍显示 99/100 并能打开未覆盖的第 100 行', async () => {
  const lines = Array.from({ length: 100 }, (_, i) => i + 1)
  const file = { path: appPath, status: 'added' as const, additions: 100, deletions: 0, diffTruncated: true,
    changedHeadLines: lines, diff: '@@ -0,0 +1,100 @@\n' + lines.slice(0, 77).map(n => `+x = ${n}`).join('\n') }
  const wrapper = await openReview({ ...task, result: { ...task.result, fileChanges: [file] } }, {
    ...checks, coverage: { ...checks.coverage, status: 'matched', statusLabel: '版本匹配', changedLineRate: 99,
      changedExecutableCount: 100, changedCoveredCount: 99, uncoveredFiles: [{
        path: appPath, changedExecutableLines: lines, coveredChangedLines: lines.slice(0, 99),
        uncoveredChangedLines: [100], changedLineRate: 99,
      }] },
  })
  await click(wrapper, '文件差异')
  expect(wrapper.text()).toContain('差异过长，仅显示部分内容')
  await click(wrapper, '检查与覆盖率')
  expect(wrapper.get('.metrics strong').text()).toBe('99.0%')
  expect(wrapper.get('.metrics').text()).toContain('99 / 100 行')
  await click(wrapper, 'L100')
  expect(wrapper.emitted('openAnchor')).toEqual([[expect.objectContaining({ path: appPath, line: 100 }), head]])
})

it('工作区快照不预填 WORKTREE，也不显示导入按钮或无可执行行提示', async () => {
  const wrapper = await openReview({ ...task, head_sha: 'WORKTREE' }, { ...checks, head_sha: 'WORKTREE' })
  await click(wrapper, '检查与覆盖率')
  const view = wrapper.getComponent(ChecksView)
  expect(view.props('defaultRevision')).toBe('')
  expect(view.props('canImportCoverage')).toBe(false)
  expect(view.get('[aria-label="覆盖率"] .badge').text()).toBe('不适用')
  expect(view.text()).toContain('工作区预审快照不支持绑定覆盖率报告，请基于固定提交 SHA 或 PR 导入')
  expect(view.text()).not.toMatch(/没有可执行的变更行|导入覆盖率报告/)
  expect(view.find('[name=revision]').exists()).toBe(false)
})

it('没有可执行变更行时仍显示真实的整体零覆盖率', () => {
  const wrapper = mount(ChecksView, { props: { checks: {
    ...checks, coverage: { ...checks.coverage, overallLineRate: 0, overallBranchRate: 0 },
  } } })
  expect(wrapper.findAll('.metrics strong').map(metric => metric.text())).toEqual(['不适用', '0.0%', '0.0%'])
})

it('删除文件中的未解析调用跳到旧提交，新版及历史无版本调用跳到目标提交', async () => {
  const call = { caller: 'work', target: 'external', path: 'new.py', line: 12 }
  const wrapper = await openReview(task, { ...checks, diagnostics: {
    ...diagnostics, unresolvedCallCount: 3, unresolvedCalls: [
      { ...call, path: 'old.py', revision: 'base' }, { ...call, revision: 'head' }, { ...call, line: 16 },
    ],
  } })
  await click(wrapper, '检查与覆盖率')
  await click(wrapper, '展开未解析动态调用')
  for (const link of wrapper.findAll('.calls .code-chip')) await link.trigger('click')
  expect(wrapper.emitted('openAnchor')).toEqual([
    [expect.objectContaining({ path: 'old.py', line: 12 }), base],
    [expect.objectContaining({ path: 'new.py', line: 12 }), head],
    [expect.objectContaining({ path: 'new.py', line: 16 }), head],
  ])
})

it('分析失败且诊断为空时不宣称完成，也不能签署', async () => {
  const wrapper = await openReview({ ...task, status: 'failed', result: {} })
  expect(wrapper.text()).not.toContain('审阅签署')
  await click(wrapper, '检查与覆盖率')
  const panel = wrapper.get('[aria-label="静态解析与传播诊断"]')
  expect(panel.text()).toContain('分析失败，静态分析未完成')
  expect(panel.text()).not.toContain('静态分析已完成')
  await click(wrapper, '审核与测试')
  expect(wrapper.find('[name=reviewVerdict]').exists()).toBe(false)
})

it.each([{}, { parseErrorFiles: 1 }, { skippedFiles: [{ path: 'x.py', reason: '过大' }] }, { truncated: true }])(
  '解读失败时根据实际诊断区分静态分析缺口 %j', async gap => {
    const diag = { ...diagnostics, ...gap }
    const wrapper = await openReview({ ...task, status: 'partial', llm_status: 'failed',
      diagnostics: diag, result: { ...task.result, diagnostics: diag } })
    const complete = Object.keys(gap).length === 0
    expect(wrapper.text().includes('AI 解读失败，已完整保留静态分析结果')).toBe(complete)
    expect(wrapper.text().includes('部分文件无法纳入静态分析')).toBe(!complete)
  },
)

it('在检查页完成 AI 解读后重新请求并显示最新建议', async () => {
  const wrapper = await openReview(task, { ...checks, suggestedTests: ['旧建议'] })
  await click(wrapper, '检查与覆盖率')
  expect(wrapper.get('.suggestions').text()).toBe('旧建议')
  request.mockResolvedValueOnce({ ...task, llm_status: 'generated' })
    .mockResolvedValueOnce({ ...checks, suggestedTests: ['新增空值测试'] })
  await click(wrapper, 'AI 解读')
  expect(request.mock.calls.slice(-2)).toEqual([
    ['/projects/1/analyses/7/explain', 'POST'], ['/projects/1/analyses/7/checks'],
  ])
  expect(wrapper.get('.suggestions').text()).toBe('新增空值测试')
})

it.each(['edges', 'semanticEdges'])('无 onDelete 的外键从 %s 跳至定义所在的固定版本', async source => {
  const edge = { ...topology.dataGraph.edges[0], anchors: [anchor] }
  request.mockResolvedValueOnce({ ...topology, dataGraph: { ...topology.dataGraph, [source]: [edge] } })
  const wrapper = mount(OverviewView, { props: { projectId: 1 } })
  await flushPromises()
  await click(wrapper, '数据模型拓扑')
  await wrapper.get('.topology-edge[role=button]').trigger('click')
  expect(wrapper.emitted('openCode')).toEqual([[anchor, topology.commit]])
})

it.each(['collaborator', 'maintainer', 'viewer'])('审核者的 %s 权限只控制批注写入和签署', async access => {
  window.history.replaceState(null, '', '/#/projects/1/pulls/7')
  const writable = access !== 'viewer'
  request.mockImplementation(async path => {
    if (path === '/auth/me') return { id: 2, role: 'reviewer', username: 'review' }
    if (path === '/projects') return [{ id: 1, name: '样例', my_access: access }]
    if (path === '/config') return { mode: 'server', can_create_projects: false }
    if (path === '/ai/status') return { configured: true }
    if (path.endsWith('/analyses/7')) return task
    if (path.endsWith('/checks')) return checks
    if (path.endsWith('/notes')) return [lineNote]
    if (path.endsWith('/chats')) return { threads: [], active_thread: null }
    if (path.endsWith('/refs')) return { branches: [], tags: [] }
    if (path.endsWith('/git/status')) return { clean: true, staged: [], unstaged: [], untracked: [] }
    if (path.includes('/commits?')) return { revision: head, commits: [], total: 0 }
    if (path.includes('/files?')) return { revision: head, files: [{ path: appPath }] }
    if (path.includes('/source?')) return { revision: head, path: appPath, content: 'def run():\n    new()' }
    return []
  })
  const wrapper = mount(App)
  await flushPromises()
  expect(wrapper.text()).not.toMatch(/重新分析|AI 解读/)
  expect(wrapper.text().includes('审阅签署')).toBe(writable)
  expect(wrapper.text().includes('转为问题批注')).toBe(writable)
  if (writable) {
    await click(wrapper, '转为问题批注')
    expect(request).toHaveBeenCalledWith('/projects/1/notes', 'POST', expect.objectContaining({ task_id: 7, kind: 'issue' }))
  }
  await click(wrapper, '文件差异')
  expect(wrapper.find('[aria-label="标注新版第 2 行"]').exists()).toBe(writable)
  await click(wrapper, '检查与覆盖率')
  expect(wrapper.getComponent(ChecksView).props('canImportCoverage')).toBe(false)
  await click(wrapper, '影响与总览')
  await wrapper.get('.pr-risks .code-chip').trigger('click')
  await flushPromises()
  expect(wrapper.find('[aria-label="标注第 2 行"]').exists()).toBe(writable)
  await wrapper.get('[aria-label="查看第 2 行的 1 处批注"]').trigger('click')
  await click(wrapper, '问题批注')
  const drawer = wrapper.get('.inspector-drawer')
  expect(drawer.text()).toContain(lineNote.title)
  for (const label of ['新建批注', '编辑批注', '标记已解决', '删除']) {
    expect(drawer.text().includes(label)).toBe(writable)
  }
  if (writable) {
    await click(wrapper, '编辑批注')
    await wrapper.get('[name=noteContent]').setValue('已核对')
    await wrapper.get('form[aria-label=编辑批注]').trigger('submit')
    await flushPromises()
    expect(request).toHaveBeenCalledWith('/projects/1/notes/1', 'PATCH', {
      kind: lineNote.kind, title: lineNote.title, content: '已核对',
    })
    await click(wrapper, '标记已解决')
    await click(wrapper, '删除')
    expect(request).toHaveBeenCalledWith('/projects/1/notes/1', 'PATCH', { resolved: true })
    expect(request).toHaveBeenCalledWith('/projects/1/notes/1', 'DELETE')
  }
})
