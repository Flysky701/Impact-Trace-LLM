import { enableAutoUnmount, mount } from '@vue/test-utils'
import { afterEach, expect, it } from 'vitest'
import FlowDiffCanvas, {
  type FlowGraphDiff, type FlowGraphEdge, type FlowGraphNode, type FlowGraphSide,
} from '../src/components/FlowDiffCanvas.vue'

enableAutoUnmount(afterEach)

const props = {
  title: '更新指定记录', symbolName: 'Table.update', path: 'tinydb/table.py',
  baseSha: 'a72cfd1234567890', headSha: 'fea321b456789abc',
}
const notes = ['先过滤不存在的记录', '将此次更新成功的所有记录编号收集到新的列表中，供调用方核对']

function step(id: string, label: string, kind: FlowGraphNode['kind'], line: number, extra: Partial<FlowGraphNode> = {}): FlowGraphNode {
  return { id, label, kind, line, endLine: line, status: 'unchanged', matchStatus: 'exact', ...extra }
}

function fixture(): FlowGraphDiff {
  const base: FlowGraphSide = {
    revision: 'base', sha: props.baseSha, collapsedComplexSyntax: ['try/except', 'yield'],
    nodes: [
      step('start', '读取参数', 'entry', 10),
      step('check', '指定了编号吗？', 'branch', 11, { status: 'modified', endLine: 13, matchedId: 'validate', addedAfterNotes: notes }),
      step('all', '读取全部记录', 'action', 14, { status: 'deleted', matchStatus: 'unmatched' }),
      step('each', '遍历编号', 'loop', 15),
      step('guard', '捕获更新异常', 'try', 16, { matchStatus: 'ambiguous', matchedId: null }),
      step('save', '写入记录', 'call', 17),
      step('done', '返回结果', 'return', 18),
      step('end', '结束处理', 'exit', 19),
    ],
    edges: [
      { id: 'begin', from: 'start', to: 'check', label: '', status: 'unchanged' },
      { id: 'yes', from: 'check', to: 'each', label: '是', condition: 'ids != None', status: 'modified' },
      { id: 'no', from: 'check', to: 'all', label: '否', status: 'deleted' },
      { id: 'read', from: 'all', to: 'each', label: '', status: 'deleted' },
      { id: 'next', from: 'each', to: 'guard', label: '', condition: '有下一项', status: 'unchanged' },
      { id: 'write', from: 'guard', to: 'save', label: '正常', condition: '正常', status: 'unchanged' },
      { id: 'again', from: 'save', to: 'each', label: '继续', status: 'unchanged' },
      { id: 'stop', from: 'each', to: 'done', label: '遍历完成', status: 'unchanged' },
      { id: 'finish', from: 'done', to: 'end', label: '', status: 'unchanged' },
    ],
  }
  const head: FlowGraphSide = {
    revision: 'head', sha: props.headSha, collapsedComplexSyntax: ['async for'],
    nodes: [
      step('input', '读取新参数', 'entry', 20, { matchedId: 'start' }),
      step('validate', '检查编号列表', 'branch', 21, { status: 'modified', endLine: 24 }),
      step('filter', '筛选有效编号', 'action', 25, { status: 'added', matchStatus: 'unmatched' }),
      step('update', '更新记录', 'call', 26, { matchStatus: 'ambiguous' }),
    ],
    edges: [
      { id: 'enter', from: 'input', to: 'validate', label: '', status: 'unchanged' },
      { id: 'valid', from: 'validate', to: 'filter', label: '通过', condition: 'ids', status: 'modified' },
      { id: 'filtered', from: 'filter', to: 'update', label: '已筛选', status: 'added' },
    ],
  }
  return { base, head, ambiguousCount: 2, hasEdgeChanges: true }
}

function render(flowGraph = fixture()) {
  const wrapper = mount(FlowDiffCanvas, { props: { ...props, flowGraph } })
  const button = (text: string) => wrapper.findAll('button').find(button => button.text() === text)!
  const node = (id: string) => wrapper.get(`.flow-node[data-id="${id}"]`)
  const edge = (id: string) => wrapper.get(`.flow-edge[data-edge-id="${id}"]`)
  const camera = () => wrapper.findAll('.flow-content').map(group => group.attributes('transform'))
  return { wrapper, button, node, edge, camera }
}

it('opens in vertical compare mode with both revisions, SHA pills and distinct change badges', () => {
  const { wrapper, button, node } = render()
  const header = wrapper.get('header')
  for (const text of [props.title, props.symbolName, props.path, 'base', 'head', 'a72cfd1', 'fea321b']) {
    expect(header.text()).toContain(text)
  }
  expect(header.get('[title="' + props.headSha + '"]').text()).not.toContain(props.headSha)
  expect(button('前后对照').attributes('aria-pressed')).toBe('true')
  expect(button('纵向 TB').attributes('aria-pressed')).toBe('true')
  expect(button('旧图标红').attributes('aria-pressed')).toBe('false')
  expect(wrapper.findAll('.flow-pane').map(pane => pane.attributes('data-revision'))).toEqual(['base', 'head'])
  expect(wrapper.findAll('.flow-pane h4').map(heading => heading.text())).toEqual(['旧版流程 a72cfd1', '新版流程 fea321b'])
  expect(wrapper.findAll('.flow-svg')).toHaveLength(2)
  for (const [id, status, label] of [
    ['check', 'modified', '修改'], ['all', 'deleted', '删除'], ['validate', 'modified', '修改'], ['filter', 'added', '新增'],
  ]) {
    expect(node(id).classes()).toContain(`status-${status}`)
    expect(node(id).get('.flow-status').text()).toBe(label)
  }
  expect(node('start').find('.flow-status').exists()).toBe(false)
  expect(wrapper.get('.flow-legend').text()).toMatch(/未变.*修改.*删除.*新增.*待确认/)
  expect(wrapper.find('.flow-notes').exists()).toBe(false)
})

it('highlights both peers from either end of a one-way match, retaining the diff and selection on leave', async () => {
  const { wrapper, node, edge, camera } = render()
  const before = camera()
  const highlighted = () => wrapper.findAll('.peer-highlight').map(item => item.attributes('data-id'))
  await node('validate').trigger('pointerenter')
  expect(highlighted()).toEqual(['check', 'validate'])
  expect(node('check').classes()).toContain('status-modified')
  expect(edge('begin').get('path').attributes('marker-end')).toMatch(/-base-active\)$/)
  expect(edge('yes').get('path').attributes('marker-end')).toMatch(/-base-modified\)$/)
  await node('validate').trigger('pointerleave')
  expect(highlighted()).toEqual([])
  await node('start').trigger('pointerenter')
  expect(highlighted()).toEqual(['start', 'input'])
  expect(wrapper.emitted('openSource')).toBeUndefined()
  await node('start').get('button').trigger('click')
  await node('start').trigger('pointerleave')
  expect(highlighted()).toEqual(['start', 'input'])
  await node('check').get('button').trigger('click')
  expect(highlighted()).toEqual(['check', 'validate'])
  await node('filter').get('button').trigger('click')
  expect(highlighted()).toEqual(['filter'])
  await wrapper.get('[data-icon=close]').trigger('click')
  expect(highlighted()).toEqual([])
  expect(camera()).toEqual(before)
})

it('selects nodes with mouse and keyboard and emits the exact source range on the correct side', async () => {
  const { wrapper, button, node } = render()
  await node('check').get('button').trigger('click')
  expect(node('check').get('button').attributes('aria-pressed')).toBe('true')
  await node('validate').get('button').trigger('click')
  expect(node('check').get('button').attributes('aria-pressed')).toBe('false')
  expect(node('validate').get('button').attributes('aria-pressed')).toBe('true')
  await node('check').trigger('pointerenter')
  await node('input').get('button').trigger('keydown', { key: 'Enter' })
  expect(node('start').classes()).toContain('peer-highlight')
  expect(node('check').classes()).not.toContain('peer-highlight')
  await button('原始旧图').trigger('click')
  await node('end').get('button').trigger('keydown', { key: ' ' })
  expect(node('end').get('button').attributes('aria-pressed')).toBe('true')
  expect(wrapper.emitted('openSource')).toEqual([
    [{ path: props.path, line: 11, end: 13, revision: 'base', label: '指定了编号吗？' }],
    [{ path: props.path, line: 21, end: 24, revision: 'head', label: '检查编号列表' }],
    [{ path: props.path, line: 20, end: 20, revision: 'head', label: '读取新参数' }],
    [{ path: props.path, line: 19, end: 19, revision: 'base', label: '结束处理' }],
  ])
})

it('distinguishes all eight node kinds and formats single lines and ranges', () => {
  const { wrapper, node } = render()
  const kinds = { entry: '入口', branch: '分支', action: '步骤', loop: '循环', try: '异常', call: '调用', return: '返回', exit: '出口' }
  const icons = new Set<string>()
  for (const [kind, name] of Object.entries(kinds)) {
    const badge = wrapper.get(`[data-revision="base"] .kind-${kind} .flow-kind`)
    expect(badge.text()).toContain(name)
    icons.add(badge.get('svg[aria-hidden=true][data-icon]').attributes()['data-icon'])
  }
  expect(icons.size).toBe(8)
  expect(node('check').get('.flow-kind svg').attributes('data-icon')).toBe('git-branch')
  expect(node('check').get('code').text()).toBe('L11-L13')
  expect(node('start').get('code').text()).toBe('L10')
})

it('keeps conditions and parallel paths distinct, skips dangling edges and scopes arrows per revision', () => {
  const graph = fixture()
  const parallel: FlowGraphEdge = { id: 'retry', from: 'check', to: 'each', label: '重试', status: 'unchanged' }
  graph.base.edges.push(parallel, { ...parallel, id: 'orphan', to: 'missing' })
  const { wrapper, edge } = render(graph)
  expect(wrapper.find('[data-edge-id="orphan"]').exists()).toBe(false)
  expect(edge('yes').get('path').attributes('d')).toContain(' C ')
  expect(edge('retry').get('path').attributes('d')).not.toBe(edge('yes').get('path').attributes('d'))
  expect(edge('yes').get('.flow-edge-label').text()).toBe('是 · ids != None')
  expect(edge('no').get('.flow-edge-label').text()).toBe('否')
  expect(edge('next').get('.flow-edge-label').text()).toBe('有下一项')
  expect(edge('write').get('.flow-edge-label').text()).toBe('正常')
  expect(edge('begin').find('text').exists()).toBe(false)
  expect(edge('read').find('.flow-edge-label').exists()).toBe(false)
  expect(wrapper.get('.flow-edge-notice').text()).toBe('连线有变更')
  for (const [id, revision, status] of [
    ['yes', 'base', 'modified'], ['no', 'base', 'deleted'], ['valid', 'head', 'modified'], ['filtered', 'head', 'added'],
  ]) {
    expect(edge(id).classes()).toContain(`status-${status}`)
    const marker = wrapper.get(`[data-revision="${revision}"] marker.status-${status}`).attributes('id')
    expect(edge(id).get('path').attributes('marker-end')).toBe(`url(#${marker})`)
  }
})

it('marks only the old graph and reserves vertical layout space for insertion notes without creating steps', async () => {
  const { wrapper, button, node, edge } = render()
  const originalHeight = Number(node('check').attributes('height'))
  await button('旧图标红').trigger('click')
  expect(button('旧图标红').attributes('aria-pressed')).toBe('true')
  expect(wrapper.findAll('.flow-svg')).toHaveLength(1)
  expect(wrapper.find('[data-revision="head"]').exists()).toBe(false)
  expect(wrapper.findAll('.flow-node')).toHaveLength(8)
  expect(node('check').classes()).toContain('status-modified')
  expect(node('all').classes()).toContain('status-deleted')
  expect(edge('yes').classes()).toContain('status-modified')
  expect(edge('yes').get('.flow-edge-status').text()).toBe('修改')
  expect(edge('no').classes()).toContain('status-deleted')
  expect(edge('no').get('.flow-edge-status').text()).toBe('删除')
  expect(wrapper.get('.flow-legend').text()).toContain('后续新增旁注')
  expect(node('check').get('.flow-notes').text()).toContain('此处后续新增：')
  expect(node('check').findAll('li').map(item => item.text())).toEqual(notes)
  const height = Number(node('check').attributes('height'))
  expect(height).toBeGreaterThan(originalHeight + 2 * 18)
  expect(Number(node('check').attributes('y')) + height).toBeLessThan(Number(node('all').attributes('y')))
})

it('strips changes and warnings in raw mode while preserving the original paths, labels and syntax diagnostics', async () => {
  const { wrapper, button, node, edge } = render()
  await button('旧图标红').trigger('click')
  await button('原始旧图').trigger('click')
  expect(button('原始旧图').attributes('aria-pressed')).toBe('true')
  expect(wrapper.findAll('.flow-svg')).toHaveLength(1)
  expect(wrapper.find('[data-revision="head"]').exists()).toBe(false)
  expect(wrapper.find('.status-deleted, .status-modified, .status-added, .edge-active').exists()).toBe(false)
  expect(wrapper.find('.badge, .flow-edge-status, .flow-legend, .flow-warning, .flow-notes').exists()).toBe(false)
  expect(wrapper.text()).not.toMatch(/待确认|后续新增|连线有变更|async for/)
  expect(wrapper.get('.flow-info').text()).toContain('try/except')
  expect(node('all').text()).toContain('读取全部记录')
  await node('check').trigger('pointerenter')
  expect(edge('yes').get('.flow-edge-label').text()).toContain('ids != None')
  expect(wrapper.findAll('.flow-edge path')).toHaveLength(9)
  for (const path of wrapper.findAll('.flow-edge path')) expect(path.attributes('marker-end')).toMatch(/-base-unchanged\)$/)
  await button('前后对照').trigger('click')
  expect(wrapper.findAll('.flow-svg')).toHaveLength(2)
  expect(node('filter').classes()).toContain('status-added')
})

it('uses the reported ambiguity count or counts visible badges, and scopes collapsed syntax to the visible sides', async () => {
  const graph = fixture()
  const { wrapper, button, node } = render({ ...graph, ambiguousCount: 5 })
  expect(wrapper.get('.flow-warning').text()).toContain('5 处待确认对应')
  expect(node('guard').get('.badge-amber').text()).toBe('待确认对应')
  expect(node('update').get('.badge-amber').text()).toBe('待确认对应')
  expect(wrapper.get('.flow-info').text()).toMatch(/已折叠复杂语法.*try\/except、yield.*async for/)
  await wrapper.setProps({ flowGraph: { ...graph, ambiguousCount: 0, hasEdgeChanges: false } })
  expect(wrapper.get('.flow-warning').text()).toContain('2 处待确认对应')
  expect(wrapper.find('.flow-edge-notice').exists()).toBe(false)
  await button('旧图标红').trigger('click')
  expect(wrapper.get('.flow-warning').text()).toContain('1 处待确认对应')
  expect(wrapper.get('.flow-info').text()).not.toContain('async for')
})

it('shares zoom, wheel, reset, fit and layout direction across the panes', async () => {
  const { wrapper, button, camera, edge } = render()
  const paths = () => ['yes', 'valid'].map(id => edge(id).get('path').attributes('d'))
  const vertical = paths()
  await button('横向 LR').trigger('click')
  expect(button('横向 LR').attributes('aria-pressed')).toBe('true')
  paths().forEach((path, i) => expect(path).not.toBe(vertical[i]))
  await button('纵向 TB').trigger('click')
  expect(paths()).toEqual(vertical)
  await button('适应画布').trigger('click')
  const fit = camera()
  await wrapper.get('.flow-scale').trigger('click')
  expect(wrapper.get('.flow-scale').text()).toBe('100%')
  await button('放大').trigger('click')
  expect(camera().every(transform => transform?.endsWith('scale(1.2)'))).toBe(true)
  await button('缩小').trigger('click')
  expect(wrapper.get('.flow-scale').text()).toBe('100%')
  const svg = wrapper.get('[data-revision="head"] .flow-svg')
  svg.element.dispatchEvent(new WheelEvent('wheel', { deltaY: -100, clientX: 80, clientY: 60 }))
  await wrapper.vm.$nextTick()
  expect(camera().every(transform => transform?.endsWith('scale(1.12)'))).toBe(true)
  await button('适应画布').trigger('click')
  expect(camera()).toEqual(fit)
})

it('pans past five pixels and suppresses the drag click without blocking the next source click', async () => {
  const { wrapper, node, camera } = render()
  const card = node('start').get('button')
  async function pointer(event: string, x: number, y: number) {
    const input = new MouseEvent(event, { clientX: x, clientY: y, bubbles: true })
    Object.defineProperty(input, 'pointerId', { value: 1 })
    card.element.dispatchEvent(input)
    await wrapper.vm.$nextTick()
  }
  const before = camera()
  await pointer('pointerdown', 10, 10)
  await pointer('pointermove', 13, 14)
  expect(camera()).toEqual(before)
  await pointer('pointermove', 40, 14)
  expect(camera()).not.toEqual(before)
  await pointer('pointerup', 40, 14)
  await card.trigger('click')
  expect(wrapper.emitted('openSource')).toBeUndefined()
  expect(wrapper.find('.dragging').exists()).toBe(false)
  await pointer('pointerdown', 40, 14)
  await pointer('pointerup', 40, 14)
  await card.trigger('click')
  expect(wrapper.emitted('openSource')).toHaveLength(1)
})

it('disables zoom only when no visible side has nodes and recovers when data arrives', async () => {
  const graph = fixture()
  const base = { ...graph.base, nodes: [], edges: [], collapsedComplexSyntax: [] }
  const head = { ...graph.head, nodes: [], edges: [], collapsedComplexSyntax: [] }
  const { wrapper, button } = render({ base, head, ambiguousCount: 0, hasEdgeChanges: false })
  expect(wrapper.get('.empty-box').text()).toContain('没有可展示的流程节点')
  expect(wrapper.find('.flow-svg, .flow-warning, .flow-info').exists()).toBe(false)
  const zoom = wrapper.get('[aria-label="画布缩放"]').findAll('button')
  expect(zoom).toHaveLength(4)
  expect(zoom.every(item => item.attributes('disabled') !== undefined)).toBe(true)
  await wrapper.setProps({ flowGraph: { ...graph, base } })
  expect(wrapper.findAll('.flow-svg')).toHaveLength(1)
  expect(wrapper.get('[data-revision="base"] .empty-box').text()).toContain('此版本')
  expect(button('放大').attributes('disabled')).toBeUndefined()
  await button('旧图标红').trigger('click')
  expect(button('放大').attributes('disabled')).toBeDefined()
  await wrapper.setProps({ flowGraph: graph })
  expect(wrapper.find('.empty-box').exists()).toBe(false)
  expect(button('适应画布').attributes('disabled')).toBeUndefined()
})
