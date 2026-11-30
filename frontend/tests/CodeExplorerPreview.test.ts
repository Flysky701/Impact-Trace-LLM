import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { api, readPdf } from '../src/api'
import CodeExplorerView from '../src/components/CodeExplorerView.vue'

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
