import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError, downloadBlob, exportAnalysis, setUnauthorizedHandler } from '../src/api'

afterEach(() => {
  setUnauthorizedHandler(null)
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})
describe('API transport', () => {
  it('sends same-origin cookies and the mutation header', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{"ok":true}', { status: 200 }))
    vi.stubGlobal('fetch', fetch)
    expect(await api('/projects', 'POST', { name: 'Demo' })).toEqual({ ok: true })
    expect(fetch).toHaveBeenCalledWith('/api/projects', expect.objectContaining({
      method: 'POST', credentials: 'same-origin', body: '{"name":"Demo"}',
      headers: expect.objectContaining({ 'X-Requested-With': 'ImpactTrace' }),
    }))
  })
  it('handles logout responses without parsing a body', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 204 })))
    expect(await api('/auth/logout', 'POST')).toBeUndefined()
  })
  it('keeps server errors readable and their status available', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{"detail":"请登录"}', { status: 401 })))
    await expect(api('/auth/me')).rejects.toMatchObject({ status: 401, message: '请登录' })
  })
  it.each(['{"detail":[]}', 'not json'])('handles invalid error payload %s', async body => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(body, { status: 500 })))
    await expect(api('/projects')).rejects.toThrow('请求未完成')
  })
  it('explains a disconnected backend', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('network')))
    await expect(api('/health')).rejects.toBeInstanceOf(ApiError)
    await expect(api('/health')).rejects.toThrow('无法连接服务')
  })
  it('combines FastAPI field errors without exposing rejected input', async () => {
    const detail = [
      { loc: ['body', 'title'], msg: 'Field required', type: 'missing', input: 'private' },
      { loc: ['body', 'files', 0], msg: '路径无效', type: 'value_error' },
      { loc: ['body', 'raw_log'], type: 'string_too_long', msg: 'String should have at most 12000 characters', ctx: { max_length: 12000 } },
    ]
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ detail }, { status: 422 })))
    await expect(api('/projects')).rejects.toMatchObject({ status: 422, message: '输入校验失败。title：必填项未填写；files.0：路径无效；raw_log：最多可输入 12000 个字符' })
  })
  it('expires the session for child requests including downloads, except login, until unregistered', async () => {
    const expire = vi.fn()
    setUnauthorizedHandler(expire)
    vi.stubGlobal('fetch', vi.fn(async () => new Response('expired', { status: 401 })))
    await expect(api('/auth/login', 'POST')).rejects.toMatchObject({ status: 401 })
    expect(expire).not.toHaveBeenCalled()
    await expect(downloadBlob('/reports')).rejects.toMatchObject({ status: 401 })
    expect(expire).toHaveBeenCalledTimes(1)
    setUnauthorizedHandler(null)
    await expect(api('/projects')).rejects.toMatchObject({ status: 401 })
    expect(expire).toHaveBeenCalledTimes(1)
  })
  it('uses UTF-8, quoted, plain and fallback filenames and revokes the temporary URL', async () => {
    const create = vi.fn(() => 'blob:analysis')
    const revoke = vi.fn()
    vi.stubGlobal('URL', class extends URL {
      static createObjectURL = create
      static revokeObjectURL = revoke
    })
    const files: string[] = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      expect(this.isConnected).toBe(true)
      expect(this.href).toBe('blob:analysis')
      files.push(this.download)
    })
    const fetch = vi.fn()
    for (const header of [
      "attachment; filename=other.md; filename*=UTF-8''%E6%8A%A5%E5%91%8A.md",
      'attachment; filename="task 2.json"', "attachment; filename*=UTF-8''%ZZ; filename=plain.txt", '', '',
    ]) fetch.mockResolvedValueOnce(new Response('report', { headers: { 'Content-Disposition': header } }))
    vi.stubGlobal('fetch', fetch)
    await exportAnalysis(2, 7, 'markdown')
    await exportAnalysis(2, 8, 'json')
    await downloadBlob('/direct')
    await exportAnalysis(2, 9, 'markdown')
    await exportAnalysis(2, 10, 'json')
    expect(fetch).toHaveBeenCalledWith('/api/projects/2/analyses/7/export?format=markdown', expect.objectContaining({ method: 'GET' }))
    expect(fetch).toHaveBeenCalledWith('/api/projects/2/analyses/8/export?format=json', expect.objectContaining({ method: 'GET' }))
    expect(files).toEqual(['报告.md', 'task 2.json', 'plain.txt', 'analysis-9.md', 'analysis-10.json'])
    expect(create).toHaveBeenCalledTimes(5)
    expect(revoke).toHaveBeenCalledTimes(5)
    expect(revoke).toHaveBeenCalledWith('blob:analysis')
    expect(document.querySelector('a[download]')).toBeNull()
  })
})
