import { enableAutoUnmount, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ChecksView, {
  type ChecksPayload, type CoverageEvaluation, type CoverageReportItem, type ExistingTestItem, type UncoveredChangedFile,
} from '../src/components/ChecksView.vue'

enableAutoUnmount(afterEach)
afterEach(() => { vi.restoreAllMocks() })

const base = 'a'.repeat(40)
const head = 'b'.repeat(40)
const other = 'c'.repeat(40)
const report: CoverageReportItem = {
  id: 7, project_id: 1, revision: head, source_name: 'pytest-cov CI', format: 'coverage_json',
  scope: 'tinydb/', collected_at: '2026-11-06T09:30:00Z', line_rate: 82.5, branch_rate: 62.5,
  lines_covered: 33, lines_valid: 40, branches_covered: 5, branches_valid: 8, file_count: 12, created_at: 1,
}
const file: UncoveredChangedFile = {
  path: 'tinydb/table.py', changedExecutableLines: [40, 41, 42, 56, 58],
  coveredChangedLines: [40, 41, 56], uncoveredChangedLines: [42, 58], changedLineRate: 60,
}
const diagnostics: ChecksPayload['diagnostics'] = {
  changedFileCount: 4, changedFlowCount: 2, impactCount: 9,
  parseErrorFiles: 0, parseErrorFilePaths: [], skippedFiles: [],
  unresolvedCallCount: 0, unresolvedCalls: [], truncated: false,
}
const checks: ChecksPayload = {
  task_id: 17, base_sha: base, head_sha: head, diagnostics, existingTests: [], suggestedTests: [],
  coverage: {
    status: 'matched', statusLabel: '版本与范围已对齐', reason: '已核对目标提交和变更文件。', report,
    overallLineRate: 82.5, overallBranchRate: 62.5, changedLineRate: 60,
    changedExecutableCount: 5, changedCoveredCount: 3, uncoveredFiles: [file], missingFiles: [],
  },
}

function withCoverage(overrides: Partial<CoverageEvaluation>): ChecksPayload {
  return { ...checks, coverage: { ...checks.coverage, statusLabel: '', ...overrides } }
}

const notImported = withCoverage({
  status: 'not_imported', reason: '本仓库没有覆盖率记录。', report: null,
  overallLineRate: null, overallBranchRate: null, changedLineRate: null,
  changedExecutableCount: 0, changedCoveredCount: 0, uncoveredFiles: [],
})
const mismatch = withCoverage({
  status: 'revision_mismatch', reason: '最近报告来自另一提交。', report: { ...report, revision: other },
  changedLineRate: 0, overallBranchRate: 0,
})

function render(overrides: Partial<InstanceType<typeof ChecksView>['$props']> = {}) {
  return mount(ChecksView, { props: { checks, ...overrides } })
}

it('distinguishes loading from an empty selection and keeps the selected task visible during refresh', async () => {
  const wrapper = render({ checks: null, loading: true })
  expect(wrapper.get('[role=status]').text()).toContain('正在加载')
  expect(wrapper.find('[aria-label="覆盖率"]').exists()).toBe(false)
  await wrapper.setProps({ loading: false })
  expect(wrapper.text()).toContain('尚未选择比较任务')
  expect(wrapper.find('[role=status]').exists()).toBe(false)
  await wrapper.setProps({ checks, loading: true })
  const context = wrapper.get('[aria-label="当前比较"]')
  expect(context.text()).toContain('任务 #17')
  expect(context.findAll('.sha-chip').map(chip => [chip.text(), chip.attributes('title')])).toEqual([
    ['aaaaaaa', base], ['bbbbbbb', head],
  ])
  expect(context.findAll('.row-gap.muted span').map(item => item.text())).toEqual(['变更文件 4', '变更流程 2', '影响候选 9'])
})

describe('coverage evidence', () => {
  it('prompts for an import without inferring zero coverage or a test result', () => {
    const wrapper = render({ checks: notImported })
    const card = wrapper.get('[aria-label="覆盖率"]')
    expect(card.get('.badge').text()).toBe('未导入')
    expect(card.text()).toContain(notImported.coverage.reason)
    expect(card.text()).toContain('请导入')
    expect(card.text()).toContain('Cobertura XML')
    expect(card.text()).toContain('Coverage.py / Vitest JSON')
    expect(card.text()).not.toMatch(/%|通过/)
    expect(card.text()).toContain('目标仓库覆盖率报告')
    expect(card.find('.report-meta').exists()).toBe(false)
  })

  it('compares both full revisions and excludes all metrics, counts and source links from a mismatched report', () => {
    const wrapper = render({ checks: mismatch })
    const card = wrapper.get('[aria-label="覆盖率"]')
    expect(card.get('.badge-red').text()).toBe('版本不匹配')
    expect(card.text()).toContain(mismatch.coverage.reason)
    const warning = card.get('[role=alert]')
    expect(warning.text()).toContain('无法用于当前比较')
    expect(warning.findAll('code').map(code => code.text())).toEqual([other, head])
    expect(card.get('.report-meta').text()).toContain(report.source_name)
    expect(card.findAll('.metrics dd').map(item => item.text())).toEqual(['—', '—', '—'])
    expect(card.text()).not.toContain('%')
    expect(card.find('[aria-label="未覆盖的变更行"]').exists()).toBe(false)
  })

  it('retains the overall rates and counts when there are no executable changes', () => {
    const wrapper = render({ checks: withCoverage({
      status: 'not_applicable', reason: '仅修改注释。', changedLineRate: null,
      changedCoveredCount: 0, changedExecutableCount: 0, uncoveredFiles: [],
    }) })
    expect(wrapper.get('.badge-blue').text()).toBe('无可执行变更行')
    expect(wrapper.text()).toContain('仅修改注释。')
    const [changed, lines, branches] = wrapper.findAll('.metrics dd')
    expect(changed.text()).toBe('不适用')
    expect(lines.text()).toContain('82.5%')
    expect(lines.text()).toContain('33 / 40')
    expect(branches.text()).toContain('62.5%')
    expect(branches.text()).toContain('5 / 8')
    expect(wrapper.find('.uncovered').exists()).toBe(false)
  })

  it('identifies every missing file and limits the partial result to reported changes', () => {
    const missingFiles = ['tinydb/queries.py', 'tinydb/storages.py']
    const wrapper = render({ checks: withCoverage({ status: 'partial', reason: '仅有部分文件可计算。', missingFiles }) })
    const card = wrapper.get('[aria-label="覆盖率"]')
    expect(card.get('.badge-amber').text()).toBe('部分范围')
    expect(card.text()).toContain('仅有部分文件可计算。')
    expect(card.findAll('.warning li').map(item => item.text())).toEqual(missingFiles)
    expect(card.findAll('.metrics strong').map(rate => rate.text())).toEqual(['60.0%', '82.5%', '62.5%'])
    expect(card.get('.uncovered').text()).toContain(file.path)
    expect(card.findAll('.uncovered button').map(button => button.text())).toEqual(['L42', 'L58'])
    for (const path of missingFiles) expect(card.get('.uncovered').text()).not.toContain(path)
  })

  it('shows distinct percentage metrics with their own denominators, full report metadata and provenance', () => {
    const wrapper = render()
    const card = wrapper.get('[aria-label="覆盖率"]')
    expect(card.get('.badge-green').text()).toBe('版本与范围已对齐')
    expect(card.text()).toContain(checks.coverage.reason)
    expect(card.findAll('.metrics > div').map(item => [
      item.get('dt').text(), item.get('strong').text(), item.get('.muted').text(),
    ])).toEqual([
      ['变更可执行行覆盖率', '60.0%', '3 / 5 行'],
      ['整体行覆盖率', '82.5%', '33 / 40 行'],
      ['整体分支覆盖率', '62.5%', '5 / 8 个分支'],
    ])
    expect(card.findAll('.report-meta > div').map(item => [item.get('dt').text(), item.get('dd').text()])).toEqual([
      ['报告来源', report.source_name], ['统计范围', report.scope], ['格式', report.format],
      ['采集时间', report.collected_at], ['绑定 SHA', head], ['报告文件数', '12'],
    ])
    expect(card.text()).toContain('来自导入的目标仓库覆盖率报告，与 ImpactTrace 平台自身测试覆盖率区分统计')
  })

  it('uses the supplied label and keeps genuinely uncovered lines distinct from unavailable branch data', () => {
    const wrapper = render({ checks: withCoverage({
      statusLabel: '已对齐目标版本', changedLineRate: 0, changedCoveredCount: 0, overallBranchRate: null,
      report: { ...report, branch_rate: null, branches_covered: 0, branches_valid: 0 },
      uncoveredFiles: [{ ...file, coveredChangedLines: [], uncoveredChangedLines: file.changedExecutableLines, changedLineRate: 0 }],
    }) })
    expect(wrapper.get('.badge-green').text()).toBe('已对齐目标版本')
    const [changed, , branches] = wrapper.findAll('.metrics dd')
    expect(changed.get('strong').text()).toBe('0.0%')
    expect(changed.text()).toContain('0 / 5')
    expect(branches.text()).toContain('无分支数据')
    expect(branches.text()).not.toContain('%')
    expect(wrapper.get('.uncovered').text()).toContain('0.0%')
  })

  it('does not substitute report fields or compute percentages for null evaluation rates', () => {
    const wrapper = render({ checks: withCoverage({
      changedLineRate: null, overallLineRate: null, overallBranchRate: null,
      uncoveredFiles: [{ ...file, changedLineRate: null }],
    }) })
    expect(wrapper.findAll('.metrics strong').map(rate => rate.text())).toEqual(['—', '—', '—'])
    expect(wrapper.get('.uncovered').text()).not.toContain('%')
  })

  it('groups uncovered lines by file and opens each exact location in the target revision', async () => {
    const second = {
      path: 'tinydb/utils.py', changedExecutableLines: [42], coveredChangedLines: [], uncoveredChangedLines: [42], changedLineRate: 0,
    }
    const wrapper = render({ checks: withCoverage({
      uncoveredFiles: [file, second], changedExecutableCount: 6, changedLineRate: 50,
    }) })
    const [table, utils] = wrapper.findAll('.uncovered > .row-between')
    expect(table.text()).toContain(file.path)
    expect(table.text()).toContain('3 / 5 行 · 60.0%')
    expect(utils.text()).toContain('0 / 1 行 · 0.0%')
    for (const button of table.findAll('button')) await button.trigger('click')
    await utils.get('button').trigger('click')
    expect(wrapper.emitted('openSource')).toEqual([
      [{ path: file.path, line: 42, revision: 'head', label: 'tinydb/table.py:L42' }],
      [{ path: file.path, line: 58, revision: 'head', label: 'tinydb/table.py:L58' }],
      [{ path: second.path, line: 42, revision: 'head', label: 'tinydb/utils.py:L42' }],
    ])
  })

  it('reports no uncovered lines within scope for both empty lists and fully covered files', async () => {
    const covered = { ...file, coveredChangedLines: file.changedExecutableLines, uncoveredChangedLines: [], changedLineRate: 100 }
    const complete = { changedCoveredCount: 5, changedLineRate: 100 }
    const wrapper = render({ checks: withCoverage({ ...complete, uncoveredFiles: [] }) })
    expect(wrapper.get('.uncovered').text()).toContain('报告范围内未发现未覆盖的变更行')
    await wrapper.setProps({ checks: withCoverage({
      ...complete, status: 'partial', missingFiles: ['other.py'], uncoveredFiles: [covered],
    }) })
    expect(wrapper.get('.uncovered').text()).toContain('报告范围内未发现未覆盖的变更行')
    expect(wrapper.get('.warning').text()).toContain('other.py')
    expect(wrapper.find('.uncovered button').exists()).toBe(false)
  })
})

describe('coverage import', () => {
  it('hides the controls without permission and allows toggling from each default state', async () => {
    const wrapper = render({ checks: notImported, canImportCoverage: false })
    const card = wrapper.get('[aria-label="覆盖率"]')
    expect(card.find('button[aria-expanded]').exists()).toBe(false)
    expect(card.find('form').exists()).toBe(false)
    await wrapper.setProps({ canImportCoverage: true })
    const toggle = card.get('button[aria-expanded]')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(card.find('form').exists()).toBe(false)
    await wrapper.setProps({ checks: mismatch })
    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(card.get<HTMLInputElement>('[name=revision]').element.value).toBe(head)
    await wrapper.setProps({ checks })
    expect(toggle.attributes('aria-expanded')).toBe('false')
    await toggle.trigger('click')
    expect(card.find('form').exists()).toBe(true)
    await wrapper.setProps({ canImportCoverage: false })
    expect(card.find('form').exists()).toBe(false)
  })

  it('tracks the default revision and target SHA until the reviewer enters a custom revision', async () => {
    const wrapper = render({ checks: notImported, canImportCoverage: true, defaultRevision: other })
    const field = wrapper.get<HTMLInputElement>('[name=revision]')
    expect(field.element.value).toBe(other)
    await wrapper.setProps({ defaultRevision: '' })
    expect(field.element.value).toBe(head)
    await wrapper.setProps({ checks: { ...notImported, head_sha: other } })
    expect(field.element.value).toBe(other)
    await field.setValue(base)
    await wrapper.setProps({ checks: notImported, defaultRevision: head })
    expect(field.element.value).toBe(base)
  })

  it('trims pasted content and all text fields and emits the selected format', async () => {
    const wrapper = render({ checks: notImported, canImportCoverage: true })
    await wrapper.get('[name=revision]').setValue(` ${other}  `)
    await wrapper.get('[name=source_name]').setValue('  pytest-cov XML ')
    await wrapper.get('[name=scope]').setValue('  tinydb/ ')
    await wrapper.get('[name=format]').setValue('cobertura_xml')
    await wrapper.get('textarea').setValue('  <coverage/>  \n')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.emitted('importCoverage')).toEqual([[{
      revision: other, source_name: 'pytest-cov XML', scope: 'tinydb/', content: '<coverage/>', format: 'cobertura_xml',
    }]])
  })

  it('rejects blank fields and uses the default source, scope and format when optional values are empty', async () => {
    const wrapper = render({ checks: notImported, canImportCoverage: true })
    const form = wrapper.get('form')
    await form.get('[name=revision]').setValue('  ')
    await form.trigger('submit')
    expect(form.get('[role=alert]').text()).toContain('绑定提交 SHA')
    await form.get('[name=revision]').setValue(head)
    await form.get('textarea').setValue(' \n ')
    await form.trigger('submit')
    expect(form.get('[role=alert]').text()).toContain('报告内容')
    expect(wrapper.emitted('importCoverage')).toBeUndefined()
    await form.get('[name=source_name]').setValue(' ')
    await form.get('[name=scope]').setValue('  ')
    await form.get('textarea').setValue(' {"files": {}} ')
    await form.trigger('submit')
    expect(form.find('[role=alert]').exists()).toBe(false)
    expect(wrapper.emitted('importCoverage')).toEqual([[{
      revision: head, source_name: '覆盖率报告', scope: 'repository', content: '{"files": {}}', format: 'auto',
    }]])
  })

  it.each([
    { name: 'coverage.xml', text: '<coverage/>', source: '' },
    { name: 'coverage.json', text: '{"files":{}}', source: '本地测试' },
  ])('reads $name before submitting and respects a manually supplied source', async ({ name, text, source }) => {
    const read = vi.spyOn(FileReader.prototype, 'readAsText')
    const wrapper = render({ checks: notImported, canImportCoverage: true })
    const input = wrapper.get<HTMLInputElement>('input[type=file]')
    expect(input.attributes('accept')).toBe('.xml,.json')
    const upload = new File([text], name)
    Object.defineProperty(input.element, 'files', { value: [upload] })
    await wrapper.get('[name=source_name]').setValue(source)
    await input.trigger('change')
    expect(read).toHaveBeenCalledWith(upload)
    await vi.waitFor(() => expect(wrapper.get<HTMLTextAreaElement>('textarea').element.value).toBe(text))
    expect(wrapper.get('[role=status]').text()).toContain(name)
    expect(wrapper.get<HTMLInputElement>('[name=source_name]').element.value).toBe(source || name)
    await wrapper.get('form').trigger('submit')
    expect(wrapper.emitted('importCoverage')).toEqual([[{
      revision: head, source_name: source || name, scope: 'repository', content: text, format: 'auto',
    }]])
  })

  it('surfaces import errors and blocks duplicate submission while importing', async () => {
    const importError = '覆盖率报告格式错误。'
    const wrapper = render({ checks: notImported, canImportCoverage: true, importing: true, importError })
    expect(wrapper.get('[role=alert]').text()).toBe(importError)
    const submit = wrapper.get<HTMLButtonElement>('button[type=submit]')
    expect(submit.element.disabled).toBe(true)
    await wrapper.get('textarea').setValue('{}')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.emitted('importCoverage')).toBeUndefined()
    await wrapper.setProps({ importing: false, importError: '' })
    expect(submit.element.disabled).toBe(false)
    expect(wrapper.find('[role=alert]').exists()).toBe(false)
  })
})

describe('test checklist', () => {
  it('separates static repository clues from model suggestions and preserves the source revision of every clue', async () => {
    const existingTests: ExistingTestItem[] = [
      { symbolName: 'test_old', path: 'tests/old.py', line: 10, revision: 'base', source: 'changed_test', status: 'not_run' },
      { symbolName: 'test_update', path: 'tests/table.py', line: 35, revision: 'head', source: 'static_call', status: 'not_run' },
      { symbolName: 'test_ids', path: 'tests/table.py', line: 70, revision: 'head', source: 'manual', status: 'not_run' },
    ]
    const suggestedTests = ['补充空 ID 列表的测试', '检查不存在的文档 ID']
    const wrapper = render({ checks: { ...checks, existingTests, suggestedTests } })
    const existing = wrapper.get('[aria-label="仓库已有测试线索"]')
    const suggested = wrapper.get('[aria-label="模型建议新增/补充测试"]')
    expect(existing.get('header .badge').text()).toBe('未执行 · 静态关联')
    expect(existing.text()).not.toMatch(/通过|passed/i)
    expect(suggested.get('header .badge').text()).toBe('建议项 · 非仓库已有测试')
    expect(suggested.findAll('li').map(row => row.text())).toEqual(suggestedTests)
    expect(suggested.find('button').exists()).toBe(false)
    for (const suggestion of suggestedTests) expect(existing.text()).not.toContain(suggestion)

    const buttons = existing.findAll('button')
    expect(buttons).toHaveLength(3)
    for (const [index, item] of existingTests.entries()) {
      const button = buttons[index]
      expect(button.text()).toContain(item.symbolName)
      expect(button.text()).toContain(`${item.path}:${item.line}`)
      expect(button.get('.sha-chip').text()).toBe(item.revision)
      expect(button.findAll('.badge').map(tag => tag.text())).toEqual([['变更测试', '静态调用', '人工关联'][index], '未执行'])
      expect(suggested.text()).not.toContain(item.symbolName)
      await button.trigger('click')
    }
    expect(wrapper.emitted('openSource')).toEqual(existingTests.map(({ path, line, revision, symbolName }) => [
      { path, line, revision, label: symbolName },
    ]))
  })

  it('shows an independent empty state for each checklist', () => {
    const wrapper = render()
    expect(wrapper.get('[aria-label="仓库已有测试线索"] .empty-box').text()).toContain('未找到')
    expect(wrapper.get('[aria-label="模型建议新增/补充测试"] .empty-box').text()).toContain('暂无')
  })
})

describe('static diagnostics', () => {
  const panel = '[aria-label="静态解析与传播诊断"]'

  it('lists each parse failure, skipped path and reason and the traversal limit', () => {
    const issues = {
      ...diagnostics, parseErrorFiles: 2, parseErrorFilePaths: ['bad.py', 'broken.py'],
      skippedFiles: [{ path: 'large.py', reason: '超过大小上限' }, { path: 'vendor.py', reason: '排除目录' }],
      truncated: true, truncationReason: '已达到最大深度 5。',
    }
    const wrapper = render({ checks: { ...checks, diagnostics: issues } })
    const card = wrapper.get(panel)
    expect(card.findAll('dl > div').map(item => [item.get('dt').text(), item.get('dd').text()])).toEqual([
      ['变更文件', '4'], ['变更流程', '2'], ['影响候选', '9'], ['解析失败文件', '2'], ['跳过文件', '2'], ['未解析动态调用', '0'],
    ])
    expect(card.get('.warning').text()).toContain('已截断')
    expect(card.get('.warning').text()).toContain(issues.truncationReason)
    expect(card.findAll('.danger li').map(row => row.text())).toEqual(issues.parseErrorFilePaths)
    for (const { path, reason } of issues.skippedFiles) {
      const row = card.findAll('li').find(item => item.text().includes(path))
      expect(row?.text()).toContain(reason)
    }
    expect(card.text()).not.toContain('静态分析已完成')
  })

  it('distinguishes a clean analysis from a truncated analysis without detailed paths or reason', async () => {
    const wrapper = render()
    const card = wrapper.get(panel)
    expect(card.text()).toContain('静态分析已完成，无解析失败、跳过文件、未解析动态调用或传播截断')
    expect(card.find('[role=alert]').exists()).toBe(false)
    await wrapper.setProps({ checks: { ...checks, diagnostics: { ...diagnostics, truncated: true, parseErrorFiles: 1 } } })
    expect(card.get('.warning').text()).toContain('传播深度或条目数量上限')
    expect(card.get('.danger').text()).toContain('1 个文件解析失败')
    expect(card.text()).not.toContain('静态分析已完成')
  })

  it('toggles dynamic call details, shows the total count and opens the caller in head', async () => {
    const unresolvedCalls = [
      { caller: 'Table.update', target: 'callback', path: file.path, line: 27 },
      { caller: 'Query.run', target: 'predicate', path: 'tinydb/queries.py', line: 6 },
    ]
    const wrapper = render({ checks: { ...checks, diagnostics: { ...diagnostics, unresolvedCallCount: 7, unresolvedCalls } } })
    const card = wrapper.get(panel)
    const toggle = card.get('button[aria-expanded]')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(toggle.get('.badge').text()).toBe('7')
    expect(card.text()).not.toContain('静态分析已完成')
    expect(card.find('.code-chip').exists()).toBe(false)
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    const calls = card.findAll('.calls code.icon-label')
    expect(calls.map(call => call.get('svg').attributes('data-icon'))).toEqual(['arrow-right', 'arrow-right'])
    expect(calls.map(call => call.findAll('span').map(part => part.text()))).toEqual([['Table.update', 'callback'], ['Query.run', 'predicate']])
    const links = card.findAll('button.code-chip')
    expect(links.map(button => button.text())).toEqual(['tinydb/table.py:L27', 'tinydb/queries.py:L6'])
    await links[0].trigger('click')
    expect(wrapper.emitted('openSource')).toEqual([[
      { path: file.path, line: 27, revision: 'head', label: 'Table.update -> callback' },
    ]])
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(card.text()).not.toContain('callback')
  })
})
