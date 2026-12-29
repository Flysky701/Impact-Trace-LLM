import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { api, readPdf } from '../src/api'
import CodeExplorerView from '../src/components/CodeExplorerView.vue'
import GitWorkspaceView from '../src/components/GitWorkspaceView.vue'
import type { GitStatus } from '../src/api'

vi.mock('../src/api', () => ({ api: vi.fn(), readPdf: vi.fn() }))

const revision = '9'.repeat(40)
const tree = { revision, files: [{ path: 'sample.htm', oid: 'a' }, { path: '文档.pdf', oid: 'b' }], truncated: false }

afterEach(() => {
  vi.resetAllMocks()
  vi.unstubAllGlobals()
})

it('previews HTML as isolated static content and preserves the source viewer', async () => {
  const content = [
    '<style>@import "https://invalid.example/style.css"; h1 { color: blue }</style>',
    '<h1 style="color: blue" onclick="return false">Preview heading</h1>',
    '<meta http-equiv="refresh" content="0;url=https://invalid.example">',
    '<a target="_top" href="https://invalid.example">link</a>',
    '<iframe src="https://invalid.example/frame"></iframe>',
    '<img src="local.png"><script>/* inert fixture */</script>',
    '<form action="https://invalid.example"><input name="value"></form>',
  ].join('')
  vi.mocked(api).mockResolvedValueOnce(tree).mockResolvedValueOnce({ revision, path: 'sample.htm', content })
  const explorer = mount(CodeExplorerView, {
    props: { projectId: 1, repoName: 'Example', refs: null, latestCommit: null, totalCommits: 1 },
  })
  await flushPromises()
  await explorer.findAll('.tree-row').find(row => row.text() === 'sample.htm')!.trigger('click')
  await flushPromises()

  const frame = explorer.get('iframe[title="HTML 静态预览"]')
  expect(frame.attributes('sandbox')).toBe('')
  const markup = frame.attributes('srcdoc')
  expect(markup).toContain("default-src 'none'")
  expect(markup).toContain('<h1 style="color: blue">Preview heading</h1>')
  expect(markup).toContain('<a>link</a>')
  expect(markup).not.toMatch(/<script|<form|<iframe|http-equiv="refresh"|src="local\.png"/)
  expect(api).toHaveBeenLastCalledWith(`/projects/1/source?revision=${revision}&file=sample.htm`)

  await explorer.findAll('button').find(button => button.text() === '查看源码')!.trigger('click')
  expect(explorer.find('iframe').exists()).toBe(false)
  expect(explorer.get('.code-cell').text()).toContain('<h1 style="color: blue" onclick=')
  explorer.unmount()
})

it('reads the selected PDF revision and shows a download fallback without an inline viewer', async () => {
  const createObjectURL = vi.fn(() => 'blob:pdf-fixture')
  const revokeObjectURL = vi.fn()
  // Keep URL parsing and add only the object-URL methods jsdom lacks.
  class TestUrl extends URL {
    static createObjectURL = createObjectURL
    static revokeObjectURL = revokeObjectURL
  }
  vi.stubGlobal('URL', TestUrl)
  vi.stubGlobal('navigator', { pdfViewerEnabled: false })
  vi.mocked(api).mockResolvedValueOnce(tree)
  vi.mocked(readPdf).mockResolvedValueOnce(new Blob(['%PDF-1.7'], { type: 'application/pdf' }))
  const explorer = mount(CodeExplorerView, {
    props: { projectId: 2, repoName: 'Example', refs: null, latestCommit: null, totalCommits: 2 },
  })
  await flushPromises()
  await explorer.findAll('.tree-row').find(row => row.text() === '文档.pdf')!.trigger('click')
  await flushPromises()

  expect(readPdf).toHaveBeenCalledWith(`/projects/2/source/pdf?revision=${revision}&file=${encodeURIComponent('文档.pdf')}`)
  expect(explorer.find('iframe').exists()).toBe(false)
  expect(explorer.text()).toContain('此浏览器无法内嵌显示 PDF')
  expect(explorer.get('a[download]').attributes()).toMatchObject({ href: 'blob:pdf-fixture', download: '文档.pdf' })
  explorer.unmount()
  expect(revokeObjectURL).toHaveBeenCalledWith('blob:pdf-fixture')
})

function deferred() {
  let resolve!: (value: unknown) => void
  const promise = new Promise<unknown>(done => { resolve = done })
  return { promise, resolve }
}

it('通过分支、目录和文件图标浏览折叠路径，搜索后仍可定位源码行', async () => {
  const files = ['src/lib/a.ts', 'src/lib/b.ts', 'docs/help.md'].map(path => ({ path, oid: path }))
  const path = files[0].path
  const request = vi.mocked(api)
  request.mockResolvedValueOnce({ revision, files })
    .mockResolvedValueOnce({ revision, path, content: 'one\ntwo' })
    .mockResolvedValueOnce({ revision, files })
  const explorer = mount(CodeExplorerView, {
    props: {
      projectId: 2, repoName: 'Demo', latestCommit: null, totalCommits: 1, canManageNotes: true,
      refs: { current_branch: 'main', head_sha: revision, branches: [], tags: [{ name: 'v1', short_sha: '9999999', date: '' }] },
    },
  })
  await flushPromises()
  expect(explorer.get('.ref-select-wrap svg').attributes('data-icon')).toBe('git-branch')
  const row = explorer.findAll('.tree-row').find(item => item.text() === 'src/lib')!
  await row.get('[data-icon=folder]').trigger('click')
  expect(explorer.findAll('.repo-crumbs .crumb-btn').map(item => item.text())).toEqual(['src', 'lib'])
  await explorer.get('[data-icon=arrow-up-left]').trigger('click')
  expect(explorer.get('.crumb-btn').text()).toBe('src')
  await explorer.get('.crumb-root').trigger('click')
  await explorer.get('[name=fileSearch]').setValue('A.TS')
  expect(explorer.get('.tree-row').text()).toBe(path)
  await explorer.get('.tree-row [data-icon=file-code]').trigger('click')
  await flushPromises()
  await explorer.get('[aria-label="标注第 2 行"] [data-icon=plus]').trigger('click')
  expect(explorer.emitted('inspect')?.[0][0]).toMatchObject({ filePath: path, lineNumber: 2, revision })
  await explorer.get('.code-box-head [data-icon=arrow-left]').trigger('click')
  expect(explorer.get<HTMLInputElement>('[name=fileSearch]').element.value).toBe('')
  await explorer.get('[name=codeRefSelect]').setValue('v1')
  await flushPromises()
  expect(request).toHaveBeenLastCalledWith('/projects/2/files?revision=v1&limit=3500')
  await explorer.get('[data-icon=git-commit]').trigger('click')
  expect(explorer.emitted('openCommits')).toEqual([[]])
  explorer.unmount()
})

it('从仓库说明进入子目录及 Markdown 标题，并通过相对路径返回带高亮的源码', async () => {
  const files = ['README.md', 'docs/README.md', 'docs/start.md', 'main.ts'].map(path => ({ path, oid: path }))
  vi.mocked(api).mockResolvedValueOnce({ revision, files })
    .mockResolvedValueOnce({ revision, path: 'README.md', content: '[文档](./docs/)' })
    .mockResolvedValueOnce({ revision, path: 'docs/README.md', content: '[入门](start.md#usage)' })
    .mockResolvedValueOnce({
      revision, path: 'docs/start.md',
      content: '# Usage\n[目录](#usage) [源码](../main.ts#L2-L3) [外部](https://example.test/) ![示意图](diagram.png)',
    })
    .mockResolvedValueOnce({ revision, path: 'main.ts', content: 'first\nsecond\nthird' })
  const explorer = mount(CodeExplorerView, {
    props: { projectId: 2, repoName: 'Demo', refs: null, latestCommit: null, totalCommits: 1 },
  })
  await flushPromises()
  await explorer.get('.readme-box a').trigger('click')
  await flushPromises()
  expect(explorer.get('.crumb-btn').text()).toBe('docs')
  await explorer.get('.readme-box a').trigger('click')
  await flushPromises()
  expect(explorer.get('.crumb-current').text()).toBe('start.md')
  expect(explorer.get('#readme-usage').text()).toBe('Usage')
  expect(explorer.get('.readme-markdown').text()).toContain('示意图')
  expect(explorer.get('a[target=_blank]').attributes('rel')).toBe('noopener noreferrer')
  await explorer.get('a[href="#readme-usage"]').trigger('click')
  await explorer.get('a[data-repo-href="../main.ts#L2-L3"]').trigger('click')
  await flushPromises()
  expect(explorer.get('.crumb-current').text()).toBe('main.ts')
  expect(explorer.findAll('.highlighted .code-cell').map(cell => cell.text())).toEqual(['second', 'third'])
  explorer.unmount()
})

it('keeps the latest tree, directory README and source, even after revisiting the same folder', async () => {
  const oldTree = deferred(), oldReadme = deferred(), oldSource = deferred()
  const files = ['README.md', 'src/a.py', 'b.py'].map(path => ({ path, oid: path }))
  const request = vi.mocked(api)
  request.mockReturnValueOnce(oldTree.promise).mockResolvedValueOnce({ revision, files, truncated: true })
    .mockReturnValueOnce(oldReadme.promise)
    .mockResolvedValueOnce({ path: 'README.md', revision, content: '# 说明已更新' })
    .mockReturnValueOnce(oldSource.promise)
    .mockResolvedValueOnce({ path: 'b.py', revision, content: 'print(42)' })
  const explorer = mount(CodeExplorerView, {
    props: { projectId: 2, repoName: 'Demo', refs: null, latestCommit: null, totalCommits: 2 },
  })
  await explorer.setProps({ initialRef: revision })
  await flushPromises()
  oldTree.resolve(tree)
  await flushPromises()
  expect(explorer.get('[role=status]').text()).toMatch(/文件树已截断.*路径筛选/)
  const row = (name: string) => explorer.findAll('.tree-row').find(item => item.text() === name)!
  await row('src').trigger('click')
  await explorer.get('button.up-row[type=button]').trigger('click')
  await flushPromises()
  oldReadme.resolve({ path: 'README.md', revision, content: '# 过时内容' })
  await flushPromises()
  expect(explorer.get('.readme-box').text()).toContain('说明已更新')
  await row('README.md').trigger('click')
  await row('b.py').trigger('click')
  await flushPromises()
  oldSource.resolve({ path: 'README.md', revision, content: '# 过时源码' })
  await flushPromises()
  expect(explorer.get('.code-cell').text()).toBe('print(42)')
  expect(explorer.emitted('revisionChanged')?.at(-1)).toEqual([revision])
  explorer.unmount()
})

it('refreshes the selected diff on each Git status, follows a staged path and hides deleted worktree files', async () => {
  const first = { path: 'a.py', status: 'modified' as const }
  const removed = { path: 'b.py', status: 'deleted' as const }
  const gitStatus: GitStatus = { branch: 'main', head_sha: revision, clean: false, staged: [first], unstaged: [removed], untracked: [] }
  const updated = { ...gitStatus, staged: [first, removed], unstaged: [] }
  const request = vi.mocked(api)
  request.mockResolvedValueOnce({ diff: 'old' }).mockResolvedValueOnce({ diff: 'refreshed' })
    .mockResolvedValueOnce({ diff: 'deleted' }).mockResolvedValueOnce(updated).mockResolvedValueOnce({ diff: 'staged deletion' })
  const view = mount(GitWorkspaceView, {
    props: { projectId: 2, canWrite: true, gitStatus, commits: [], totalCommits: 0, offset: 0 },
  })
  await flushPromises()
  await view.setProps({ gitStatus: { ...gitStatus } })
  await flushPromises()
  expect(view.get('.git-right').text()).toContain('refreshed')
  expect(view.get('.git-right').text()).toContain('打开工作区文件')
  await view.findAll('.git-file-btn')[1].trigger('click')
  await flushPromises()
  expect(view.get('.git-right').text()).not.toContain('打开工作区文件')
  await view.get('button[title=暂存文件]').trigger('click')
  await flushPromises()
  expect(view.emitted('statusChanged')).toEqual([[updated]])
  await view.setProps({ gitStatus: updated })
  await flushPromises()
  expect(request).toHaveBeenLastCalledWith('/projects/2/git/diff?file=b.py&staged=true')
  expect(view.get('.git-right').text()).toContain('staged deletion')
  expect(view.get('.git-right').text()).not.toContain('打开工作区文件')
  view.unmount()
})

it('keeps the latest selected commit when the first request finishes last', async () => {
  const pending = deferred()
  const commits = ['first', 'second'].map(sha => ({ sha, short_sha: sha, subject: sha, date: '' }))
  const extra = { parents: [], files: [], stats: { files: 0, additions: 0, deletions: 0 } }
  vi.mocked(api).mockReturnValueOnce(pending.promise).mockResolvedValueOnce({ ...commits[1], ...extra })
  const view = mount(GitWorkspaceView, {
    props: { projectId: 2, canWrite: false, gitStatus: null, commits, totalCommits: 2, offset: 0, initialPane: 'commits' },
  })
  await view.findAll('.commit-item')[1].trigger('click')
  await flushPromises()
  pending.resolve({ ...commits[0], ...extra })
  await flushPromises()
  expect(view.get('.commit-detail-head h3').text()).toBe('second')
  view.unmount()
})
