import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api, ApiError, type AdminUserItem, type Project, type ProjectMemberItem, type User } from '../src/api'
import AdminAccessModal from '../src/components/AdminAccessModal.vue'
import TopologyCanvas from '../src/components/TopologyCanvas.vue'

vi.mock('../src/api', async importOriginal => ({ ...await importOriginal<typeof import('../src/api')>(), api: vi.fn() }))
const mockApi = vi.mocked(api)
beforeEach(() => { mockApi.mockReset() })
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

it('lays out the graph, drops orphan edges, merges duplicates, and supports pan, zoom, and drill-down', async () => {
  const wrapper = mount(TopologyCanvas, {
    props: {
      nodes: [
        { id: 'a', title: '入口', subtitle: '请求', badgeText: '1 个子域', issueCount: 2, metricsText: '4 个文件', status: 'changed', canDrillDown: true },
        { id: 'b', title: '任务', subtitle: '处理队列', status: 'affected', fields: ['id', 'key', 'name', 'status', 'hidden'].map(name => ({ name, type: 'text', primary: name === 'id' })) },
      ],
      edges: [
        { from: 'a', to: 'b', weight: 2, label: '调用 2 次' },
        { from: 'a', to: 'b', weight: 1, label: '引用 1 次' },
        { from: 'a', to: 'missing' }, { from: 'missing', to: 'b' },
      ],
    },
  })
  const button = (text: string) => wrapper.findAll('button').find(button => button.text() === text)!
  const camera = () => wrapper.get('.topology-content').attributes('transform')
  const svg = wrapper.get('.topology-svg')
  const node = wrapper.get('[data-id=a]')
  const edgePath = () => wrapper.get('.topology-edge path').attributes('d')
  const horizontal = edgePath()
  expect(horizontal).toContain(' C ')
  expect(wrapper.findAll('.topology-edge')).toHaveLength(1)
  expect(wrapper.get('.topology-edge text').text()).toContain('引用 1 次')
  expect(node.get('.badge-red [data-icon=alert]').attributes('aria-hidden')).toBe('true')
  expect(node.text()).toContain('2 处批注')
  expect(node.text()).toContain('直接改动')
  expect(wrapper.get('[data-id=b]').text()).toContain('波及影响')
  expect(wrapper.findAll('.topology-fields li')).toHaveLength(4)
  expect(wrapper.text()).not.toContain('hidden')
  await button('入口').trigger('click')
  expect(wrapper.emitted('select')).toEqual([['a']])
  await wrapper.setProps({ selectedId: 'a' })
  expect(button('入口').attributes('aria-pressed')).toBe('true')
  expect(node.get('.topology-badge').text()).toBe('1 个子域')
  expect(node.get('.topology-drill span').text()).toBe('查看内部结构')
  expect(node.get('.drill-chevron').attributes('data-icon')).toBe('chevron-right')
  await node.get('.topology-drill').trigger('click')
  expect(wrapper.emitted('drillDown')).toEqual([['a']])
  expect(wrapper.emitted('select')).toHaveLength(1)
  await node.get('.topology-card').trigger('dblclick')
  expect(wrapper.emitted('drillDown')).toEqual([['a'], ['a']])

  await button('纵向 TB').trigger('click')
  expect(button('纵向 TB').attributes('aria-pressed')).toBe('true')
  expect(edgePath()).not.toBe(horizontal)
  await button('横向 LR').trigger('click')
  expect(edgePath()).toBe(horizontal)
  const fit = camera()
  await button('放大').trigger('click')
  expect(camera()).not.toBe(fit)
  await wrapper.get('.topology-scale').trigger('click')
  expect(wrapper.get('.topology-scale').text()).toBe('100%')
  await button('缩小').trigger('click')
  await button('适应画布').trigger('click')
  expect(camera()).toBe(fit)
  svg.element.dispatchEvent(new WheelEvent('wheel', { deltaY: -100, clientX: 80, clientY: 60 }))
  await wrapper.vm.$nextTick()
  const zoomed = camera()
  expect(zoomed).not.toBe(fit)
  for (const [event, x, y] of [['pointerdown', 3, 5], ['pointermove', 45, 8], ['pointerup', 45, 8]] as const) {
    const pointer = new MouseEvent(event, { clientX: x, clientY: y, bubbles: true })
    Object.defineProperty(pointer, 'pointerId', { value: 1 })
    svg.element.dispatchEvent(pointer)
    await wrapper.vm.$nextTick()
  }
  expect(camera()).not.toBe(zoomed)
  expect(svg.classes()).not.toContain('dragging')
  await wrapper.setProps({ nodes: [], emptyText: '此处没有组件' })
  expect(wrapper.text()).toContain('此处没有组件')
  expect(button('放大').attributes('disabled')).toBeDefined()
  wrapper.unmount()
})

it('integrates level navigation and preserves the crumb payload', async () => {
  const crumbs = [
    { id: 'root', label: '全仓全景' },
    { id: 'module', label: '界面', moduleId: 'ui' },
    { id: 'submodule', label: '详情', levelLabel: '文件明细', moduleId: 'ui', submoduleId: 'detail' },
  ]
  const wrapper = mount(TopologyCanvas, { props: { nodes: [], edges: [], canGoUp: true, breadcrumbs: crumbs } })
  const button = (name: string) => wrapper.findAll('button').find(item => item.text() === name)!
  expect(wrapper.get('.topology-level').text()).toBe('文件明细')
  await button('返回上级').trigger('click')
  await button('界面').trigger('click')
  await button('全仓全景').trigger('click')
  expect(wrapper.emitted('goUp')).toEqual([[]])
  expect(wrapper.emitted('navigateCrumb')).toEqual([[crumbs[1]], [crumbs[0]]])
  expect(button('详情').attributes('aria-current')).toBe('location')
  await wrapper.setProps({ canGoUp: false, breadcrumbs: crumbs.slice(0, 1) })
  expect(button('返回上级')).toBeUndefined()
  expect(wrapper.get('.topology-stage').classes()).toContain('stage-back')
  expect(wrapper.get('.topology-stage .topology-content').attributes('transform')).toContain('translate(')
  await wrapper.setProps({ breadcrumbs: [] })
  expect(wrapper.get('.topology-stage').classes()).toContain('stage-in')
  wrapper.unmount()
})

it('可下钻卡片的单击打开详情，双击标题直接进入内部，不触发详情', async () => {
  vi.useFakeTimers()
  const wrapper = mount(TopologyCanvas, {
    props: { nodes: [{ id: 'a', title: '入口', subtitle: '说明', canDrillDown: true }], edges: [] },
  })
  const title = wrapper.get('.topology-title')
  const click = (element: Element, detail: number) => element.dispatchEvent(new MouseEvent('click', { bubbles: true, detail }))
  click(title.element, 1)
  click(title.element, 2)
  await title.trigger('dblclick')
  vi.advanceTimersByTime(500)
  expect(wrapper.emitted('drillDown')).toEqual([['a']])
  expect(wrapper.emitted('select')).toBeUndefined()
  click(wrapper.get('.topology-subtitle').element, 1)
  vi.advanceTimersByTime(500)
  expect(wrapper.emitted('select')).toEqual([['a']])
  wrapper.unmount()
})

it('挂载和下一帧按 SVG 实际大小居中单节点，容器变窄时重新缩放并居中', async () => {
  const box = vi.spyOn(SVGSVGElement.prototype, 'getBoundingClientRect')
    .mockReturnValueOnce(new DOMRect(50, 90, 800, 400))
    .mockReturnValue(new DOMRect(50, 90, 720, 560))
  let frame!: FrameRequestCallback
  const cancel = vi.fn()
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => { frame = callback; return 13 })
  vi.stubGlobal('cancelAnimationFrame', cancel)
  let resize!: (entries: { contentRect: DOMRect }[]) => void
  const disconnect = vi.fn()
  vi.stubGlobal('ResizeObserver', class {
    constructor(callback: typeof resize) { resize = callback }
    observe() {}
    disconnect = disconnect
  })
  const wrapper = mount(TopologyCanvas, {
    props: { nodes: [{ id: 'a', title: '变更影响', subtitle: '说明', status: 'changed' }], edges: [] },
  })
  const checkCenter = async (width: number, height: number) => {
    await wrapper.vm.$nextTick()
    expect(wrapper.get('.topology-svg').attributes('viewBox')).toBe(`0 0 ${width} ${height}`)
    const node = wrapper.get('.topology-node')
    const [x, y, scale] = wrapper.get('.topology-content').attributes('transform')!.match(/-?[\d.]+/g)!.map(Number)
    const [left, top, w, h] = ['x', 'y', 'width', 'height'].map(name => Number(node.attributes(name)))
    expect(x + (left + w / 2) * scale).toBeCloseTo(width / 2)
    expect(y + (top + h / 2) * scale).toBeCloseTo(height / 2)
    expect(w * scale).toBeLessThanOrEqual(width)
  }
  await checkCenter(800, 400)
  frame(0)
  await checkCenter(720, 560)
  expect(box).toHaveBeenCalledTimes(2)
  resize([{ contentRect: new DOMRect(0, 0, 240, 220) }])
  await checkCenter(240, 220)
  wrapper.unmount()
  expect(cancel).toHaveBeenCalledWith(13)
  expect(disconnect).toHaveBeenCalledOnce()
})

it('keeps the strongest dense-graph links and reveals related links on hover or selection', async () => {
  const ids = ['a', 'b', 'c', 'd']
  const tones = ['ui', 'core', 'vision', 'io'] as const
  const nodes = ids.map((id, index) => ({ id, title: id, subtitle: '组件说明', tone: tones[index] }))
  const edges = ids.flatMap((from, index) => ids.filter(to => to !== from).map(to => ({
    from, to, label: `${from} → ${to}`, weight: from === 'a' && to === 'd' ? 1 : (index + 1) * 10 + ids.indexOf(to),
  })))
  const wrapper = mount(TopologyCanvas, { props: { nodes, edges: [...edges, { from: 'd', to: 'b', label: '合并证据' }] } })
  const edge = (from: string, to: string) => wrapper.find(`.topology-edge[data-from=${from}][data-to=${to}]`)
  const toggle = (label: string) => wrapper.findAll('button').find(item => item.text() === label)!
  const camera = wrapper.get('.topology-content').attributes('transform')
  expect(wrapper.findAll('.topology-edge').length).toBeLessThan(12)
  expect(wrapper.findAll('.topology-edge text')).toHaveLength(0)
  expect(edge('a', 'd').exists()).toBe(false)
  expect(edge('a', 'b').exists()).toBe(true)
  expect(edge('a', 'c').exists()).toBe(true)
  expect(edge('d', 'a').exists()).toBe(true)
  for (const [index, id] of ids.entries()) {
    expect(wrapper.get(`[data-id=${id}] .topology-card`).classes()).toContain(`tone-${tones[index]}`)
    expect(wrapper.get(`[data-id=${id}]`).attributes('width')).toBe('284')
  }

  await wrapper.get('[data-id=a]').trigger('pointerenter')
  expect(edge('a', 'd').classes()).toContain('edge-active')
  expect(edge('a', 'd').get('text').text()).toBe('a → d')
  expect(edge('d', 'b').classes()).toContain('edge-muted')
  expect(edge('d', 'b').find('text').exists()).toBe(false)
  expect(wrapper.get('.topology-content').attributes('transform')).toBe(camera)
  await wrapper.get('[data-id=a]').trigger('pointerleave')
  expect(edge('a', 'd').exists()).toBe(false)
  await wrapper.setProps({ selectedId: 'a' })
  expect(edge('a', 'd').classes()).toContain('edge-active')
  await wrapper.setProps({ selectedId: undefined })

  await toggle('精简连线').trigger('click')
  expect(toggle('全部连线').exists()).toBe(true)
  expect(wrapper.findAll('.topology-edge')).toHaveLength(12)
  expect(wrapper.findAll('.topology-edge text')).toHaveLength(12)
  expect(edge('d', 'b').get('text').text()).toContain('合并证据')
  await toggle('全部连线').trigger('click')
  expect(edge('a', 'd').exists()).toBe(false)

  await wrapper.setProps({ edges: [...edges.slice(0, 10), edges[0], { from: 'a', to: 'missing' }] })
  expect(wrapper.findAll('.topology-edge')).toHaveLength(10)
  expect(wrapper.findAll('.topology-edge text')).toHaveLength(10)
  expect(toggle('精简连线')).toBeUndefined()
  wrapper.unmount()
})

it('pans from a node after five pixels without selecting or drilling, and preserves click controls', async () => {
  const wrapper = mount(TopologyCanvas, {
    props: { nodes: [{ id: 'a', title: '界面', subtitle: '说明', canDrillDown: true }], edges: [] },
  })
  const card = wrapper.get('.topology-card')
  const drill = wrapper.get('.topology-drill')
  const camera = () => wrapper.get('.topology-content').attributes('transform')
  async function pointer(target: Element, event: string, x: number, y: number) {
    const input = new MouseEvent(event, { clientX: x, clientY: y, bubbles: true })
    Object.defineProperty(input, 'pointerId', { value: 1 })
    target.dispatchEvent(input)
    await wrapper.vm.$nextTick()
  }
  const before = camera()
  await pointer(card.element, 'pointerdown', 10, 10)
  await pointer(card.element, 'pointermove', 13, 14)
  expect(camera()).toBe(before)
  await pointer(card.element, 'pointermove', 40, 14)
  expect(camera()).not.toBe(before)
  await pointer(card.element, 'pointerup', 40, 14)
  await card.trigger('click')
  await card.trigger('dblclick')
  expect(wrapper.emitted('select')).toBeUndefined()
  expect(wrapper.emitted('drillDown')).toBeUndefined()

  const panned = camera()
  await pointer(card.element, 'pointerdown', 10, 10)
  await pointer(card.element, 'pointermove', 13, 14)
  await pointer(card.element, 'pointerup', 13, 14)
  await card.trigger('click')
  expect(camera()).toBe(panned)
  expect(wrapper.emitted('select')).toEqual([['a']])

  await pointer(drill.element, 'pointerdown', 10, 10)
  await pointer(drill.element, 'pointermove', 40, 14)
  await pointer(drill.element, 'pointerup', 40, 14)
  await drill.trigger('click')
  expect(camera()).toBe(panned)
  expect(wrapper.emitted('drillDown')).toEqual([['a']])
  wrapper.unmount()
})

const owner: User = { id: 1, username: 'owner', role: 'admin' }
const contributor: User = { id: 2, username: 'dev', role: 'user' }
const reader: User = { id: 3, username: 'reader', role: 'user' }
const project: Project = {
  id: 1, name: '公共接口', description: '', repository_path: '/sample', owner_id: 1,
  reviewer_id: null, created_at: 0, my_access: 'maintainer',
}
const owned: ProjectMemberItem = { ...owner, is_owner: true, access_level: 'maintainer' }
const dev: ProjectMemberItem = { ...contributor, is_owner: false, access_level: 'collaborator' }

it('adds, updates and removes members, then creates and updates global users', async () => {
  let members: ProjectMemberItem[] = [owned, dev]
  let users: AdminUserItem[] = [owner, contributor, reader].map(user => ({ ...user, memberships: [] }))
  mockApi.mockImplementation((async (path: string, method = 'GET', payload?: unknown) => {
    if (path.startsWith('/users/assignable')) return [owner, contributor, reader]
    if (path === '/projects/2/members') return [owned]
    if (path === '/projects/1/members') {
      if (method === 'GET') return members
      const body = payload as { user_id: number; access_level: ProjectMemberItem['access_level'] }
      const member = { ...[contributor, reader].find(user => user.id === body.user_id)!, is_owner: false, access_level: body.access_level }
      members = [...members.filter(existing => existing.id !== body.user_id), member]
      return member
    }
    if (path === '/projects/1/members/3') {
      members = members.filter(member => member.id !== 3)
      return undefined
    }
    if (path === '/admin/users' && method === 'POST') {
      const body = payload as User
      const created = { id: 4, username: body.username, role: body.role, memberships: [] }
      users = [...users, created]
      return created
    }
    if (path === '/admin/users') return { users: users.map(user => ({
      ...user, memberships: members.filter(member => member.id === user.id).map(member => ({
        project_id: 1, project_name: project.name, access_level: member.access_level,
      })),
    })) }
    if (path === '/admin/users/4') {
      const body = payload as Partial<User>
      users = users.map(user => user.id === 4 ? { ...user, role: body.role ?? user.role } : user)
      return users.find(user => user.id === 4)
    }
    throw new ApiError(404, '权限接口不存在')
  }) as typeof api)

  const wrapper = mount(AdminAccessModal, { props: { isAdmin: true, projectId: 1, projects: [project, { ...project, id: 2, name: '内部工具' }] } })
  await flushPromises()
  expect(wrapper.text()).toContain('所有者 · 可维护')
  expect(wrapper.find('[aria-label="移除 owner"]').exists()).toBe(false)
  expect(mockApi).toHaveBeenCalledWith('/users/assignable?project_id=1')
  await wrapper.get('[name=accessProject]').setValue(2)
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/2/members')
  await wrapper.get('[name=accessProject]').setValue(1)
  await flushPromises()
  await wrapper.get('[aria-label="dev 的仓库权限"]').setValue('maintainer')
  await flushPromises()
  expect(wrapper.get<HTMLSelectElement>('[aria-label="dev 的仓库权限"]').element.value).toBe('maintainer')
  await wrapper.get('[name=memberUser]').setValue(3)
  await wrapper.get('[name=memberAccess]').setValue('viewer')
  await wrapper.get('form[aria-label=添加仓库成员]').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/members', 'PUT', { user_id: 3, access_level: 'viewer' })
  await wrapper.get('[aria-label="移除 reader"]').trigger('click')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/projects/1/members/3', 'DELETE')
  expect(wrapper.find('[aria-label="移除 reader"]').exists()).toBe(false)
  await wrapper.findAll('button').find(button => button.text() === '全局用户管理')!.trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('公共接口 · 可维护')
  await wrapper.get('[name=newUsername]').setValue('fresh')
  await wrapper.get('[name=newPassword]').setValue('example-password')
  await wrapper.get('form[aria-label=新建用户]').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/admin/users', 'POST', { username: 'fresh', password: 'example-password', role: 'user' })
  await wrapper.get('[aria-label="编辑 fresh"]').trigger('click')
  expect(wrapper.findAll('[name=editUserRole] option').map(option => option.attributes('value')).sort())
    .toEqual(['', 'admin', 'developer', 'reviewer', 'user'])
  await wrapper.get('[name=editUserRole]').setValue('reviewer')
  await wrapper.get('[name=resetPassword]').setValue('reset-password')
  await wrapper.get('form[aria-label=编辑用户]').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/admin/users/4', 'PATCH', { role: 'reviewer', password: 'reset-password' })
  expect(wrapper.emitted('updated')).toHaveLength(5)
  expect(wrapper.get<HTMLInputElement>('[name=newPassword]').element.value).toBe('')
  wrapper.unmount()
})

it('新增用户和重置密码均拒绝 5 位密码，允许提交 6 位密码', async () => {
  mockApi.mockImplementation((async (_path, method = 'GET') =>
    method === 'GET' ? { users: [{ ...reader, memberships: [] }] } : reader) as typeof api)
  const wrapper = mount(AdminAccessModal, { props: { isAdmin: true, projects: [] } })
  await flushPromises()
  await wrapper.get('[name=newUsername]').setValue('fresh')
  const password = wrapper.get<HTMLInputElement>('[name=newPassword]')
  expect(password.element.minLength).toBe(6)
  await password.setValue('12345')
  await wrapper.get('form[aria-label=新建用户]').trigger('submit')
  expect(mockApi).not.toHaveBeenCalledWith('/admin/users', 'POST', expect.anything())
  await password.setValue('123456')
  await wrapper.get('form[aria-label=新建用户]').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith('/admin/users', 'POST', { username: 'fresh', role: 'user', password: '123456' })

  await wrapper.get(`[aria-label="编辑 ${reader.username}"]`).trigger('click')
  const reset = wrapper.get<HTMLInputElement>('[name=resetPassword]')
  expect(reset.element.minLength).toBe(6)
  await reset.setValue('12345')
  await wrapper.get('form[aria-label=编辑用户]').trigger('submit')
  expect(mockApi).not.toHaveBeenCalledWith(`/admin/users/${reader.id}`, 'PATCH', expect.anything())
  await reset.setValue('123456')
  await wrapper.get('form[aria-label=编辑用户]').trigger('submit')
  await flushPromises()
  expect(mockApi).toHaveBeenCalledWith(`/admin/users/${reader.id}`, 'PATCH', { password: '123456' })
  wrapper.unmount()
})

it('restricts maintainers to managed projects and reports a failed member lookup', async () => {
  mockApi.mockRejectedValue(new ApiError(403, '无法读取成员'))
  const wrapper = mount(AdminAccessModal, {
    props: { isAdmin: false, projectId: 1, projects: [project, { ...project, id: 2, name: '其他仓库', my_access: 'viewer' }] },
  })
  await flushPromises()
  expect(wrapper.text()).not.toMatch(/全局用户管理|其他仓库/)
  expect(wrapper.get('[role=alert]').text()).toBe('无法读取成员')
  await wrapper.get('[aria-label=关闭成员与权限]').trigger('click')
  expect(wrapper.emitted('close')).toHaveLength(1)
  wrapper.unmount()
})


it('keeps parallel edge kinds distinct and opens only the first source anchor by mouse or keyboard', async () => {
  const anchor = { path: 'src/example.py', line: 18, label: 'build' }
  const wrapper = mount(TopologyCanvas, {
    props: {
      nodes: ['a', 'b'].map(id => ({ id, title: id, subtitle: '' })),
      edges: [
        { from: 'a', to: 'b', kind: 'import', weight: 1, anchors: [] },
        { from: 'a', to: 'b', kind: 'call', weight: 2 },
        { from: 'a', to: 'b', kind: 'build', weight: 3, anchors: [anchor, { ...anchor, line: 40 }] },
        { from: 'a', to: 'b', kind: 'foreignKey' },
        { from: 'a', to: 'b', weight: 5 },
      ],
    },
  })
  expect(wrapper.findAll('.topology-edge text').map(edge => edge.text())).toEqual(['导入 1 次', '调用 2 次', '构建 3 次', '外键', '依赖 5 次'])
  expect(wrapper.findAll('.topology-edge[role=button]')).toHaveLength(1)
  await wrapper.get('.topology-edge').trigger('click')
  const edge = wrapper.get('.topology-edge[role=button]')
  expect(edge.attributes('tabindex')).toBe('0')
  await edge.get('.edge-hit').trigger('click')
  await edge.trigger('keydown', { key: 'Enter' })
  expect(wrapper.emitted('openSource')).toEqual([[anchor], [anchor]])
  wrapper.unmount()
})
