import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import { api, ApiError, exportAnalysis, type AnalysisDetail, type ChecksPayload, type FlowComparison, type FlowGraphNode, type ReviewRecord } from '../src/api'
import ReviewView from '../src/components/ReviewView.vue'
import { anchor, appPath, topology } from './topologyFixture'

vi.mock('../src/api', async importOriginal => ({ ...await importOriginal<typeof import('../src/api')>(), api: vi.fn(), exportAnalysis: vi.fn() }))
const mockApi = vi.mocked(api)
const base = 'a'.repeat(40)
const head = 'b'.repeat(40)
const diagnostics = { changedFileCount: 1, changedFlowCount: 0, impactCount: 1, parseErrorFiles: 0 }
const removedPath = 'src/old.py'
const callerAnchor = { path: 'src/caller.py', line: 12, label: '调用候选', revision: 'base' as const }
const pr: AnalysisDetail = {
  id: 8, project_id: 1, created_by: 1, task_type: 'pull_request', title: '删除旧接口', user_prompt: '减少维护负担',
  base_ref: 'main', head_ref: head, base_sha: base, head_sha: head, status: 'completed', llm_status: 'not_requested',
  headline: '接口变更', diagnostics, review_count: 0, latest_verdict: null, created_at: 10, raw_log: '', reviews: [],
  result: {
    baseSha: base, headSha: head, headCommit: head, language: 'python', diagnostics,
    plainSummary: { mode: 'heuristic', model: '', headline: '接口变更', beforeVsAfter: '移除旧接口', riskPoints: [], testSuggestions: [] },
    flowComparisons: [], impactRadius: [],
    fileChanges: [{ path: removedPath, status: 'deleted', additions: 0, deletions: 1, diff: '@@ -10 +0,0 @@\n-old()\n' }],
    architectureImpact: [{
      moduleId: 'api', title: '入口模块', files: [removedPath],
      callers: [{
        id: 'caller', plainName: '旧调用者', symbolName: 'caller', moduleId: 'api',
        distance: 1, alsoChanged: false, chain: 'caller → old', reason: '', anchor: callerAnchor,
      }],
    }],
  },
}

function render(overrides: Partial<InstanceType<typeof ReviewView>['$props']> = {}) {
  return mount(ReviewView, {
    props: {
      projectId: 1, canWrite: true, currentUserId: 1, memberCount: 2, llmConfigured: false,
      analyses: [pr], commits: [],
      refsData: { current_branch: 'feature', head_sha: head, branches: [{ name: 'main', sha: base, short_sha: 'aaaaaaa', subject: '', date: '', current: false }], tags: [] },
      ...overrides,
    },
  })
}

beforeEach(() => { mockApi.mockReset(); vi.mocked(exportAnalysis).mockReset() })

it('opens a draft from Git without posting, then creates the PR only when submitted', async () => {
  const wrapper = render({ presetCompare: { base: 'main', head, title: pr.title } })
  expect(mockApi).not.toHaveBeenCalled()
  expect(wrapper.emitted('presetConsumed')).toHaveLength(1)
  expect(wrapper.get<HTMLSelectElement>('[name=headRef]').element.value).toBe(head)
  expect(wrapper.get('[name=headRef]').text()).not.toContain('WORKTREE')

  mockApi.mockResolvedValueOnce(pr)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/analyses', 'POST', {
    task_type: 'pull_request', title: pr.title, user_prompt: '', base_ref: 'main', head_ref: head, use_llm: false,
  })
  expect(wrapper.emitted('selectTask')?.at(-1)).toEqual([pr.id])
  expect(wrapper.text()).toContain('入口模块')
  expect(wrapper.text()).toContain('多人协作仓库需由其他协作者审阅签署')
  expect(wrapper.findAll('button').some(button => button.text() === '审阅签署')).toBe(false)
  wrapper.unmount()
})

it('opens deleted files and old call candidates at the common ancestor', async () => {
  mockApi.mockResolvedValueOnce(pr)
  const wrapper = render({ initialTaskId: pr.id })
  await flushPromises()
  const buttons = () => wrapper.findAll('button')
  await buttons().find(button => button.text().includes(callerAnchor.path))!.trigger('click')
  expect(wrapper.emitted('openAnchor')?.at(-1)).toEqual([callerAnchor, base])
  await buttons().find(button => button.text().startsWith('文件差异'))!.trigger('click')
  await buttons().find(button => button.text() === '查看旧版源码')!.trigger('click')
  expect(wrapper.emitted('openAnchor')?.at(-1)).toEqual([{ path: removedPath, line: 10, label: removedPath }, base])
  expect(wrapper.text()).not.toContain('查看新版源码')
  wrapper.unmount()
})

it('loads the remote branch choices without submitting the PR', async () => {
  const wrapper = render({ canFetch: true })
  await wrapper.findAll('button').find(b => b.text() === '新建分析')!.trigger('click')
  const current = wrapper.props().refsData!
  const result = { ...current, has_origin: true, remote_branches: [
    { ...current.branches[0], name: 'origin/feature', sha: head, short_sha: head.slice(0, 7) },
  ] }
  mockApi.mockResolvedValueOnce(result)
  await wrapper.findAll('button').find(b => b.text() === '同步远端分支')!.trigger('click')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledExactlyOnceWith('/projects/1/git/fetch', 'POST')
  expect(wrapper.emitted('refsUpdated')).toEqual([[result]])
  await wrapper.setProps({ refsData: result })
  expect(wrapper.get('[name=headRef] optgroup[label="远端分支"]').text()).toContain('origin/feature')
  wrapper.unmount()
})

it('shows the recorded verdict after a collaborator signs', async () => {
  const review: ReviewRecord = {
    id: 1, task_id: pr.id, author_id: 2, author_username: 'reviewer', verdict: 'needs_work',
    comment: '调用处仍需核对', test_status: 'not_run', test_notes: '缺少样例数据', created_at: 12,
  }
  mockApi.mockResolvedValueOnce(pr).mockResolvedValueOnce(review)
  const wrapper = render({ currentUserId: 2, initialTaskId: pr.id })
  await flushPromises()
  await wrapper.findAll('button').find(button => button.text() === '审阅签署')!.trigger('click')
  await wrapper.get('[name=reviewVerdict]').setValue(review.verdict)
  await wrapper.get('[name=reviewComment]').setValue(review.comment)
  expect(wrapper.get('.pr-form').text()).toContain('手动记录，平台未执行')
  await wrapper.get('[name=testNotes]').setValue('  ')
  await wrapper.get('form').trigger('submit')
  expect(mockApi).toHaveBeenCalledTimes(1)
  expect(wrapper.get('[type=submit]').attributes('disabled')).toBeDefined()
  await wrapper.get('[name=testNotes]').setValue(review.test_notes)
  for (const [state, label] of [['passed', '测试通过'], ['failed', '测试失败'], ['blocked', '受阻原因'], ['not_run', '未执行原因']]) {
    await wrapper.get('[name=testStatus]').setValue(state)
    const notes = wrapper.get<HTMLTextAreaElement>('[name=testNotes]')
    expect(notes.element.required).toBe(true)
    expect(notes.element.value).toBe(review.test_notes)
    expect(wrapper.get('.pr-form').text()).toContain(label)
  }
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenLastCalledWith('/projects/1/analyses/8/reviews', 'POST', {
    verdict: review.verdict, comment: review.comment, test_status: 'not_run', test_notes: review.test_notes,
  })
  expect(wrapper.text()).toContain(review.comment)
  expect(wrapper.get('.pr-review').text()).toContain('手动记录，平台未执行')
  expect(wrapper.text()).toContain('报告已审核冻结，请点击重新分析生成新任务')
  expect(wrapper.text()).toContain('需修改')
  expect(wrapper.emitted('analysesChanged')).toHaveLength(1)
  wrapper.unmount()
})

it('maps both revisions to the affected topology and converts an AI risk into a task-linked line note', async () => {
  const risk = { title: '确认空参数', detail: '检查无参数时的返回值', anchors: [anchor] }
  const impacted: AnalysisDetail = {
    ...pr, result: {
      ...pr.result,
      impactTopology: { changedL1: ['app'], affectedL1: ['ops'], changedL2: ['app/routes'], affectedL2: ['ops/jobs'], changedFiles: [appPath] },
      fileChanges: [{ path: appPath, status: 'modified', diff: '@@ -1,2 +1,2 @@\n keep\n-before\n+after\n', additions: 1, deletions: 1 }],
    },
  }
  const headTopology = { ...topology, l2: { ops: topology.l2.ops } }
  const analyzed = { ...impacted, result: { ...impacted.result, plainSummary: { ...pr.result.plainSummary, mode: 'llm', riskPoints: [risk] } } }
  mockApi.mockImplementation((async (path: string) => {
    if (path.includes('topology?')) return path.endsWith(head) ? headTopology : topology
    if (path.endsWith('/explain')) return analyzed
    if (path.endsWith('/notes')) return {}
    return impacted
  }) as typeof api)
  const wrapper = render({ initialTaskId: pr.id, llmConfigured: true })
  const button = (label: string) => wrapper.findAll('button').find(button => button.text() === label)!
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith(`/projects/1/topology?revision=${head}`)
  expect(mockApi).toHaveBeenCalledWith(`/projects/1/topology?revision=${base}`)
  expect(wrapper.get('[data-id=app]').text()).toContain('直接改动')
  expect(wrapper.get('[data-id=ops]').text()).toContain('波及影响')
  await button('子域层级 L2').trigger('click')
  await button('任务执行').trigger('click')
  expect(wrapper.text()).toContain('当前节点无对应的文件差异')
  await button('请求路由').trigger('click')
  expect(wrapper.text()).toContain('关联改动文件')
  await button(appPath).trigger('click')
  expect(wrapper.get('details.pr-diff').attributes('open')).toBeDefined()
  await wrapper.get('[aria-label="标注旧版第 2 行"]').trigger('click')
  expect(wrapper.emitted('inspect')?.at(-1)?.[0]).toMatchObject({ targetType: 'line', revision: base, lineNumber: 2, taskId: pr.id })
  await wrapper.get('[aria-label="标注新版第 2 行"]').trigger('click')
  expect(wrapper.emitted('inspect')?.at(-1)?.[0]).toMatchObject({ targetType: 'line', revision: head, lineNumber: 2 })
  await button('批注此文件').trigger('click')
  expect(wrapper.emitted('inspect')?.at(-1)?.[0]).toMatchObject({ targetType: 'file', filePath: appPath, lineNumber: 0 })
  await button('任务批注').trigger('click')
  expect(wrapper.emitted('inspect')?.at(-1)?.[0]).toMatchObject({ targetType: 'pr', taskId: pr.id })
  await button('影响与总览').trigger('click')
  await button('AI 解读').trigger('click')
  await flushPromises()
  await button('转为问题批注').trigger('click')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/notes', 'POST', {
    kind: 'issue', target_type: 'line', target_key: `${appPath}::2`, target_label: risk.title, title: risk.title,
    content: risk.detail, file_path: appPath, line_number: 2, task_id: pr.id,
  })
  expect(wrapper.emitted('notesChanged')).toHaveLength(1)
  expect(button('已转为问题批注').attributes('disabled')).toBeDefined()
  await wrapper.setProps({ canWrite: false })
  expect(button('已转为问题批注')).toBeUndefined()
  expect(button('AI 解读')).toBeUndefined()
  expect(button('审阅签署')).toBeUndefined()
  wrapper.unmount()
})

it('allows single-person signing and displays backend permission errors without losing the draft', async () => {
  const record: ReviewRecord = {
    id: 3, task_id: pr.id, author_id: 1, author_username: 'owner', verdict: 'approved',
    comment: '本地检查通过', test_status: 'passed', test_notes: '定向测试通过', created_at: 12,
  }
  mockApi.mockResolvedValueOnce(pr).mockRejectedValueOnce(new ApiError(403, '请由其他成员审阅。')).mockResolvedValueOnce(record)
  const wrapper = render({ memberCount: 1, initialTaskId: pr.id })
  await flushPromises()
  await wrapper.findAll('button').find(button => button.text() === '审阅签署')!.trigger('click')
  await wrapper.get('[name=reviewComment]').setValue(record.comment)
  await wrapper.get('[name=testStatus]').setValue(record.test_status)
  expect(wrapper.get('button[type=submit]').attributes('disabled')).toBeDefined()
  await wrapper.get('[name=testNotes]').setValue(record.test_notes)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(wrapper.get('[role=alert]').text()).toContain('无法签署')
  expect(wrapper.get('textarea').element.value).toBe(record.comment)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(wrapper.text()).toContain(record.test_notes)
  expect(wrapper.text()).toContain('测试通过')
  wrapper.unmount()
})

function action(wrapper: ReturnType<typeof render>, label: string) {
  const button = wrapper.findAll('button').find(item => item.text().startsWith(label))
  expect(button, label).toBeDefined()
  return button!
}

it('preserves a preset parent outside history and respects the absent origin, tag choices and AI flag', async () => {
  const parent = '1122334'
  const wrapper = render({ canFetch: true, presetCompare: { base: parent, head, title: '指定父提交' } })
  await wrapper.setProps({ refsData: {
    ...wrapper.props().refsData!, has_origin: false, tags: [{ name: 'release', short_sha: 'ffcc123', date: '' }],
  } })
  expect(wrapper.text()).toContain('当前仓库未配置远端 origin')
  expect(wrapper.text()).not.toContain('同步远端分支')
  expect(wrapper.get<HTMLSelectElement>('[name=baseRef]').element.value).toBe(parent)
  await wrapper.get('[name=headRef]').setValue('release')
  await wrapper.get('[name=useLlm]').setValue(true)
  mockApi.mockResolvedValueOnce(pr)
  await wrapper.get('.pr-form').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/analyses', 'POST', expect.objectContaining({
    task_type: 'pull_request', base_ref: parent, head_ref: 'release', use_llm: true,
  }))
  wrapper.unmount()
})

it.each([['5ac24bf', '6e0af13'], [base, base]])('compares pasted SHA values %s and %s even for an empty diff', async (left, right) => {
  const wrapper = render({ commits: [{ sha: head, short_sha: head.slice(0, 7), date: '', subject: '第一个提交' }] })
  await action(wrapper, '新建分析').trigger('click')
  await action(wrapper, '固定双提交对比').trigger('click')
  await wrapper.get('[name=headRefSelect]').setValue(head)
  expect(wrapper.get<HTMLInputElement>('[name=headRef]').element.value).toBe(head)
  await action(wrapper, '工作区预审').trigger('click')
  expect(wrapper.get<HTMLInputElement>('[name=baseRef]').element.value).toBe('HEAD')
  expect(wrapper.get<HTMLInputElement>('[name=headRef]').element.value).toBe('WORKTREE')
  expect(wrapper.text()).not.toContain('先暂存')
  await wrapper.get('[name=analysisTitle]').setValue('历史对比')
  await wrapper.get('[name=baseRef]').setValue('  ' + left)
  await wrapper.get('[name=headRef]').setValue(right)
  await wrapper.get('[name=useLlm]').setValue(true)
  expect(wrapper.get('[type=submit]').attributes('disabled')).toBeUndefined()
  mockApi.mockResolvedValueOnce({ ...pr, task_type: 'commit_compare' })
  await wrapper.get('.pr-form').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/analyses', 'POST', {
    task_type: 'commit_compare', title: '历史对比', base_ref: left, head_ref: right, user_prompt: '', use_llm: true,
  })
  wrapper.unmount()
})

it('records the original AI instructions and raw log independently of the later model explanation', async () => {
  const wrapper = render()
  await action(wrapper, '新建分析').trigger('click')
  await action(wrapper, 'AI 修改记录').trigger('click')
  await wrapper.get('[name=analysisTitle]').setValue('调整校验')
  await wrapper.get('[name=baseRef]').setValue('HEAD')
  expect(wrapper.text()).toContain('至少 4 位十六进制字符')
  await wrapper.get('[name=baseRef]').setValue(base)
  await wrapper.get('[name=headRef]').setValue(head)
  await wrapper.get('[name=userPrompt]').setValue(' ')
  expect(wrapper.get('[type=submit]').attributes('disabled')).toBeDefined()
  const log = 'read file\n  patch applied'
  await wrapper.get('[name=userPrompt]').setValue('保留原来的输入')
  await wrapper.get('[name=rawLog]').setValue(log)
  await wrapper.get('[name=rawLogSource]').setValue('Codex CLI')
  await wrapper.get('[name=missingStages]').setValue('缺少修改前对话')
  await wrapper.get('[name=useLlm]').setValue(true)
  const data = { task_type: 'ai_change', title: '调整校验', base_ref: base, head_ref: head, user_prompt: '保留原来的输入',
    raw_log: log, raw_log_source: 'Codex CLI', missing_stages: '缺少修改前对话', use_llm: true }
  mockApi.mockResolvedValueOnce({ ...pr, ...data })
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/analyses', 'POST', data)
  for (const text of [data.user_prompt, log, data.raw_log_source, data.missing_stages, '模型事后解读']) {
    expect(wrapper.get('.pr-log').text()).toContain(text)
  }
  expect(wrapper.get('.pr-log').text()).not.toContain(pr.result.plainSummary.beforeVsAfter)
  wrapper.unmount()
})

it('shows independent badges and all fixed references, downloads both formats, and selects the new retry', async () => {
  const task = { ...pr, base_tip_sha: 'c'.repeat(40), status: 'partial' as const, llm_status: 'generated' as const,
    latest_verdict: 'attention' as const, review_count: 1, parent_task_id: 5 }
  const snapshot = { ...pr, id: 6, task_type: 'commit_compare' as const, head_sha: 'WORKTREE', head_ref: 'WORKTREE' }
  const ai = { ...pr, id: 9, parent_task_id: 8, task_type: 'ai_change' as const, llm_status: 'not_configured' as const,
    result: { ...pr.result, rawLogMeta: { source: '人工粘贴', missingStages: ['无工具记录', '缺少开始对话'] } } }
  mockApi.mockResolvedValueOnce(task).mockResolvedValueOnce(ai)
  const wrapper = render({ analyses: [task, snapshot, ai], llmConfigured: true })
  expect(wrapper.text()).toContain('历史双提交对比')
  expect(wrapper.text()).toContain('采集时工作区快照')
  expect(wrapper.text()).toContain('AI 修改记录')
  for (const selector of ['.pr-list-item', '.pr-detail-heading']) {
    const section = wrapper.get(selector)
    for (const label of ['站内 PR', '分析 · 部分完成', '模型 · 已生成', '审阅 · 需关注', '重试自 #5', 'base_tip', 'merge-base', 'head']) {
      expect(section.text()).toContain(label)
    }
    expect(section.findAll('code').slice(0, 3).map(element => element.attributes('title'))).toEqual([task.base_tip_sha, base, head])
    if (selector === '.pr-list-item') { await section.trigger('click'); await flushPromises() }
  }
  expect(action(wrapper, 'AI 解读').attributes('disabled')).toBeDefined()
  vi.mocked(exportAnalysis).mockRejectedValueOnce(new Error('下载异常'))
  await action(wrapper, '导出 Markdown').trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('下载异常')
  await action(wrapper, '导出 JSON').trigger('click')
  await flushPromises()
  expect(exportAnalysis).toHaveBeenNthCalledWith(1, 1, 8, 'markdown')
  expect(exportAnalysis).toHaveBeenNthCalledWith(2, 1, 8, 'json')
  await action(wrapper, '基于此任务重新分析').trigger('click')
  await flushPromises()
  expect(mockApi).toHaveBeenLastCalledWith('/projects/1/analyses/8/retry', 'POST')
  expect(wrapper.emitted('selectTask')?.at(-1)).toEqual([9])
  expect(wrapper.emitted('analysesChanged')?.at(-1)).toEqual([ai])
  expect(wrapper.emitted('revisionChanged')?.at(-1)).toEqual([head])
  expect(wrapper.emitted('analysesChanged')).toHaveLength(1)
  expect(wrapper.text()).toContain('重试自 #8')
  expect(wrapper.text()).toContain('模型 · 未配置')
  expect(wrapper.get('.pr-log').text()).toContain('未提供')
  expect(wrapper.get('.pr-log').text()).toContain('人工粘贴')
  expect(wrapper.get('.pr-log').text()).toContain('无工具记录、缺少开始对话')
  wrapper.unmount()
})

it('persists static and model failures across tabs, including empty results', async () => {
  const failed: AnalysisDetail = { ...pr, status: 'failed', result: {}, error_message: '目标提交不可读' }
  mockApi.mockResolvedValueOnce(failed)
    .mockResolvedValueOnce({ ...pr, id: 9, llm_status: 'failed', llm_meta: {
      llmError: '模型超时', model: 'demo-model', promptVersion: 'v2', latencyMs: 303, droppedAnchorsCount: 4,
    } })
    .mockResolvedValueOnce({ ...pr, id: 10, result: { ...pr.result, plainSummary: { ...pr.result.plainSummary, llmError: '无法生成' } } })
  const wrapper = render({ initialTaskId: 8, llmConfigured: true })
  await flushPromises()
  await action(wrapper, '文件差异').trigger('click')
  expect(wrapper.get('[role=alert]').text()).toContain('目标提交不可读')
  expect(wrapper.text()).not.toContain('AI 解读')
  await wrapper.setProps({ initialTaskId: 9 })
  await flushPromises()
  for (const text of ['模型超时', '基础静态结果已完整保留', 'demo-model', 'v2', '303 ms', '已过滤 4 个锚点']) {
    expect(wrapper.text()).toContain(text)
  }
  await wrapper.setProps({ initialTaskId: 10 })
  await flushPromises()
  expect(wrapper.get('[role=alert]').text()).toContain('无法生成')
  wrapper.unmount()
})

it('maps flow nodes, legacy steps, impacted callers and base-only edges to their fixed source versions', async () => {
  const node: FlowGraphNode = { id: 'start', label: '入口', kind: 'entry', line: 4, endLine: 5, status: 'unchanged', matchStatus: 'exact' }
  const step = { stepNo: 1, what: '旧记录步骤', why: '', howPlain: '', moduleId: 'app', anchors: [anchor] }
  const legacy: FlowComparison = { id: 'legacy', plainTitle: '旧函数', symbolName: 'old', path: appPath,
    moduleId: 'app', status: 'modified', beforeSteps: [step], afterSteps: [{ ...step, what: '新记录步骤' }] }
  const flow: FlowComparison = { ...legacy, id: 'graph', plainTitle: '新函数', symbolName: 'new', flowGraph: {
    base: { revision: 'base', sha: base, nodes: [node], edges: [] },
    head: { revision: 'head', sha: head, nodes: [{ ...node, line: 6, endLine: 8 }], edges: [] },
    ambiguousCount: 0, hasEdgeChanges: false,
  } }
  const result = { ...pr.result, flowComparisons: [legacy, flow],
    impactRadius: [{ id: 'impact', plainName: '关联调用', symbolName: 'caller', moduleId: 'api', distance: 1, alsoChanged: true, chain: 'a → b', reason: '', anchor: callerAnchor }],
    impactTopology: { changedL1: ['app'], affectedL1: ['ops'], changedL2: [], affectedL2: [], changedFiles: [appPath] } }
  mockApi.mockResolvedValueOnce({ ...pr, result }).mockResolvedValueOnce(topology)
    .mockResolvedValueOnce({ ...topology, l1: { ...topology.l1, edges: [{ ...topology.l1.edges[0], anchors: [anchor], kind: 'import' }] } })
  const wrapper = render({ initialTaskId: pr.id })
  await flushPromises()
  expect(wrapper.text()).toContain('自身也有改动')
  await wrapper.get('.pr-caller button').trigger('click')
  expect(wrapper.emitted('openAnchor')?.at(-1)).toEqual([callerAnchor, base])
  await wrapper.get('.topology-edge[role=button]').trigger('click')
  expect(wrapper.emitted('openAnchor')?.at(-1)).toEqual([{ ...anchor, revision: 'base' }, base])
  await action(wrapper, '前后流程图 Diff').trigger('click')
  expect(wrapper.text()).toContain('新函数')
  expect(wrapper.text()).toContain('新记录步骤')
  await action(wrapper, '旧记录步骤').trigger('click')
  expect(wrapper.emitted('inspect')?.at(-1)?.[0]).toMatchObject({ revision: base, targetType: 'flow' })
  for (const [side, sha, line, end] of [['base', base, 4, 5], ['head', head, 6, 8]] as const) {
    await wrapper.get('[data-revision=' + side + '] .flow-card').trigger('click')
    expect(wrapper.emitted('openAnchor')?.at(-1)).toEqual([{ path: appPath, line, end, label: '入口', revision: side }, sha])
  }
  wrapper.unmount()
})

const checks: ChecksPayload = {
  task_id: 8, base_sha: base, head_sha: head,
  diagnostics: { ...diagnostics, parseErrorFilePaths: [], skippedFiles: [], truncated: false,
    unresolvedCallCount: 1, unresolvedCalls: [{ caller: 'route', target: 'unknown', path: appPath, line: 17 }] },
  suggestedTests: [],
  existingTests: [{ symbolName: 'test_old', path: 'tests/test.py', line: 11, revision: 'base', source: 'static_call', status: 'not_run' }],
  coverage: {
    status: 'not_imported', statusLabel: '未导入', reason: '没有报告', report: null, overallLineRate: null,
    overallBranchRate: null, changedLineRate: null, changedExecutableCount: 0, changedCoveredCount: 0,
    uncoveredFiles: [], missingFiles: [],
  },
}
const developer = { id: 2, username: 'dev', role: 'developer' as const }
const reviewer = { id: 3, username: 'review', role: 'reviewer' as const }

it('loads checks for developers, surfaces import errors, refreshes after import and opens three types of evidence', async () => {
  const matched = { ...checks, coverage: { ...checks.coverage, status: 'matched', reason: '已计算',
    changedExecutableCount: 1, changedLineRate: 0,
    uncoveredFiles: [{ path: appPath, changedExecutableLines: [21], coveredChangedLines: [], uncoveredChangedLines: [21], changedLineRate: 0 }],
  } }
  mockApi.mockResolvedValueOnce(pr).mockResolvedValueOnce(checks)
    .mockRejectedValueOnce(new ApiError(422, '格式不正确')).mockResolvedValueOnce({}).mockResolvedValueOnce(matched)
    .mockRejectedValueOnce(new Error('读取失败'))
  const wrapper = render({ currentUser: developer, initialTaskId: 8, llmConfigured: true })
  await flushPromises()
  expect(mockApi).toHaveBeenCalledTimes(1)
  expect(wrapper.text()).toContain('基于此任务重新分析')
  expect(action(wrapper, 'AI 解读').attributes('disabled')).toBeUndefined()
  expect(wrapper.text()).not.toContain('审阅签署')
  await action(wrapper, '审核与测试').trigger('click')
  expect(wrapper.text()).toContain('开发者不可提交审核结论，请由审核者完成审阅签署')
  expect(wrapper.find('.pr-form').exists()).toBe(false)
  await action(wrapper, '检查与覆盖率').trigger('click')
  await flushPromises()
  expect(mockApi).toHaveBeenLastCalledWith('/projects/1/analyses/8/checks')
  expect(wrapper.get<HTMLInputElement>('[name=revision]').element.value).toBe(head)
  await wrapper.get('[name=content]').setValue('invalid')
  await wrapper.get('.import-form').trigger('submit')
  await flushPromises()
  expect(wrapper.get('.checks-view [role=alert]').text()).toContain('格式不正确')
  await wrapper.get('[name=content]').setValue('<coverage/>')
  await wrapper.get('[name=format]').setValue('cobertura_xml')
  await wrapper.get('.import-form').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/coverage', 'POST', {
    revision: head, source_name: '覆盖率报告', scope: 'repository', content: '<coverage/>', format: 'cobertura_xml',
  })
  expect(mockApi).toHaveBeenLastCalledWith('/projects/1/analyses/8/checks')
  expect(wrapper.text()).toContain('已计算')
  expect(wrapper.text()).not.toContain('格式不正确')
  await wrapper.get('.uncovered button').trigger('click')
  expect(wrapper.emitted('openAnchor')?.at(-1)).toEqual([expect.objectContaining({ line: 21, path: appPath }), head])
  await wrapper.get('.test-link').trigger('click')
  expect(wrapper.emitted('openAnchor')?.at(-1)).toEqual([expect.objectContaining({ line: 11, path: 'tests/test.py' }), base])
  await wrapper.get('.calls button').trigger('click')
  await wrapper.get('.calls .code-chip').trigger('click')
  expect(wrapper.emitted('openAnchor')?.at(-1)).toEqual([expect.objectContaining({ line: 17, path: appPath }), head])
  await action(wrapper, '刷新检查').trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('读取失败')
  wrapper.unmount()
})

it('ignores stale checks after switching tasks and only allows a contributing reviewer to sign', async () => {
  let release!: (value: ChecksPayload) => void
  const pending = new Promise<ChecksPayload>(resolve => { release = resolve })
  mockApi.mockResolvedValueOnce(pr).mockReturnValueOnce(pending)
    .mockResolvedValueOnce({ ...pr, id: 9 }).mockResolvedValueOnce({ ...checks, task_id: 9 })
  const wrapper = render({ currentUser: reviewer, llmConfigured: true })
  expect(wrapper.text()).not.toContain('新建分析')
  await wrapper.get('.pr-list-item').trigger('click')
  await flushPromises()
  expect(wrapper.text()).not.toMatch(/基于此任务重新分析|AI 解读|转为问题批注/)
  await action(wrapper, '检查与覆盖率').trigger('click')
  expect(wrapper.text()).toContain('正在加载检查结果')
  await wrapper.setProps({ initialTaskId: 9 })
  await flushPromises()
  expect(mockApi).toHaveBeenLastCalledWith('/projects/1/analyses/9/checks')
  release(checks)
  await flushPromises()
  expect(wrapper.get('.checks-view').text()).toContain('任务 #9')
  expect(wrapper.find('.import-form').exists()).toBe(false)
  await action(wrapper, '审阅签署').trigger('click')
  expect(wrapper.find('[name=testNotes]').exists()).toBe(true)
  await wrapper.setProps({ canWrite: false, canReview: false })
  expect(wrapper.find('[name=testNotes]').exists()).toBe(false)
  expect(wrapper.text()).not.toContain('审阅签署')
  wrapper.unmount()
})

it('freezes a signed result even if the list count has not caught up', async () => {
  mockApi.mockResolvedValueOnce({ ...pr, review_count: 0, reviews: [{ id: 1, author_username: 'test' }] })
  const wrapper = render({ initialTaskId: 8, llmConfigured: true })
  await flushPromises()
  expect(action(wrapper, 'AI 解读').attributes('disabled')).toBeDefined()
  expect(wrapper.text()).toContain('报告已审核冻结')
  wrapper.unmount()
})
