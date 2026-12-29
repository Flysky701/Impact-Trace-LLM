import { defineConfig } from '@playwright/test'
import { spawnSync } from 'node:child_process'
import { existsSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const repoRoot = fileURLToPath(new URL('../', import.meta.url))
const port = Number(process.env.E2E_PORT || 18765)
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('无效的 E2E_PORT')
const baseURL = `http://127.0.0.1:${port}`

function findPython() {
  const git = spawnSync('git', ['rev-parse', '--git-common-dir'], { cwd: repoRoot, encoding: 'utf8' })
  const roots = [repoRoot]
  if (git.status === 0) roots.push(dirname(resolve(repoRoot, git.stdout.trim())))
  const venv = roots.flatMap(root => [join(root, '.venv/Scripts/python.exe'), join(root, '.venv/bin/python')])
  return venv.find(existsSync) || (spawnSync('python', ['--version']).status === 0 ? 'python' : 'python3')
}

// Workers reload the config. Only the runner owns the directory and removes it after webServer stops.
process.env.IMPACT_PYTHON ||= findPython()
if (!process.env.IMPACT_E2E_ROOT) {
  const root = mkdtempSync(join(tmpdir(), 'impact-e2e-'))
  process.env.IMPACT_E2E_ROOT = root
  process.once('exit', () => rmSync(root, { recursive: true, force: true, maxRetries: 5 }))
}
const root = process.env.IMPACT_E2E_ROOT
const startServer = [
  'import os, uvicorn',
  'from pathlib import Path',
  'from backend.app.bootstrap import bootstrap',
  "bootstrap(credential_file=Path(os.environ['IMPACT_E2E_ROOT']) / 'demo-credentials.txt')",
  `uvicorn.run('backend.app.main:create_app', factory=True, host='127.0.0.1', port=${port}, log_level='warning')`,
].join('; ')

const executablePath = process.env.PLAYWRIGHT_EXECUTABLE_PATH
const edge = process.platform === 'win32' && ['ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA']
  .some(key => process.env[key] && existsSync(join(process.env[key]!, 'Microsoft/Edge/Application/msedge.exe')))
const channel = process.env.PLAYWRIGHT_CHANNEL || (edge ? 'msedge' : undefined)

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  timeout: 120_000,
  expect: { timeout: 15_000 },
  webServer: {
    cwd: repoRoot,
    command: `"${process.env.IMPACT_PYTHON}" -c "${startServer}"`,
    url: `${baseURL}/api/health`,
    reuseExistingServer: false,
    env: {
      IMPACT_E2E_ROOT: root,
      IMPACT_DATABASE_URL: `sqlite:///${join(root, 'e2e.db').replaceAll('\\', '/')}`,
      IMPACT_REPOSITORY_ROOTS: root,
      IMPACT_MODE: 'local',
      IMPACT_SECURE_COOKIES: '0',
      IMPACT_PUBLIC_URL: '',
      IMPACT_LLM_API_KEY: '',
      PYTHONDONTWRITEBYTECODE: '1',
    },
  },
  use: {
    baseURL,
    ...(executablePath ? { launchOptions: { executablePath } } : { channel }),
    headless: true,
    viewport: { width: 1440, height: 900 },
  },
})
