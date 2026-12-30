import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import App from '../src/App.vue'
import ReviewView from '../src/components/ReviewView.vue'
import {
  api, ApiError, type AnalysisDetail, type ChatMessageItem, type ChatThreadDetail, type ChatThreadSummary,
  type GitStatus, type MaintenanceNote, type Project, type SendChatMessagePayload, type User,
} from '../src/api'
import { anchor, appPath, lineNote, topology, workerPath } from './topologyFixture'

vi.mock('../src/api', async importOriginal => ({ ...await importOriginal<typeof import('../src/api')>(), api: vi.fn() }))

const mockApi = vi.mocked(api)
const owner: User = { id: 1, username: 'owner', role: 'user' }
const viewer: User = { id: 2, username: 'reader', role: 'user' }
const admin: User = { id: 3, username: 'admin', role: 'admin' }
const second: User = { id: 4, username: 'second', role: 'reviewer' }
const developer: User = { id: 5, username: 'developer', role: 'developer' }
const project: Project = {
  id: 1, owner_id: owner.id, reviewer_id: null, created_at: 1,
  name: '样例仓库', repository_path: 'D:/example/repository', description: '接口和后台任务', member_count: 2,
}
const init = 'b'.repeat(40)
const head = topology.commit
const file = { path: appPath, status: 'modified' as const, additions: 1, deletions: 1, diff: '@@ -2 +2 @@\n-old()\n+new()\n' }
const commit = { sha: head, short_sha: head.slice(0, 7), author: owner.username, date: '2026-11-15', subject: '修正入口校验' }
const commitDetail = { ...commit, email: 'owner@example.test', body: '补齐输入校验', parents: [init], files: [file], stats: { files: 1, additions: 1, deletions: 1 } }
const diagnostics = { changedFileCount: 1, changedFlowCount: 0, impactCount: 1, parseErrorFiles: 0 }
const detail: AnalysisDetail = {
  id: 12, project_id: 1, created_by: 1, title: '检查入口改动', task_type: 'pull_request', user_prompt: '', raw_log: '',
  base_ref: 'main', base_sha: init, head_ref: 'feature', head_sha: head, status: 'completed', llm_status: 'not_requested',
  headline: '入口校验改动', diagnostics, review_count: 0, latest_verdict: null, created_at: 10, reviews: [],
  result: {
    baseSha: init, headSha: head, headCommit: head, language: 'python', diagnostics,
    plainSummary: { mode: 'heuristic', model: '', headline: '入口校验改动', beforeVsAfter: '补充判断', riskPoints: [], testSuggestions: [] },
    flowComparisons: [], impactRadius: [], fileChanges: [file],
  },
}
let actor: User | null
let mode: 'local' | 'server'
let projects: Project[]
let notes: MaintenanceNote[]
let analyses: AnalysisDetail[]
let git: GitStatus
let wrapper: VueWrapper | undefined
let chats: Map<string, ChatThreadDetail[]>
let nextChatId: number
let nextMessageId: number

function chatSummary({ messages, ...thread }: ChatThreadDetail): ChatThreadSummary {
  return { ...thread, message_count: messages.length }
}

function chatRoutes(repoId: number, route: string, method: string, body: Record<string, unknown>) {
  const key = `${actor!.id}:${repoId}`
  const threads = chats.get(key) ?? []
  function newThread(title: string): ChatThreadDetail {
    const id = nextChatId++
    return { id, project_id: repoId, title, created_at: id, updated_at: id, message_count: 0, messages: [] }
  }
  if (route === 'chats' && method === 'GET') return { threads: threads.map(chatSummary), active_thread: threads[0] ?? null }
  if (route === 'chats' && method === 'POST') {
    const thread = newThread(String(body.title ?? '新对话'))
    chats.set(key, [thread, ...threads])
    return thread
  }
  if (route === 'chats/messages' && method === 'POST') {
    const { thread_id, question, target_label, target_path, target_line, revision } = body as unknown as SendChatMessagePayload
    const thread = thread_id ? threads.find(item => item.id === thread_id) : newThread(question)
    if (!thread) throw new ApiError(404, '对话不存在')
    const user_message: ChatMessageItem = {
      id: nextMessageId++, thread_id: thread.id, role: 'user', content: question,
      meta: { targetLabel: target_label, targetPath: target_path, targetLine: target_line, revision }, created_at: 1,
    }
    const assistant_message: ChatMessageItem = {
      id: nextMessageId++, thread_id: thread.id, role: 'assistant', content: '该组件负责解析请求。',
      meta: { keyPoints: ['入口参数'], anchors: [anchor], revision }, created_at: 1,
    }
    const updated = {
      ...thread, title: thread.title === '新对话' ? question : thread.title,
      messages: [...thread.messages, user_message, assistant_message],
    }
    updated.message_count = updated.messages.length
    chats.set(key, [updated, ...threads.filter(item => item.id !== thread.id)])
    return { thread: chatSummary(updated), user_message, assistant_message }
  }
  const id = Number(route.split('/')[1])
  const target = threads.find(thread => thread.id === id)
  if (!target) throw new ApiError(404, '对话不存在')
  if (method === 'DELETE') { chats.set(key, threads.filter(thread => thread.id !== id)); return undefined }
  return target
}

async function handler(path: string, method = 'GET', payload?: unknown): Promise<unknown> {
  const body = payload as Record<string, unknown>
  if (path === '/auth/me') {
    if (!actor) throw new ApiError(401, '请先登录')
    return actor
  }
  if (path === '/auth/login') {
    const next = [owner, viewer, admin, second].find(person => person.username === body.username)
    if (!next || body.password !== 'good-password') throw new ApiError(401, '登录失败')
    return actor = next
  }
  if (path === '/auth/logout') { actor = null; return undefined }
  if (path === '/config') {
    if (actor?.role === 'reviewer') throw new ApiError(403, '研发用户专用')
    return { mode, repository_roots: mode === 'local' ? ['D:/example'] : [], can_create_projects: mode === 'local' }
  }
  if (path === '/ai/status') return { configured: false, model: '', can_configure: actor?.id === owner.id || actor?.role === 'admin' }
  if (path === '/settings/llm') return { provider: 'openai_compatible', base_url: 'https://example.test', model: 'test-model', configured: false, masked_key: '', presets: [] }
  if (path === '/admin/project-setup') return { enabled: true, developers: [owner], reviewers: [second], repository_roots: ['/repositories'], projects: [] }
  if (path.startsWith('/users/assignable')) return [owner, viewer, admin, second]
  if (path === '/admin/users') return { users: [{ ...owner, memberships: [{ project_id: 1, project_name: project.name, access_level: 'maintainer' }] }] }
  if (path === '/projects' && method === 'POST') {
    const created = { ...project, id: 2, name: body.name as string, owner_id: body.owner_id ?? actor?.id, reviewer_id: body.reviewer_id, repository_path: body.repository_path as string, my_access: 'maintainer' } as Project
    projects = [created]
    return created
  }
  if (path === '/projects/' + projects[0]?.id && method === 'PATCH') {
    const updated = { ...projects[0], ...body, my_access: 'maintainer' as const }
    projects = [updated]
    return updated
  }
  if (path === '/projects') return projects.map(item => ({
    ...item, my_access: actor?.id === viewer.id ? 'viewer' : actor?.id === second.id ? 'collaborator' : item.my_access ?? 'maintainer',
  }))
  const [, repoId, route = ''] = /^\/projects\/(\d+)\/(.+)$/.exec(path) ?? []
  if (route === 'refs') return { current_branch: git.branch, head_sha: head, branches: [
    { name: 'main', sha: init, short_sha: 'bbbbbbb', date: '', subject: '', current: false },
    { name: 'feature', sha: head, short_sha: 'aaaaaaa', date: '', subject: '', current: true },
  ], tags: [] }
  if (route === 'members') return [
    { ...owner, access_level: 'maintainer', is_owner: true },
    { ...viewer, access_level: 'viewer', is_owner: false },
  ]
  if (route === 'git/status') return git
  if (route.startsWith('git/diff?')) return { diff: file.diff }
  if (route === 'git/branches') return { name: body.name }
  if (route === 'git/stage') { git = { ...git, staged: git.unstaged, unstaged: [] }; return git }
  if (route === 'git/unstage') { git = { ...git, unstaged: git.staged, staged: [] }; return git }
  if (route === 'git/commit') { git = { ...git, staged: [], clean: true }; return commitDetail }
  if (route.startsWith('commits?')) return { revision: head, total: 22, commits: [commit] }
  if (route.startsWith('commits/')) return commitDetail
  if (route.startsWith('topology?')) return topology
  if (route.startsWith('files?')) return { revision: head, truncated: false, files: [appPath, workerPath, 'README.md'].map(p => ({ path: p, oid: p })) }
  if (route.startsWith('source?')) {
    const path = new URLSearchParams(route.split('?')[1]).get('file')
    if (path === 'README.md') return { path, revision: head, content: '# 仓库说明\n[入口代码](src/api/main.py#L2)' }
    return { path, revision: head, content: 'def route():\n    return "<img src=x>"\n' }
  }
  if (route === 'chats' || route.startsWith('chats/')) return chatRoutes(Number(repoId), route, method, body)
  if (route === 'notes' && method === 'POST') {
    const created = { ...lineNote, ...body, id: notes.length + 10 } as MaintenanceNote
    notes = [created, ...notes]
    return created
  }
  if (route === 'notes') return notes
  if (route.startsWith('notes/') && method === 'PATCH') {
    notes = notes.map(note => note.id === Number(route.split('/')[1]) ? { ...note, resolved: Boolean(body.resolved) } : note)
    return notes[0]
  }
  if (route.startsWith('notes/') && method === 'DELETE') {
    notes = notes.filter(note => note.id !== Number(route.split('/')[1]))
    return undefined
  }
  if (route === 'analyses' && method === 'POST') {
    const created = { ...detail, ...body, id: 20, ...(body.task_type === 'commit_compare' ? { head_sha: 'WORKTREE' } : {}) } as AnalysisDetail
    analyses = [created, ...analyses]
    return created
  }
  if (route === 'analyses') return analyses
  if (/^analyses\/\d+$/.test(route)) return analyses.find(item => item.id === Number(route.split('/')[1]))
  throw new Error(`未配置模拟接口 ${method} ${path}`)
}

beforeEach(() => {
  window.history.replaceState(null, '', '/')
  actor = owner; mode = 'local'; projects = [project]; notes = [lineNote]; analyses = [detail]
  chats = new Map(); nextChatId = 10; nextMessageId = 100
  localStorage.clear()
  git = { branch: 'feature', head_sha: head, clean: false, staged: [], unstaged: [{ path: appPath, status: 'modified' }], untracked: [] }
  mockApi.mockReset().mockImplementation(handler as typeof api)
})

afterEach(() => {
  wrapper?.unmount(); wrapper = undefined
  localStorage.clear(); delete document.documentElement.dataset.theme
  vi.restoreAllMocks(); vi.unstubAllGlobals()
})

async function render() {
  wrapper = mount(App)
  await flushPromises()
  return wrapper
}

function button(name: string, within = '') {
  const root = within ? wrapper!.get(within) : wrapper!
  const item = root.findAll('button').find(item => item.text() === name)
  expect(item, `找不到按钮 ${name}`).toBeDefined()
  return item!
}

async function relogin(account: User) {
  await button('退出', '.sidebar-user-card').trigger('click')
  await flushPromises()
  const form = wrapper!.get('.auth-stage form')
  await form.get('[name=username]').setValue(account.username)
  await form.get('[name=password]').setValue('good-password')
  await form.trigger('submit')
  await flushPromises()
  expect(wrapper!.get('.sidebar-user-card .user-name').text()).toBe(account.username)
}

it.each([
  [owner, '普通用户'], [admin, '系统管理员'], [second, '审核者'], [developer, '开发者'],
] as const)('当前账号 %o 的用户卡片仅显示一次用户名和对应角色 %s', async (account, label) => {
  actor = account
  const app = await render()
  const sidebar = app.get('.workspace-sidebar')
  const card = sidebar.get('.sidebar-footer .sidebar-user-card')
  expect(card.get('.user-name').text()).toBe(account.username)
  expect(card.get('.user-role').text()).toBe(label)
  expect(sidebar.text().split(account.username)).toHaveLength(2)
  expect(card.get('.nav-logout').text()).toBe('退出')
  expect(card.get('.theme-toggle').text()).toBe('深色')
  expect(app.find('[aria-label=快速切换账号]').exists()).toBe(false)
  expect(mockApi.mock.calls.some(([path]) => path === '/dev/accounts' || path === '/dev/switch-user')).toBe(false)
})

it('桌面侧边栏忽略非法偏好，折叠和展开状态在重新挂载后保留', async () => {
  const key = 'impacttrace-sidebar-collapsed'
  localStorage.setItem(key, 'invalid')
  const app = await render()
  const repo = app.get('[aria-label=仓库列表] .repo-item')
  expect(repo.attributes()).toMatchObject({ 'aria-pressed': 'true', title: project.name })
  expect(repo.get('svg').attributes('data-icon')).toBe('repo')
  await app.get('[aria-label=收起侧边栏]').trigger('click')
  expect(app.find('.workspace-sidebar').exists()).toBe(false)
  expect(localStorage.getItem(key)).toBe('true')
  app.unmount()
  const collapsed = await render()
  expect(collapsed.find('.workspace-sidebar').exists()).toBe(false)
  await collapsed.get('.workspace-topbar [aria-label=展开侧边栏]').trigger('click')
  expect(collapsed.find('.workspace-sidebar').exists()).toBe(true)
  expect(localStorage.getItem(key)).toBe('false')
  collapsed.unmount()
  const expanded = await render()
  expect(expanded.find('.workspace-sidebar').exists()).toBe(true)
  expect(expanded.find('[aria-label=展开侧边栏]').exists()).toBe(false)
})

it('无仓库且已记住折叠偏好时仍能从顶栏展开侧边栏并接入仓库', async () => {
  projects = []
  localStorage.setItem('impacttrace-sidebar-collapsed', '1')
  const app = await render()
  expect(app.get('.workspace-topbar h1').text()).toBe('工作台')
  expect(app.find('.workspace-sidebar').exists()).toBe(false)
  await app.get('[aria-label=展开侧边栏]').trigger('click')
  await button('接入仓库').trigger('click')
  expect(app.find('.form-panel').exists()).toBe(true)
  await button('取消接入').trigger('click')
  await app.get('[aria-label=收起侧边栏]').trigger('click')
  expect(app.find('.workspace-topbar [aria-label=展开侧边栏]').exists()).toBe(true)
})

it('移动端侧边栏默认收起，遮罩、Escape、选择仓库、接入和打开弹窗均能关闭抽屉', async () => {
  projects = [project, { ...project, id: 2, name: '另一仓库' }]
  const app = await render()
  const resize = async (width: number) => {
    vi.stubGlobal('innerWidth', width)
    window.dispatchEvent(new Event('resize'))
    await app.vm.$nextTick()
  }
  const open = async () => {
    expect(app.find('.workspace-sidebar, .sidebar-backdrop').exists()).toBe(false)
    await app.get('[aria-label=展开侧边栏]').trigger('click')
    expect(app.find('.workspace-sidebar').exists()).toBe(true)
    expect(app.find('.sidebar-backdrop').exists()).toBe(true)
  }
  await resize(390)
  await open()
  await app.get('.sidebar-backdrop').trigger('click')
  await open()
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
  await app.vm.$nextTick()
  await open()
  await button('另一仓库', '[aria-label=仓库列表]').trigger('click')
  await flushPromises()
  expect(app.get('.repo-name').text()).toBe('另一仓库')
  await open()
  await button('接入仓库').trigger('click')
  expect(app.find('.form-panel').exists()).toBe(true)
  await open()
  await button('仓库成员').trigger('click')
  await flushPromises()
  expect(app.find('[role=dialog]').exists()).toBe(true)
  await app.get('[aria-label=关闭成员与权限]').trigger('click')
  await open()
  await button('AI 模型 · 未配置').trigger('click')
  await flushPromises()
  expect(app.find('[aria-label="AI 设置"]').exists()).toBe(true)
  await app.get('[aria-label=关闭模型设置]').trigger('click')
  await open()
  await app.get('[aria-label=收起侧边栏]').trigger('click')
  expect(app.find('.workspace-sidebar, .sidebar-backdrop').exists()).toBe(false)
  expect(localStorage.getItem('impacttrace-sidebar-collapsed')).toBeNull()
  await resize(940)
  expect(app.find('.workspace-sidebar').exists()).toBe(true)
})

it('从默认拓扑逐层下钻，并在数据模型和可筛选的业务流程之间切换', async () => {
  const app = await render()
  expect(app.get('.repo-tabs .active').text()).toBe('架构拓扑')
  expect(mockApi).toHaveBeenCalledWith('/projects/1/topology?revision=HEAD')
  expect(app.get('[data-id=app]').text()).toContain('1 处批注')
  expect(app.get('[data-id=app] .topology-card').classes()).toContain('tone-ui')
  expect(app.text()).not.toContain('26 处批注')
  expect(app.get('.topology-level').text()).toBe('全仓模块')
  expect(app.get('.topology-hint').text()).toBe('单击查详情 · 双击进内部')
  expect(app.get('[data-id=app] .topology-drill span').text()).toBe('进入内部 · 1 个子域')
  await app.get('[data-id=app] .topology-drill').trigger('click')
  expect(app.get('.topology-level').text()).toBe('子域结构')
  expect(app.get('.topology-drill span').text()).toBe('展开内部 · 1 个文件')
  expect(app.get('.topology-stage').classes()).toContain('stage-in')
  expect(app.get('[data-id="app/routes"]').text()).toContain('1 处批注')
  await app.get('[data-id="app/routes"] .topology-card').trigger('dblclick')
  expect(app.get('.topology-level').text()).toBe('文件明细')
  expect(app.find('.topology-hint').exists()).toBe(false)
  expect(app.findAll('[aria-label=拓扑层级] button').map(item => item.text())).toEqual(['全仓全景', '接口服务', '请求路由'])
  expect(app.get('[aria-current=location]').text()).toBe('请求路由')
  expect(button('跳转下方流程').exists()).toBe(true)
  await button('返回上级').trigger('click')
  expect(app.get('.topology-stage').classes()).toContain('stage-back')
  expect(app.find('[data-id="app/routes"]').exists()).toBe(true)
  await app.get('[data-id="app/routes"] .topology-drill').trigger('click')
  await button('入口组件').trigger('click')
  await button('当前详情').trigger('click')
  expect(app.get('.inspector-drawer').text()).toContain(appPath)
  await button('解析请求参数').trigger('click')
  expect(button('当前详情').attributes('aria-pressed')).toBe('true')
  await button('对话问答').trigger('click')
  await app.get('.prompt-chips button').trigger('click')
  await flushPromises()
  expect(app.get('.qa-answer').text()).toContain('该组件负责解析请求')
  expect(mockApi).toHaveBeenCalledWith('/projects/1/chats/messages', 'POST', expect.objectContaining({ target_path: appPath, target_line: 2 }))
  await button('宏观业务流程').trigger('click')
  expect(app.get<HTMLSelectElement>('select[aria-label=按子域筛选]').element.value).toBe('app/routes')
  expect(app.get('option[value="app/routes"]').text()).toBe('接口服务 · 请求路由')
  await app.get('select[aria-label=按子域筛选]').setValue('ops/jobs')
  expect(app.text()).toContain('当前范围没有可展示的流程')
  await app.get('select[aria-label=按子域筛选]').setValue('')
  expect(app.text()).toContain('返回处理结果')
  await button('数据模型拓扑').trigger('click')
  expect(app.text()).toContain('owner_id 引用 id')
  expect(app.text()).toContain('id · 主键')
  expect(app.get('[data-id=task] .topology-card').classes()).toContain('tone-data')
  await button('任务表').trigger('click')
  expect(app.get('.inspector-drawer h3').text()).toBe('任务表')
  await button('分层架构拓扑').trigger('click')
  await button('全仓全景').trigger('click')
  expect(app.get('.topology-level').text()).toBe('全仓模块')
  expect(app.text()).toContain('后台任务')
})

it('拓扑刷新失败后能关闭提示并重试，工作区刷新可同步分支变化', async () => {
  const app = await render()
  mockApi.mockRejectedValueOnce(new Error('拓扑暂不可用'))
  await button('刷新拓扑').trigger('click')
  await flushPromises()
  expect(app.get('[role=alert]').text()).toContain('拓扑暂不可用')
  await app.get('[aria-label=关闭提示] [data-icon=close]').trigger('click')
  await button('重试').trigger('click')
  await flushPromises()
  expect(app.get('.topology-level').text()).toBe('全仓模块')
  await button('提交与分支').trigger('click')
  await flushPromises()
  git = { ...git, branch: 'updated' }
  await app.get('[aria-label=刷新工作区] [data-icon=refresh]').trigger('click')
  await flushPromises()
  expect(app.get('.branch-tools strong').text()).toBe('updated')
  expect(app.get('.branch-badge').text()).toBe('updated')
})

it('拓扑缺少统计数量时仍可通过页脚逐级展开', async () => {
  const graph = structuredClone(topology)
  graph.l1.nodes[0].submoduleCount = 0
  graph.l2.app.nodes[0].fileCount = 0
  mockApi.mockImplementation((async (path, method, body) => path.includes('/topology?') ? graph : handler(path, method, body)) as typeof api)
  const app = await render()
  const footer = app.get('[data-id=app] .topology-drill')
  expect(footer.get('span').text()).toBe('查看内部结构')
  await footer.trigger('click')
  expect(app.get('.topology-drill span').text()).toBe('查看包含文件')
})

it('按源码行定位、创建、解决、重新打开和删除批注，实时更新拓扑徽标', async () => {
  const app = await render()
  await button('代码仓库').trigger('click')
  await flushPromises()
  expect(app.get('.readme-markdown').text()).toContain('仓库说明')
  expect(app.findAll('.tree-row').map(row => row.text())).toContain('src')
  await app.get('input[name=fileSearch]').setValue('main.py')
  expect(app.findAll('.tree-row').map(row => row.text())).toEqual([appPath])
  await button(appPath).trigger('click')
  await flushPromises()
  expect(app.find('.code-cell img').exists()).toBe(false)
  expect(app.get('[aria-label="查看第 2 行的 1 处批注"]').text()).toBe('1')
  await app.get('[aria-label="标注第 2 行"]').trigger('click')
  await button('问题批注 (1)').trigger('click')
  await button('新建批注').trigger('click')
  await app.get('[name=noteKind]').setValue('refactor')
  await app.get('[name=noteTitle]').setValue('整理入口分支')
  await app.get('[name=noteContent]').setValue('提取公共条件')
  await app.get('form[aria-label=新建批注]').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/notes', 'POST', expect.objectContaining({
    kind: 'refactor', target_type: 'line', file_path: appPath, line_number: 2, task_id: null,
  }))
  expect(app.get('[aria-label="查看第 2 行的 2 处批注"]').text()).toBe('2')
  await button(`${appPath}:L2`, '.drawer-note').trigger('click')
  await flushPromises()
  expect(app.get('.code-line-row.highlighted .gutter-ln').text()).toBe('2')
  await button('架构拓扑').trigger('click')
  await flushPromises()
  expect(app.get('[data-id=app]').text()).toContain('2 处批注')
  await app.get('.topbar-qa-btn').trigger('click')
  expect(app.get('.inspector-drawer').text()).toContain('全仓问答与批注')
  await button('标记已解决', '.drawer-note').trigger('click')
  await flushPromises()
  expect(app.get('[data-id=app]').text()).toContain('1 处批注')
  await app.get('.drawer-body input[type=checkbox]').setValue(false)
  await button('重新打开', '.drawer-note').trigger('click')
  await flushPromises()
  expect(app.get('[data-id=app]').text()).toContain('2 处批注')
  await button('删除', '.drawer-note').trigger('click')
  await flushPromises()
  expect(app.get('[data-id=app]').text()).toContain('1 处批注')
})

it('按模块别名、子域和流程路径归集批注，并排除已解决的记录', async () => {
  notes = [
    { ...lineNote, id: 2, target_type: 'module', target_key: 'api', file_path: null },
    { ...lineNote, id: 3, target_type: 'submodule', target_key: 'app/routes', file_path: null },
    { ...lineNote, id: 4, target_type: 'flow', target_key: topology.l3['app/routes'].macroFlows[0].id, file_path: null },
    { ...lineNote, id: 5, resolved: true },
  ]
  const app = await render()
  expect(app.get('[data-id=app]').text()).toContain('3 处批注')
  expect(app.get('[data-id=ops]').text()).not.toContain('处批注')
  await app.get('[data-id=app] .topology-drill').trigger('click')
  expect(app.get('[data-id="app/routes"]').text()).toContain('2 处批注')
  await app.get('[data-id="app/routes"] .topology-drill').trigger('click')
  expect(app.get(`[data-id="${appPath}"]`).text()).toContain('1 处批注')
})

it('全仓抽屉中的审阅批注可以定位已删除文件的旧版源码', async () => {
  notes = [{ ...lineNote, task_id: detail.id }]
  analyses = [{ ...detail, result: { ...detail.result, fileChanges: [{ ...file, status: 'deleted' }] } }]
  const app = await render()
  await app.get('.topbar-qa-btn').trigger('click')
  await button('问题批注 (1)').trigger('click')
  await button(`${appPath}:L2`, '.drawer-note').trigger('click')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/analyses/12')
  expect(mockApi).toHaveBeenCalledWith(`/projects/1/files?revision=${init}&limit=3500`)
  expect(app.get('.code-line-row.highlighted .gutter-ln').text()).toBe('2')
})

it('退出后以仅浏览用户重新登录，工作台按新账号限制写入', async () => {
  const app = await render()
  await button('仓库成员').trigger('click')
  await flushPromises()
  expect(app.text()).toContain('仓库成员权限')
  expect(app.text()).not.toContain('全局用户管理')
  await app.get('[aria-label=关闭成员与权限]').trigger('click')
  await button('提交与分支').trigger('click')
  await flushPromises()
  expect(app.text()).toContain('全部暂存')
  await relogin(viewer)
  expect(mockApi).toHaveBeenCalledWith('/auth/logout', 'POST')
  expect(mockApi).toHaveBeenCalledWith('/auth/login', 'POST', { username: viewer.username, password: 'good-password' })
  expect(mockApi.mock.calls.filter(([path]) => path.startsWith('/dev/'))).toEqual([])
  expect(mockApi.mock.calls.filter(([path]) => path === '/ai/status')).toHaveLength(2)
  await button('提交与分支').trigger('click')
  await flushPromises()
  expect(app.get('.repo-tabs .active').text()).toBe('提交与分支')
  expect(app.find('.git-commit-box').exists()).toBe(false)
  expect(app.text()).not.toMatch(/全部暂存|新建功能分支|仓库成员|预览工作区拓扑影响/)
  await app.get('.topbar-qa-btn').trigger('click')
  await button('问题批注 (1)').trigger('click')
  expect(app.get('.inspector-drawer').text()).toContain('校验遗漏')
  expect(app.get('.inspector-drawer').text()).not.toMatch(/新建批注|标记已解决|删除/)
  await button('代码仓库').trigger('click')
  await flushPromises()
  await app.get('input[name=fileSearch]').setValue('main.py')
  await button(appPath).trigger('click')
  await flushPromises()
  expect(app.find('[aria-label="标注第 2 行"]').exists()).toBe(false)
  expect(app.find('[aria-label="查看第 2 行的 1 处批注"]').exists()).toBe(true)
})

it('从工作区打开预审草稿，提交 HEAD → WORKTREE 后进入合并请求详情', async () => {
  const app = await render()
  await button('提交与分支').trigger('click')
  await flushPromises()
  await button('预览工作区拓扑影响').trigger('click')
  await flushPromises()
  expect(app.get('.pr-form').text()).toContain('对比最新提交 HEAD 与当前工作区快照 WORKTREE')
  expect(mockApi.mock.calls.some(([path, method]) => path.endsWith('/analyses') && method === 'POST')).toBe(false)
  await app.get('.pr-form').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/analyses', 'POST', {
    task_type: 'commit_compare', title: '工作区变动预审', user_prompt: '', base_ref: 'HEAD', head_ref: 'WORKTREE', use_llm: false,
  })
  expect(window.location.hash).toBe('#/projects/1/pulls/20')
  expect(app.text()).toContain('入口校验改动')
})

it('报告跳转源码后，浏览器后退恢复原报告详情，前进恢复源码定位', async () => {
  const report = '#/projects/1/pulls/12'
  window.history.replaceState(null, '', '/' + report)
  const app = await render()
  await button('文件差异 1', '.pr-tabs').trigger('click')
  const previousLength = history.length
  await button('查看新版源码').trigger('click')
  await flushPromises()
  expect(history.length).toBe(previousLength + 1)
  expect(location.hash).toBe('#/projects/1/code')
  expect(app.get('.highlighted .gutter-ln').text()).toBe('2')
  const traverse = async (delta: number) => {
    const changed = new Promise(resolve => window.addEventListener('hashchange', resolve, { once: true }))
    history.go(delta)
    await changed
    await flushPromises()
  }
  await traverse(-1)
  expect(location.hash).toBe(report)
  expect(app.get('.pr-detail-heading h2').text()).toContain(detail.title)
  expect(app.find('.pr-list-item').exists()).toBe(false)
  await traverse(1)
  expect(location.hash).toBe('#/projects/1/code')
  expect(app.get('.highlighted .gutter-ln').text()).toBe('2')
  expect(button('返回合并请求').exists()).toBe(true)
})

it('退出后以审核者重新登录，不发起配置请求', async () => {
  const app = await render()
  expect(mockApi).toHaveBeenCalledWith('/config')
  mockApi.mockClear()
  await relogin(second)
  expect(app.get('.user-role').text()).toBe('审核者')
  expect(app.find('button.ai-status-btn').exists()).toBe(false)
  expect(app.get('span.ai-status-btn').text()).toBe('AI 模型 · 未配置')
  expect(mockApi).toHaveBeenCalledWith('/projects')
  expect(mockApi).not.toHaveBeenCalledWith('/config')
})

it('成员提权后刷新仓库权限，并按实际协作者人数限制作者签署', async () => {
  let access: 'viewer' | 'collaborator' = 'viewer'
  mockApi.mockImplementation((async (path, method, payload) => {
    if (path === '/projects/1/members') {
      if (method === 'PUT') {
        access = (payload as { access_level: typeof access }).access_level
        return { ...viewer, access_level: access, is_owner: false }
      }
      return [{ ...owner, access_level: 'maintainer', is_owner: true }, { ...viewer, access_level: access, is_owner: false }]
    }
    return handler(path, method, payload)
  }) as typeof api)
  window.history.replaceState(null, '', '/#/projects/1/pulls/12')
  const app = await render()
  expect(app.findAll('button').some(item => item.text() === '审阅签署')).toBe(true)
  await button('仓库成员').trigger('click')
  await flushPromises()
  await app.get('[aria-label="reader 的仓库权限"]').setValue('collaborator')
  await flushPromises()
  expect(mockApi.mock.calls.filter(([path]) => path === '/projects')).toHaveLength(2)
  expect(app.text()).toContain('多人协作仓库需由其他协作者审阅签署')
  expect(app.findAll('button').some(item => item.text() === '审阅签署')).toBe(false)
})

it('保留源码到提交历史、Git 写操作和从提交发起分支合并请求的流程', async () => {
  const app = await render()
  await button('仓库设置').trigger('click')
  await app.get('input[name=editProjectName]').setValue('改名仓库')
  await app.get('.edit-inline').trigger('submit')
  await flushPromises()
  expect(app.get('.repo-name').text()).toBe('改名仓库')
  await button('提交与分支').trigger('click')
  await flushPromises()
  await button('新建功能分支').trigger('click')
  await app.get('[name=branchName]').setValue('feature/example')
  await app.get('.branch-tools form').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/git/branches', 'POST', { name: 'feature/example' })
  const statusRequests = () => mockApi.mock.calls.filter(([path]) => path.endsWith('/git/status')).length
  const before = statusRequests()
  await button('全部暂存').trigger('click')
  await flushPromises()
  await button('全部取消暂存').trigger('click')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/git/unstage', 'POST', { files: [], all: true })
  expect(statusRequests()).toBe(before)
  await button('全部暂存').trigger('click')
  await flushPromises()
  await app.get('[name=commitMessage]').setValue('校验入口')
  await app.get('.git-commit-box').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/git/commit', 'POST', { message: '校验入口' })
  await button('下一页').trigger('click')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/commits?offset=20')
  await button('发起合并请求').trigger('click')
  await flushPromises()
  await app.get('.pr-form').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/analyses', 'POST', expect.objectContaining({ task_type: 'pull_request' }))
})

it('默认从 Git 链接克隆，省略空名称并展示服务端推断的仓库名', async () => {
  const app = await render()
  await button('接入仓库').trigger('click')
  await flushPromises()
  const form = app.get('.form-panel')
  const remote = button('GitHub / Git 链接')
  expect(remote.attributes('aria-pressed')).toBe('true')
  expect(remote.get('svg').attributes('data-icon')).toBe('github')
  expect(form.find('[name=repositoryPath]').exists()).toBe(false)
  expect(form.text()).not.toContain('允许目录')
  const url = form.get<HTMLInputElement>('[name=remoteUrl]')
  expect(url.element.required).toBe(true)
  expect(url.element.maxLength).toBe(1000)
  expect(url.element.placeholder).toBe('https://github.com/owner/repo.git')
  const name = form.get<HTMLInputElement>('[name=projectName]')
  expect(name.element.required).toBe(false)
  expect(name.element.placeholder).toBe('留空将自动从链接推断')
  await url.setValue('   ')
  await form.trigger('submit')
  expect(mockApi).not.toHaveBeenCalledWith('/projects', 'POST', expect.anything())

  const link = 'https://github.com/owner/sample.git'
  await url.setValue(` ${link} `)
  await name.setValue('  ')
  await form.get('[name=description]').setValue('  示例  ')
  await form.get('[name=reviewerId]').setValue(second.id)
  let finish!: (result: Project) => void
  mockApi.mockReturnValueOnce(new Promise<Project>(resolve => { finish = resolve }))
  await form.trigger('submit')
  expect(mockApi).toHaveBeenLastCalledWith('/projects', 'POST', {
    remote_url: link, description: '示例', reviewer_id: second.id,
  })
  const submit = form.get<HTMLButtonElement>('button[type=submit]')
  expect(submit.text()).toBe('正在克隆仓库…')
  expect(submit.element.disabled).toBe(true)
  expect(button('本地工作副本').attributes('disabled')).toBeDefined()
  finish({ ...project, id: 2, name: 'sample', repository_path: 'D:/example/sample', my_access: 'maintainer' })
  await flushPromises()
  expect(app.find('.form-panel').exists()).toBe(false)
  expect(app.get('.repo-name').text()).toBe('sample')
  await app.get('.repo-tabs button:last-child').trigger('click')
  expect(app.getComponent(ReviewView).props('canFetch')).toBe(true)
  await button('新建分析').trigger('click')
  expect(button('同步远端分支').get('svg').attributes('data-icon')).toBe('refresh')
})

it('切换来源时只提交当前来源，服务器克隆带所有者，重新打开时清空表单', async () => {
  mode = 'server'; actor = admin
  const app = await render()
  await button('接入仓库').trigger('click')
  await flushPromises()
  const local = button('本地工作副本')
  expect(local.get('svg').attributes('data-icon')).toBe('hard-drive')
  await local.trigger('click')
  expect(local.attributes('aria-pressed')).toBe('true')
  expect(local.classes()).toContain('active')
  expect(button('GitHub / Git 链接').attributes('aria-pressed')).toBe('false')
  expect(app.find('[name=remoteUrl]').exists()).toBe(false)
  const path = app.get<HTMLInputElement>('[name=repositoryPath]')
  expect(path.element.required).toBe(true)
  expect(app.get<HTMLInputElement>('[name=projectName]').element.required).toBe(true)
  await path.setValue('/repositories/local')
  await app.get('[name=ownerId]').setValue(owner.id)
  await app.get('.form-panel').trigger('submit')
  expect(mockApi).not.toHaveBeenCalledWith('/projects', 'POST', expect.anything())
  await button('GitHub / Git 链接').trigger('click')
  const link = 'https://example.test/team/tool.git'
  await app.get('[name=remoteUrl]').setValue(link)
  await app.get('[name=projectName]').setValue('  自定义名称  ')
  await app.get('[name=description]').setValue('自定义说明')
  await app.get('[name=reviewerId]').setValue(second.id)
  await app.get('.form-panel').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects', 'POST', {
    remote_url: link, name: '自定义名称', description: '自定义说明', owner_id: owner.id, reviewer_id: second.id,
  })
  await button('接入仓库').trigger('click')
  await flushPromises()
  for (const field of ['remoteUrl', 'projectName', 'description']) {
    expect(app.get<HTMLInputElement>(`[name=${field}]`).element.value).toBe('')
  }
  expect(app.get<HTMLSelectElement>('[name=ownerId]').element.selectedIndex).toBe(0)
  expect(app.get<HTMLSelectElement>('[name=reviewerId]').element.selectedIndex).toBe(0)
  await button('本地工作副本').trigger('click')
  expect(app.get<HTMLInputElement>('[name=repositoryPath]').element.value).toBe('')
})

it('服务器管理员不请求开发接口，可接入服务器仓库', async () => {
  mode = 'server'; actor = admin
  window.history.replaceState(null, '', '/#/projects/1/pulls/12')
  const app = await render()
  expect(app.find('[aria-label=快速切换账号]').exists()).toBe(false)
  expect(mockApi.mock.calls.filter(([path]) => path.startsWith('/dev/'))).toEqual([])
  expect(app.find('[role=alert]').exists()).toBe(false)
  expect(app.get('.repo-name').text()).toBe(project.name)
  expect(app.get('.pr-detail-heading h2').text()).toContain(detail.title)
  await button('成员与权限').trigger('click')
  await flushPromises()
  await button('全局用户管理').trigger('click')
  await flushPromises()
  expect(app.get('[role=dialog]').text()).toContain('样例仓库 · 可维护')
  await app.get('[aria-label=关闭成员与权限]').trigger('click')
  await button('AI 模型 · 未配置').trigger('click')
  await flushPromises()
  expect(app.get('[aria-label="AI 设置"]').text()).toContain('AI 模型接口')
  await app.get('[aria-label=关闭模型设置]').trigger('click')
  await button('接入仓库').trigger('click')
  await flushPromises()
  await button('本地工作副本').trigger('click')
  expect(app.text()).toContain('/repositories')
  await app.get('[name=projectName]').setValue('新仓库')
  await app.get('[name=repositoryPath]').setValue('/repositories/new')
  await app.get('[name=ownerId]').setValue(owner.id)
  await app.get('.form-panel').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects', 'POST', { name: '新仓库', description: '', repository_path: '/repositories/new', owner_id: owner.id, reviewer_id: null })
  expect(app.get('.repo-name').text()).toBe('新仓库')
})

it('加载和登录页无工作台导航，登录失败可关闭提示并重试，退出回到登录页', async () => {
  actor = null
  const app = wrapper = mount(App)
  expect(app.get('[role=status]').text()).toBe('加载中…')
  expect(app.find('.workspace-sidebar').exists()).toBe(false)
  await flushPromises()
  expect(app.find('.workspace-sidebar, .workspace-topbar').exists()).toBe(false)
  expect(app.get('.auth-topbar .logo').text()).toContain('ImpactTrace')
  expect(app.findAll('.auth-topbar button')).toHaveLength(5)
  expect(app.findAll('.landing-switcher .landing-pill')).toHaveLength(4)
  await app.get('.auth-topbar [aria-label=切换明暗主题]').trigger('click')
  expect(document.documentElement.dataset.theme).toBe('dark')
  expect(app.find('.auth-stage form').exists()).toBe(true)
  await app.get('[name=username]').setValue('owner')
  await app.get('[name=password]').setValue('wrong-password')
  await app.get('form').trigger('submit')
  await flushPromises()
  expect(app.get('[role=alert]').text()).toContain('登录失败')
  await app.get('[aria-label=关闭提示]').trigger('click')
  expect(app.find('[role=alert]').exists()).toBe(false)
  await app.get('[name=password]').setValue('good-password')
  await app.get('form').trigger('submit')
  await flushPromises()
  expect(app.get('.sidebar-user-card .user-name').text()).toBe(owner.username)
  await button('退出').trigger('click')
  await flushPromises()
  expect(app.find('.workspace-sidebar, .workspace-topbar').exists()).toBe(false)
  expect(app.text()).toContain('登录代码审阅工作台')
})

it('首次进入加载历史，切换上下文、仓库视图和抽屉后保留消息、草稿与页签', async () => {
  chatRoutes(1, 'chats/messages', 'POST', { question: '之前的问题', revision: init })
  const app = await render()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/chats')
  await app.get('.topbar-qa-btn').trigger('click')
  expect(button('对话问答').attributes('aria-pressed')).toBe('true')
  expect(app.get('.chat-messages').text()).toContain('之前的问题')
  await app.get('textarea[name=drawerQuestion]').setValue('尚未发送的问题')
  await button('接口服务', '.topology-canvas').trigger('click')
  expect(app.get('.chat-context').text()).toContain('当前上下文：接口服务')
  await button('切回全仓').trigger('click')
  expect(app.find('.chat-context').exists()).toBe(false)
  expect(app.get('.chat-messages').text()).toContain('之前的问题')
  expect(app.get<HTMLTextAreaElement>('textarea[name=drawerQuestion]').element.value).toBe('尚未发送的问题')
  await button('问题批注 (1)').trigger('click')
  await app.get('[aria-label=关闭详情抽屉]').trigger('click')
  await button('代码仓库').trigger('click')
  await flushPromises()
  await app.get('.topbar-qa-btn').trigger('click')
  expect(button('问题批注 (1)').attributes('aria-pressed')).toBe('true')
  await button('对话问答').trigger('click')
  expect(app.get<HTMLTextAreaElement>('textarea[name=drawerQuestion]').element.value).toBe('尚未发送的问题')
  expect(app.get('.chat-messages').text()).toContain('之前的问题')
  expect(mockApi.mock.calls.filter(([path]) => path === '/projects/1/chats')).toHaveLength(1)
  await button(`${appPath}:L2`, '.qa-answer').trigger('click')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith(`/projects/1/files?revision=${init}&limit=3500`)
  expect(app.get('.code-line-row.highlighted .gutter-ln').text()).toBe('2')
})

it('空态按全仓和聚焦上下文提供快捷问题，快捷发送时保留手写草稿', async () => {
  const app = await render()
  await app.get('.topbar-qa-btn').trigger('click')
  const prompts = () => app.findAll('.chat-welcome .prompt-chips button').map(item => item.text())
  expect(app.get('.chat-welcome h4').text()).toContain('仓库')
  expect(prompts()).toEqual(['这个项目的整体架构是如何分层的？', '核心数据流是从哪里进出的？', '新人上手建议优先阅读哪些文件？'])
  await button('接口服务', '.topology-canvas').trigger('click')
  expect(prompts()).toEqual(['这里的核心职责和实现逻辑是什么？', '哪些上游模块或调用方依赖这里？', '如果改动这里，最需要注意哪些风险？'])
  const input = app.get<HTMLTextAreaElement>('textarea[name=drawerQuestion]')
  await input.setValue('还没写完的草稿')
  let finish = () => {}
  mockApi.mockImplementationOnce((async (path, method, body) => {
    await new Promise<void>(resolve => { finish = resolve })
    return handler(path, method, body)
  }) as typeof api)
  const prompt = prompts()[1]
  await button(prompt).trigger('click')
  expect(app.find('.chat-welcome').exists()).toBe(false)
  expect(app.get('.chat-question p').text()).toBe(prompt)
  expect(app.get('.chat-question .badge').text()).toBe('接口服务')
  expect(app.get('.qa-thinking[role=status]').text()).toBe('正在结合源码思考…')
  expect(app.get('.chat-send').attributes('disabled')).toBeDefined()
  await button('切回全仓').trigger('click')
  expect(app.get('.chat-question .badge').text()).toBe('接口服务')
  finish()
  await flushPromises()
  expect(app.find('.qa-thinking').exists()).toBe(false)
  expect(app.find('.prompt-chips').exists()).toBe(false)
  expect(app.findAll('.chat-question')).toHaveLength(1)
  expect(app.get('.qa-answer').text()).toContain('该组件负责解析请求')
  expect(input.element.value).toBe('还没写完的草稿')
})

it('Shift+Enter 和中文选词不提交，Enter 只发送一次，多行输入随内容增高和复位', async () => {
  const app = await render()
  await app.get('.topbar-qa-btn').trigger('click')
  const input = app.get<HTMLTextAreaElement>('textarea[name=drawerQuestion]')
  const log = app.get<HTMLElement>('.chat-messages').element
  Object.defineProperty(log, 'scrollHeight', { value: 380 })
  log.scrollTo = vi.fn()
  Object.defineProperty(input.element, 'scrollHeight', { get: () => input.element.value.length * 20 })
  const enter = (options: KeyboardEventInit = {}) => input.element.dispatchEvent(
    new KeyboardEvent('keydown', { key: 'Enter', cancelable: true, ...options }))
  await input.setValue('   ')
  expect(app.get('.chat-send').attributes('disabled')).toBeDefined()
  await input.setValue('第一行')
  expect(input.element.style.height).toBe('60px')
  expect(enter({ shiftKey: true })).toBe(true)
  await input.setValue('第一行\n第二行')
  expect(input.element.style.height).toBe('120px')
  expect(enter({ isComposing: true })).toBe(true)
  expect(enter({ keyCode: 229 })).toBe(true)
  await input.trigger('compositionstart')
  expect(enter()).toBe(true)
  await input.trigger('compositionend')
  const sends = () => mockApi.mock.calls.filter(([path]) => path.endsWith('/chats/messages'))
  expect(sends()).toHaveLength(0)
  expect(enter()).toBe(false)
  enter()
  await flushPromises()
  expect(sends()).toHaveLength(1)
  expect(app.get('.chat-question p').text()).toBe('第一行\n第二行')
  expect(log.scrollTo).toHaveBeenCalledWith({ top: 380, behavior: 'smooth' })
  expect(input.element.style.height).toBe('36px')
  expect(input.element.value).toBe('')
})

it('助手使用安全 Markdown，问题、原始 HTML 和非白名单链接不会变成可执行内容', async () => {
  const question = '**原文**\n<img src=x onerror=alert(1)>'
  chatRoutes(1, 'chats/messages', 'POST', { question })
  chats.get('1:1')![0].messages[1].content = [
    '**重点** 和 `parse()`', '下一行', '', '- 入口', '- 出口', '', '> 引用', '',
    '```ts', 'const id = 1', '```', '', '<script>alert(1)</script><img src=x onerror=alert(2)>',
    '[说明](https://example.org) [文档](http://docs.test) [反馈](mailto:test@example.org)',
    '[拒绝](javascript:alert%281%29) [拒绝](data:text/html,x) [拒绝](//evil.test) [拒绝](/relative)',
    '![远程图片](https://example.org/image.png) https://example.org',
  ].join('\n')
  const app = await render()
  await app.get('.topbar-qa-btn').trigger('click')
  const answer = app.get('.chat-markdown')
  expect(app.get('.chat-question p').text()).toBe(question)
  expect(app.find('.chat-question strong, .chat-messages script, .chat-messages img').exists()).toBe(false)
  expect(answer.get('strong').text()).toBe('重点')
  expect(answer.get('p code').text()).toBe('parse()')
  expect(answer.find('p br').exists()).toBe(true)
  expect(answer.findAll('ul li').map(item => item.text())).toEqual(['入口', '出口'])
  expect(answer.get('blockquote').text()).toBe('引用')
  expect(answer.get('pre code').text()).toBe('const id = 1')
  expect(answer.text()).toContain('<script>alert(1)</script>')
  const links = answer.findAll('a')
  expect(links.map(link => link.attributes('href'))).toEqual(['https://example.org', 'http://docs.test', 'mailto:test@example.org'])
  for (const link of links) expect(link.attributes()).toMatchObject({ target: '_blank', rel: 'noopener noreferrer' })
  expect(app.get('.qa-answer > ul').text()).toContain('入口参数')
  expect(app.get('.qa-answer .code-chip').text()).toBe(appPath + ':L2')
})

it('新建对话，沿用会话 ID 多轮追问，切换和删除会话后显示正确记录', async () => {
  chatRoutes(1, 'chats/messages', 'POST', { question: '已有对话' })
  const app = await render()
  await button('接口服务', '.topology-canvas').trigger('click')
  await app.get('.chat-session-bar [aria-label=新建对话]').trigger('click')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/chats', 'POST', {})
  expect(app.findAll('.chat-message')).toHaveLength(0)
  const picker = app.get<HTMLSelectElement>('[aria-label=选择对话]')
  const activeId = Number(picker.element.value)
  expect(activeId).toBe(11)
  await app.get('textarea[name=drawerQuestion]').setValue('这个模块的职责是什么？')
  await app.get('.chat-composer').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/chats/messages', 'POST', {
    thread_id: activeId, question: '这个模块的职责是什么？', revision: head,
    target_path: appPath, target_line: 2, target_label: '接口服务',
  })
  expect(app.get('.chat-question .badge').text()).toBe('接口服务')
  expect(app.get('.qa-answer li').text()).toBe('入口参数')
  expect(picker.get('option:checked').text()).toBe('这个模块的职责是什么？')
  await button('切回全仓').trigger('click')
  await app.get('textarea[name=drawerQuestion]').setValue('全仓还有哪些模块？')
  await app.get('.chat-composer').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/chats/messages', 'POST', {
    thread_id: activeId, question: '全仓还有哪些模块？', revision: 'HEAD',
  })
  expect(app.findAll('.chat-message')).toHaveLength(4)
  expect(app.findAll('.chat-question').map(item => item.get('p').text())).toEqual(['这个模块的职责是什么？', '全仓还有哪些模块？'])
  expect(app.get<HTMLTextAreaElement>('textarea[name=drawerQuestion]').element.value).toBe('')
  await picker.setValue('10')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/chats/10')
  expect(app.get('.chat-question').text()).toContain('已有对话')
  await app.get('.chat-session-bar [aria-label=删除对话]').trigger('click')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/chats/10', 'DELETE')
  expect(picker.findAll('option')).toHaveLength(1)
  expect(app.findAll('.chat-message')).toHaveLength(4)

  app.unmount()
  const reloaded = await render()
  await reloaded.get('.topbar-qa-btn').trigger('click')
  expect(reloaded.findAll('.chat-message')).toHaveLength(4)
})

it('退出重登或切换仓库时，各自读取并恢复独立的聊天记录和草稿', async () => {
  projects = [project, { ...project, id: 2, name: '另一仓库' }]
  chatRoutes(1, 'chats/messages', 'POST', { question: '所有者对话' })
  chatRoutes(2, 'chats/messages', 'POST', { question: '另一仓库对话' })
  actor = viewer
  chatRoutes(1, 'chats/messages', 'POST', { question: '浏览者对话' })
  actor = owner
  const app = await render()
  await app.get('.topbar-qa-btn').trigger('click')
  await app.get('textarea[name=drawerQuestion]').setValue('所有者草稿')
  await relogin(viewer)
  await app.get('.topbar-qa-btn').trigger('click')
  expect(app.get('.chat-question').text()).toBe('浏览者对话')
  expect(app.get<HTMLTextAreaElement>('textarea[name=drawerQuestion]').element.value).toBe('')
  await app.get('textarea[name=drawerQuestion]').setValue('浏览者草稿')
  await relogin(owner)
  await app.get('.topbar-qa-btn').trigger('click')
  expect(app.get('.chat-question').text()).toBe('所有者对话')
  expect(app.get<HTMLTextAreaElement>('textarea[name=drawerQuestion]').element.value).toBe('所有者草稿')
  await button('另一仓库', '[aria-label=仓库列表]').trigger('click')
  await flushPromises()
  await app.get('.topbar-qa-btn').trigger('click')
  expect(mockApi).toHaveBeenCalledWith('/projects/2/chats')
  expect(app.get('.chat-question').text()).toBe('另一仓库对话')
  expect(app.get<HTMLTextAreaElement>('textarea[name=drawerQuestion]').element.value).toBe('')
  await button(project.name, '[aria-label=仓库列表]').trigger('click')
  await flushPromises()
  await app.get('.topbar-qa-btn').trigger('click')
  expect(app.get('.chat-question').text()).toBe('所有者对话')
  expect(app.get<HTMLTextAreaElement>('textarea[name=drawerQuestion]').element.value).toBe('所有者草稿')
})

it('账号切换后才返回的消息仍写回发起账号的会话', async () => {
  projects = [project, { ...project, id: 2, name: '另一仓库' }]
  let finishSend = () => {}
  mockApi.mockImplementation((async (path, method, payload) => {
    const response = handler(path, method, payload)
    if (path.endsWith('/chats/messages')) await new Promise<void>(resolve => { finishSend = resolve })
    return response
  }) as typeof api)
  const app = await render()
  await app.get('.topbar-qa-btn').trigger('click')
  await app.get('textarea[name=drawerQuestion]').setValue('正在等待的旧账号消息')
  await app.get('.chat-composer').trigger('submit')
  expect(app.get('.qa-thinking').text()).toBe('正在结合源码思考…')
  await button('另一仓库', '[aria-label=仓库列表]').trigger('click')
  await flushPromises()
  await app.get('.topbar-qa-btn').trigger('click')
  expect(app.findAll('.chat-message')).toHaveLength(0)
  await button(project.name, '[aria-label=仓库列表]').trigger('click')
  await flushPromises()
  await app.get('.topbar-qa-btn').trigger('click')
  expect(app.get('.chat-question').text()).toBe('正在等待的旧账号消息')
  expect(app.find('.qa-thinking').exists()).toBe(true)
  await relogin(viewer)
  await app.get('.topbar-qa-btn').trigger('click')
  expect(app.findAll('.chat-message')).toHaveLength(0)
  finishSend()
  await flushPromises()
  expect(app.findAll('.chat-message')).toHaveLength(0)
  expect(mockApi.mock.calls.filter(([path]) => path === '/projects/1/chats')).toHaveLength(2)
  await relogin(owner)
  await app.get('.topbar-qa-btn').trigger('click')
  expect(app.get('.chat-question').text()).toBe('正在等待的旧账号消息')
  expect(app.find('.qa-thinking').exists()).toBe(false)
  expect(app.findAll('.chat-message')).toHaveLength(2)
})

it('历史加载失败后可以重试，发送失败时草稿保留', async () => {
  let loads = 0
  let fail = () => {}
  mockApi.mockImplementation((async (path, method, payload) => {
    if (path === '/projects/1/chats' && ++loads <= 2) throw new ApiError(503, '会话暂不可用')
    if (path.endsWith('/chats/messages')) {
      await new Promise<void>(resolve => { fail = resolve })
      throw new ApiError(503, '提问暂不可用')
    }
    return handler(path, method, payload)
  }) as typeof api)
  const app = await render()
  await app.get('.topbar-qa-btn').trigger('click')
  await flushPromises()
  expect(app.get('.drawer-chat [role=alert]').text()).toContain('会话暂不可用')
  await button('重试加载').trigger('click')
  await flushPromises()
  const input = app.get<HTMLTextAreaElement>('textarea[name=drawerQuestion]')
  const draft = '  重试用的草稿\n第二行 '
  await input.setValue(draft)
  await app.get('.chat-composer').trigger('submit')
  expect(app.get('.chat-question').text()).toBe(draft.trim())
  expect(app.find('.qa-thinking').exists()).toBe(true)
  expect(input.element.value).toBe('')
  fail()
  await flushPromises()
  expect(app.get('.drawer-chat [role=alert]').text()).toContain('提问暂不可用')
  expect(app.findAll('.chat-message')).toHaveLength(0)
  expect(input.element.value).toBe(draft)
  expect(app.find('.chat-welcome').exists()).toBe(true)
})

it('切换并记住明暗主题，拒绝无效的已存设置', async () => {
  localStorage.setItem('impacttrace-theme', 'invalid')
  const app = await render()
  expect(document.documentElement.dataset.theme).toBe('light')
  const toggle = app.get('[aria-label=切换明暗主题]')
  expect(toggle.text()).toBe('深色')
  expect(toggle.get('svg').attributes('data-icon')).toBe('moon')
  await toggle.trigger('click')
  expect(document.documentElement.dataset.theme).toBe('dark')
  expect(localStorage.getItem('impacttrace-theme')).toBe('dark')
  expect(toggle.text()).toBe('浅色')
  expect(toggle.get('svg').attributes('data-icon')).toBe('sun')
  app.unmount()
  const reloaded = await render()
  expect(document.documentElement.dataset.theme).toBe('dark')
  await reloaded.get('[aria-label=切换明暗主题]').trigger('click')
  expect(document.documentElement.dataset.theme).toBe('light')
  expect(localStorage.getItem('impacttrace-theme')).toBe('light')
})

it('滚动超过 180px 显示回到顶部按钮，抽屉打开时让出位置', async () => {
  const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
  vi.stubGlobal('scrollY', 180)
  const app = await render()
  expect(app.find('.back-to-top').exists()).toBe(false)
  vi.stubGlobal('scrollY', 181)
  window.dispatchEvent(new Event('scroll'))
  await app.vm.$nextTick()
  expect(app.get('.back-to-top').classes()).not.toContain('beside-drawer')
  await app.get('.topbar-qa-btn').trigger('click')
  expect(app.get('.back-to-top').classes()).toContain('beside-drawer')
  await app.get('.back-to-top').trigger('click')
  expect(scrollTo).toHaveBeenCalledExactlyOnceWith({ top: 0, behavior: 'smooth' })
  vi.stubGlobal('scrollY', 0)
  window.dispatchEvent(new Event('scroll'))
  await app.vm.$nextTick()
  expect(app.find('.back-to-top').exists()).toBe(false)
})


it('只列出审核者，可在创建项目时指定，并从仓库设置清除或重新指派', async () => {
  const app = await render()
  await button('接入仓库').trigger('click')
  await flushPromises()
  await button('本地工作副本').trigger('click')
  expect(app.findAll('[name=reviewerId] option').map(node => node.text())).toEqual(['不指定审核者', second.username])
  await app.get('[name=projectName]').setValue('本地工作区')
  await app.get('[name=repositoryPath]').setValue('D:/example/new')
  await app.get('[name=reviewerId]').setValue(second.id)
  await app.get('.form-panel').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects', 'POST', {
    name: '本地工作区', repository_path: 'D:/example/new', description: '', reviewer_id: second.id,
  })
  await button('仓库设置').trigger('click')
  await flushPromises()
  expect(app.get<HTMLSelectElement>('[name=editReviewerId]').element.selectedOptions[0].text).toBe(second.username)
  await app.get('[name=editReviewerId] option').setValue()
  await app.get('.edit-inline').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/2', 'PATCH', expect.objectContaining({ reviewer_id: null }))
  await button('仓库设置').trigger('click')
  await app.get('[name=editReviewerId]').setValue(second.id)
  await app.get('.edit-inline').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/2', 'PATCH', expect.objectContaining({ reviewer_id: second.id }))
})

it.each([
  ['user', undefined, false, false], ['user', 'viewer', false, false], ['reviewer', 'viewer', false, false],
  ['reviewer', 'maintainer', false, true], ['developer', 'collaborator', true, false], ['admin', undefined, true, true],
] as const)('权限组合 %s / %s 的写入和签署入口独立', async (role, access, canWrite, canSign) => {
  actor = { ...owner, id: 99, role }
  mockApi.mockImplementation((async (path, method, body) => path === '/projects'
    ? [{ ...project, my_access: access }] : handler(path, method, body)) as typeof api)
  const app = await render()
  await button('提交与分支').trigger('click')
  expect(app.find('.git-commit-box').exists()).toBe(canWrite)
  expect(app.text().includes('预览工作区拓扑影响')).toBe(canWrite)
  await app.get('.repo-tabs button:last-child').trigger('click')
  expect(app.getComponent(ReviewView).props('canFetch')).toBe(canWrite)
  expect(app.text().includes('新建分析')).toBe(canWrite)
  await app.get('.pr-list-item').trigger('click')
  await flushPromises()
  expect(app.text().includes('审阅签署')).toBe(canSign)
  expect(app.text().includes('重新分析（重试）')).toBe(canWrite)
  if (role === 'reviewer') {
    expect(app.text()).not.toMatch(/仓库设置|接入仓库|仓库成员/)
    expect(mockApi).not.toHaveBeenCalledWith('/config')
  }
})

it('从历史提交发起 PR 时即使 main 存在也始终使用实际父提交', async () => {
  const parent = 'c'.repeat(40)
  mockApi.mockImplementation((async (path, method, body) => path.endsWith('/commits/' + head)
    ? { ...commitDetail, parents: [parent] } : handler(path, method, body)) as typeof api)
  const app = await render()
  await button('提交与分支').trigger('click')
  await app.get('.seg-tabs button:last-child').trigger('click')
  await flushPromises()
  await button('发起合并请求').trigger('click')
  expect(app.get<HTMLSelectElement>('[name=baseRef]').element.value).toBe(parent)
  await app.get('.pr-form').trigger('submit')
  expect(mockApi).toHaveBeenCalledWith('/projects/1/analyses', 'POST', expect.objectContaining({ base_ref: parent, head_ref: head }))
})

it('报告全仓问答绑定固定提交，代码浏览切换后提示新版本并响应 Escape', async () => {
  const pinned = 'd'.repeat(40)
  analyses = [{ ...detail, head_sha: pinned }]
  window.history.replaceState(null, '', '/#/projects/1/pulls/12')
  mockApi.mockImplementation((async (path, method, body) => path.includes('/files?revision=WORKTREE')
    ? { files: [], revision: 'WORKTREE', truncated: false } : handler(path, method, body)) as typeof api)
  const app = await render()
  await app.get('.topbar-qa-btn').trigger('click')
  expect(app.get('.drawer-chat').text()).toContain(pinned.slice(0, 8))
  await app.get('.prompt-chips button').trigger('click')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/chats/messages', 'POST', expect.objectContaining({ revision: pinned }))
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
  await app.vm.$nextTick()
  expect(app.find('.inspector-drawer').exists()).toBe(false)
  await button('代码仓库').trigger('click')
  await flushPromises()
  await app.get('.topbar-qa-btn').trigger('click')
  await app.get('[name=codeRefSelect]').setValue('WORKTREE')
  await flushPromises()
  expect(app.get('.drawer-chat').text()).toContain('当前问答版本 · WORKTREE')
  expect(app.get('.drawer-chat').text()).toContain('已从 ' + head.slice(0, 8) + ' 切换版本')
  expect(app.get('.chat-messages').text()).toContain('历史版本 ' + pinned.slice(0, 8))
})

it('子组件自行处理过期请求时也能清除会话与报告路由', async () => {
  const actual = await vi.importActual<typeof import('../src/api')>('../src/api')
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ detail: '会话过期' }, { status: 401 })))
  window.history.replaceState(null, '', '/#/projects/1/pulls/12')
  const app = await render()
  mockApi.mockImplementationOnce(actual.api)
  await button('检查与覆盖率').trigger('click')
  await flushPromises()
  expect(app.text()).toContain('登录代码审阅工作台')
  expect(app.find('.workspace-topbar, .workspace-sidebar').exists()).toBe(false)
  expect(window.location.hash).toBe('')
})

it('拓扑边跳转到首个锚点，并在数据模型详情中显示所有字段及两个方向的外键约束', async () => {
  const graph = structuredClone(topology)
  graph.l1.edges[0] = { ...graph.l1.edges[0], anchors: [anchor, { ...anchor, line: 8 }], kind: 'call' }
  const entity = graph.dataGraph.nodes[0]
  entity.fields.push(...[3, 4, 5, 6, 7].map(line => ({ name: 'column_' + line, type: 'text', line })))
  entity.fieldCount = entity.fields.length
  Object.assign(graph.dataGraph.edges[0], { onDelete: 'CASCADE', onUpdate: 'RESTRICT' })
  mockApi.mockImplementation((async (path, method, body) => path.includes('/topology?') ? graph : handler(path, method, body)) as typeof api)
  const app = await render()
  await app.get('.topology-edge[role=button]').trigger('click')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/files?revision=' + graph.commit + '&limit=3500')
  expect(app.get('.highlighted .gutter-ln').text()).toBe('2')
  await button('架构拓扑').trigger('click')
  await flushPromises()
  await button('数据模型拓扑').trigger('click')
  await button('任务表').trigger('click')
  await button('当前详情').trigger('click')
  expect(app.get('.drawer-text').text()).toContain('id · integer · 主键')
  expect(app.get('.drawer-text').text()).toContain('column_7 · text · 第 7 行')
  for (const table of ['任务表', '账户表']) {
    await button(table).trigger('click')
    expect(app.get('.drawer-text').text()).toContain('tasks.owner_id 引用 accounts.id · onDelete CASCADE · onUpdate RESTRICT')
  }
})
