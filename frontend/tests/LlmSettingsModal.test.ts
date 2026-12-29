import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import LlmSettingsModal from '../src/components/LlmSettingsModal.vue'
import { api, type LlmSettings } from '../src/api'

vi.mock('../src/api', () => ({ api: vi.fn() }))

const settings: LlmSettings = {
  provider: 'openai_compatible',
  base_url: 'https://provider.invalid/v1',
  model: 'saved-model',
  configured: false,
  masked_key: '',
  presets: [],
}

afterEach(() => vi.resetAllMocks())
enableAutoUnmount(afterEach)

it('closes on Escape and releases its listener on unmount', () => {
  const close = vi.fn()
  const modal = mount(LlmSettingsModal, { props: { settings, isAdmin: true, onClose: close } })
  expect(modal.get('.model-body').find('button[type=submit]').exists()).toBe(true)
  const escape = () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
  escape()
  expect(close).toHaveBeenCalledTimes(1)
  modal.unmount()
  escape()
  expect(close).toHaveBeenCalledTimes(1)
})

it('切换预设后清除旧密钥，通过图标读取列表、重试连接和关闭弹窗', async () => {
  const preset = { id: 'example', label: '示例服务', provider: 'gemini', base_url: 'https://example.invalid', model: 'sample' }
  const request = vi.mocked(api)
  request.mockResolvedValueOnce({ models: [] }).mockRejectedValueOnce(new Error('连接超时'))
    .mockResolvedValueOnce({ model: preset.model, latency_ms: 12 })
  const modal = mount(LlmSettingsModal, { props: { settings: { ...settings, presets: [preset] }, isAdmin: true } })
  const key = modal.get<HTMLInputElement>('[name=llmApiKey]')
  await key.setValue('placeholder')
  await modal.get('.chip-btn').trigger('click')
  expect(key.element.value).toBe('')
  expect(modal.get('[role=status]').text()).toContain('示例服务')
  await modal.get('[data-icon=refresh]').trigger('click')
  await flushPromises()
  expect(modal.get('[role=status]').text()).toContain('手动填写模型名称')
  const check = modal.get('[data-icon=shield-check]')
  await check.trigger('click')
  await flushPromises()
  expect(modal.get('[role=status].err').text()).toBe('连接超时')
  await check.trigger('click')
  await flushPromises()
  expect(request).toHaveBeenLastCalledWith('/settings/llm/test', 'POST', {
    provider: preset.provider, base_url: preset.base_url, model: preset.model, api_key: '', clear_key: false,
  })
  expect(modal.get('[role=status]').text()).toBe('连接正常 (sample · 12ms)')
  await modal.get('[aria-label=关闭模型设置] [data-icon=close]').trigger('click')
  expect(modal.emitted('close')).toEqual([[]])
})

it('reads models without a model name and saves only after the user selects one and submits', async () => {
  const request = vi.mocked(api)
  request.mockResolvedValueOnce({ models: [{ id: 'chosen-model', label: 'Chosen model' }] })
  request.mockResolvedValueOnce({ ...settings, model: 'chosen-model' })
  const modal = mount(LlmSettingsModal, { props: { settings, isAdmin: true } })
  const model = modal.get<HTMLInputElement>('input[name=llmModel]')
  await model.setValue('')
  await modal.get('.model-controls button').trigger('click')
  await flushPromises()

  expect(request).toHaveBeenCalledExactlyOnceWith('/settings/llm/models', 'POST', {
    provider: settings.provider, base_url: settings.base_url, api_key: '', clear_key: false,
  })
  const choices = modal.get('select[name=detectedModel]')
  await choices.setValue('chosen-model')
  expect(model.element.value).toBe('chosen-model')
  expect(modal.emitted('updated')).toBeUndefined()
  expect(request).toHaveBeenCalledTimes(1)

  await modal.get('form').trigger('submit')
  await flushPromises()
  expect(request).toHaveBeenLastCalledWith('/settings/llm', 'PUT', expect.objectContaining({ model: 'chosen-model' }))
  expect(modal.emitted('updated')?.[0]?.[0]).toMatchObject({ model: 'chosen-model' })
})

it('keeps the manual model available after a failed read and drops old results when the address changes', async () => {
  const request = vi.mocked(api)
  request.mockResolvedValueOnce({ models: [{ id: 'old-model', label: 'Old model' }] })
  request.mockRejectedValueOnce(new Error('服务不可达'))
  const modal = mount(LlmSettingsModal, { props: { settings, isAdmin: true } })
  await modal.get('.model-controls button').trigger('click')
  await flushPromises()
  expect(modal.find('select[name=detectedModel]').exists()).toBe(true)

  await modal.get('input[name=llmBaseUrl]').setValue('https://other.invalid')
  expect(modal.find('select[name=detectedModel]').exists()).toBe(false)
  await modal.get('.model-controls button').trigger('click')
  await flushPromises()
  expect(modal.get('[role=status]').text()).toBe('服务不可达')
  expect(modal.get<HTMLInputElement>('input[name=llmModel]').element.value).toBe('saved-model')
  expect(modal.emitted('updated')).toBeUndefined()
})
