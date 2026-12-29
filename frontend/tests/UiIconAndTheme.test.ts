import { readFileSync } from 'node:fs'
import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import UiIcon, { type IconName } from '../src/components/UiIcon.vue'

const names: IconName[] = [
  'moon', 'sun', 'alert', 'close', 'folder', 'file-code', 'arrow-up-left', 'git-branch',
  'git-pull-request', 'github', 'hard-drive', 'message', 'sparkles', 'send', 'plus', 'trash',
  'layers', 'workflow', 'database', 'chevron-right', 'arrow-left', 'arrow-up', 'arrow-down',
  'maximize', 'download', 'refresh', 'shield-check', 'settings', 'users', 'minus', 'arrow-right',
  'git-commit', 'diff', 'play', 'square', 'panel-left', 'panel-left-close', 'logout', 'repo',
]

it('所有图标都使用独立路径，统一尺寸、描边并对辅助技术隐藏', async () => {
  const icon = mount(UiIcon, { props: { name: 'moon' } })
  const paths = new Set<string>()
  for (const name of names) {
    await icon.setProps({ name })
    expect(icon.get('svg').attributes()).toMatchObject({
      'data-icon': name, width: '15', height: '15', viewBox: '0 0 24 24',
      fill: 'none', stroke: 'currentColor', 'stroke-width': '1.65',
      'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true',
    })
    const path = icon.get('path[d]').attributes().d
    expect(path).toMatch(/^[Mm]/)
    paths.add(path)
  }
  expect(paths.size).toBe(names.length)
  await icon.setProps({ size: 20, strokeWidth: 2 })
  expect(icon.attributes()).toMatchObject({ width: '20', height: '20', 'stroke-width': '2' })
  icon.unmount()
})

it('深色主题使用指定的炭黑色板，六类拓扑卡片保持暗底和单独的色条', () => {
  const style = document.createElement('style')
  // Vitest disables CSS imports in this project. Exercise the actual stylesheet in jsdom.
  style.textContent = readFileSync('src/style.css', 'utf8')
  document.head.append(style)
  const root = document.createElement('div')
  root.dataset.theme = 'dark'
  document.body.append(root)
  try {
    const palette = {
      bg: '#050507', 'subbar-bg': '#09090C', 'canvas-bg': '#060608', 'canvas-dot': '#1D1E26',
      'sidebar-bg': '#08080B', 'sidebar-border': '#1C1E26',
      surface: '#0D0E12', subtle: '#121318', hover: '#1A1C23', border: '#22242D',
      'border-soft': '#181A22', 'border-strong': '#323542', primary: '#F5F5F7',
      secondary: '#C6C9D2', muted: '#828694', accent: '#60A5FA', 'accent-soft': '#0F1A2E',
      'accent-border': '#1E3A5F', 'action-bg': '#F5F5F7', 'action-hover': '#FFFFFF',
      'action-fg': '#09090B', 'focus-ring': '#60A5FA3D', overlay: 'rgba(0, 0, 0, 0.72)',
      'green-bg': '#061D13', 'green-border': '#16A34A', 'green-fg': '#4ADE80',
      'red-soft': '#1D0A0E', 'red-border': '#DC2626', 'red-fg': '#F87171',
      'amber-soft': '#1D1406', 'amber-border': '#D97706', 'amber-fg': '#FBBF24',
      'edge-stroke': '#3F4352', 'edge-active': '#60A5FA',
      'card-shadow': '0 4px 16px rgba(0, 0, 0, 0.55)',
      'drawer-shadow': '-12px 0 36px rgba(0, 0, 0, 0.72)',
    }
    const theme = getComputedStyle(root)
    for (const [key, value] of Object.entries(palette)) {
      expect(theme.getPropertyValue('--' + key).trim(), key).toBe(value)
    }
    const stripes = new Set<string>()
    for (const tone of ['ui', 'core', 'data', 'io', 'vision', 'infra']) {
      const card = document.createElement('div')
      card.className = 'tone-' + tone
      root.append(card)
      const colors = getComputedStyle(card)
      const bg = colors.getPropertyValue('--tone-card-bg').trim()
      expect(bg).toMatch(/^#(?:0[D-F]|1[01])(?:0[EF]|1[0-2])1[2-7]$/i)
      for (const key of ['--tone-border', '--tone-badge-bg', '--tone-badge-fg', '--card-stripe']) {
        expect(colors.getPropertyValue(key).trim()).toMatch(/^#[0-9A-F]{6}$/i)
      }
      stripes.add(colors.getPropertyValue('--card-stripe'))
    }
    expect(stripes.size).toBe(6)
    root.dataset.theme = 'light'
    const light = getComputedStyle(root)
    expect(light.getPropertyValue('--sidebar-bg').trim()).toBe('#F8FAFC')
    expect(light.getPropertyValue('--sidebar-border').trim()).toBe('#E2E8F0')
  } finally {
    root.remove()
    style.remove()
  }
})
