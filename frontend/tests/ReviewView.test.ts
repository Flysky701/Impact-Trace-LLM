import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import { api, ApiError, type AnalysisDetail, type ReviewRecord } from '../src/api'
import ReviewView from '../src/components/ReviewView.vue'
import { anchor, appPath, topology } from './topologyFixture'

vi.mock('../src/api', async importOriginal => ({ ...await importOriginal<typeof import('../src/api')>(), api: vi.fn() }))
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

beforeEach(() => { mockApi.mockReset() })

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
    task_type: 'pull_request', title: pr.title, user_prompt: '', base_ref: 'main', head_ref: head,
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
  await wrapper.findAll('button').find(b => b.text() === '新建合并请求')!.trigger('click')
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
    comment: '调用处仍需核对', test_status: 'not_run', test_notes: '', created_at: 12,
  }
  mockApi.mockResolvedValueOnce(pr).mockResolvedValueOnce(review)
  const wrapper = render({ currentUserId: 2, initialTaskId: pr.id })
  await flushPromises()
  await wrapper.findAll('button').find(button => button.text() === '审阅签署')!.trigger('click')
  await wrapper.get('[name=reviewVerdict]').setValue(review.verdict)
  await wrapper.get('[name=reviewComment]').setValue(review.comment)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenLastCalledWith('/projects/1/analyses/8/reviews', 'POST', {
    verdict: review.verdict, comment: review.comment, test_status: 'not_run', test_notes: '',
  })
  expect(wrapper.text()).toContain(review.comment)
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
  await button('架构影响').trigger('click')
  await button('AI 深度解读').trigger('click')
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
  expect(button('AI 深度解读')).toBeUndefined()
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
