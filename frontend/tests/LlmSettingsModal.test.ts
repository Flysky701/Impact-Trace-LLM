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
