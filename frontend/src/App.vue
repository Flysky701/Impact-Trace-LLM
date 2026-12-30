<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, provide, ref } from 'vue'
import {
  api, ApiError, setUnauthorizedHandler,
  type AiStatus, type AnalysisDetail, type AnalysisSummary, type Anchor, type AppConfig, type DrawerFocus,
  type GitStatus, type History, type LlmSettings, type MaintenanceNote, type Project,
  type ProjectMemberItem, type ProjectSetup, type RepoRefs, type User,
} from './api'
import AdminAccessModal from './components/AdminAccessModal.vue'
import CodeExplorerView from './components/CodeExplorerView.vue'
import ContextDrawer from './components/ContextDrawer.vue'
import GitWorkspaceView from './components/GitWorkspaceView.vue'
import LandingAppleScroll from './components/landing/LandingAppleScroll.vue'
import LandingBentoGrid from './components/landing/LandingBentoGrid.vue'
import LandingHeroFlow from './components/landing/LandingHeroFlow.vue'
import LandingInteractiveGraph from './components/landing/LandingInteractiveGraph.vue'
import LlmSettingsModal from './components/LlmSettingsModal.vue'
import OverviewView from './components/OverviewView.vue'
import ReviewView from './components/ReviewView.vue'
import UiIcon from './components/UiIcon.vue'
import { createProjectChatCache, loadProjectChats, projectChatCacheKey } from './projectChats'

type Tab = 'overview' | 'code' | 'git' | 'review'
type ComparePreset = { base: string; head: string; title: string; taskType?: 'commit_compare' | 'pull_request' }

const user = ref<User | null>(null)
const username = ref('')
const password = ref('')
const error = ref('')
const loading = ref(false)
const restoring = ref(true)
const config = ref<AppConfig | null>(null)
const roleLabels: Record<User['role'], string> = { admin: '系统管理员', user: '普通用户', developer: '开发者', reviewer: '审核者' }
const aiStatus = ref<AiStatus | null>(null)
const llmSettings = ref<LlmSettings | null>(null)
const showLlm = ref(false)
const showAccess = ref(false)
const loggingOut = ref(false)
const getProjectChat = createProjectChatCache(id => user.value?.id === id && !loggingOut.value)
provide(projectChatCacheKey, getProjectChat)

const themeKey = 'impacttrace-theme'
const theme = ref<'light' | 'dark'>('light')
try { if (localStorage.getItem(themeKey) === 'dark') theme.value = 'dark' } catch {}
document.documentElement.dataset.theme = theme.value
const showBackToTop = ref(false)

function toggleTheme() {
  theme.value = theme.value === 'light' ? 'dark' : 'light'
  document.documentElement.dataset.theme = theme.value
  try { localStorage.setItem(themeKey, theme.value) } catch {}
}

type LandingStyle = 'v1' | 'v2' | 'v3' | 'v4'
const landingStyleKey = 'impacttrace-landing-style'
const landingOptions = [
  { id: 'v1', label: '方案 1 · 双栏光轨', component: LandingHeroFlow },
  { id: 'v2', label: '方案 2 · 苹果滚动', component: LandingAppleScroll },
  { id: 'v3', label: '方案 3 · 交互星图', component: LandingInteractiveGraph },
  { id: 'v4', label: '方案 4 · Bento 网格', component: LandingBentoGrid },
] as const
const landingStyle = ref<LandingStyle>('v1')
try {
  const saved = localStorage.getItem(landingStyleKey)
  landingStyle.value = landingOptions.find(option => option.id === saved)?.id ?? 'v1'
} catch {}
const activeLanding = computed(() => landingOptions.find(option => option.id === landingStyle.value)!.component)

function selectLandingStyle(next: LandingStyle) {
  landingStyle.value = next
  try { localStorage.setItem(landingStyleKey, next) } catch {}
}

function updateBackToTop() { showBackToTop.value = window.scrollY > 180 }
function scrollToTop() { window.scrollTo({ top: 0, behavior: 'smooth' }) }

const sidebarKey = 'impacttrace-sidebar-collapsed'
const sidebarCollapsed = ref(false)
try {
  const saved = localStorage.getItem(sidebarKey)
  sidebarCollapsed.value = saved === 'true' || saved === '1'
} catch {}
const isMobile = ref(window.innerWidth <= 860)
const mobileSidebarOpen = ref(false)
const sidebarVisible = computed(() => isMobile.value ? mobileSidebarOpen.value : !sidebarCollapsed.value)
const expandButton = ref<HTMLButtonElement>()
const collapseButton = ref<HTMLButtonElement>()

function resizeWorkspace() {
  isMobile.value = window.innerWidth <= 860
  if (!isMobile.value) mobileSidebarOpen.value = false
}

async function setSidebarOpen(open: boolean) {
  if (isMobile.value) mobileSidebarOpen.value = open
  else {
    sidebarCollapsed.value = !open
    try { localStorage.setItem(sidebarKey, String(!open)) } catch {}
  }
  await nextTick()
  const button = open ? collapseButton.value : expandButton.value
  button?.focus({ preventScroll: true })
}

function onSidebarKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && mobileSidebarOpen.value) void setSidebarOpen(false)
}

const projects = ref<Project[]>([])
const projectId = ref<number>()
const selected = computed(() => projects.value.find(project => project.id === projectId.value))
const activeTab = ref<Tab>('overview')
const gitPane = ref<'changes' | 'commits'>('changes')
const taskId = ref<number | null>(null)
const reviewRevision = ref('')
const codeRevision = ref('')
const presetCompare = ref<ComparePreset | null>(null)
const architectureTask = ref<AnalysisDetail | null>(null)
const returningToReview = ref(false)

const refs = ref<RepoRefs | null>(null)
const gitStatus = ref<GitStatus | null>(null)
const history = ref<History | null>(null)
const offset = ref(0)
const analyses = ref<AnalysisSummary[]>([])
const notes = ref<MaintenanceNote[]>([])
const members = ref<ProjectMemberItem[] | null>(null)
const drawerFocus = ref<DrawerFocus | null>(null)
const codeTarget = ref<{ revision: string; path: string; range: [number, number] | null } | null>(null)

const showForm = ref(false)
const editingProject = ref(false)
const source = ref<'remote' | 'local'>('remote')
const remoteUrl = ref('')
const name = ref('')
const repositoryPath = ref('')
const description = ref('')
const ownerId = ref<number | null>(null)
const reviewerId = ref<number | null>(null)
const candidates = ref<User[]>([])
const reviewers = computed(() => candidates.value.filter(person => person.role === 'reviewer'))
const owners = computed(() => candidates.value.filter(person => person.role !== 'reviewer'))
const serverRoots = ref<string[]>([])

let session = 0
let workspace = 0
let historyRequest = 0
let notesRequest = 0
let projectsRequest = 0
let analysesRequest = 0
const isAdmin = computed(() => user.value?.role === 'admin')
const isReviewer = computed(() => user.value?.role === 'reviewer')
const isMaintainer = computed(() => isAdmin.value || !isReviewer.value && selected.value?.my_access === 'maintainer')
const canManageNotes = computed(() => {
  if (!user.value || !selected.value) return false
  const access = selected.value.my_access
  return isAdmin.value || access === 'maintainer' || access === 'collaborator'
})
const canAnalyze = computed(() => canManageNotes.value && !isReviewer.value)
const canReview = computed(() => canManageNotes.value && user.value?.role !== 'developer')
const canCreate = computed(() => !isReviewer.value && (config.value?.can_create_projects || isAdmin.value))
const canEdit = computed(() => isAdmin.value || !isReviewer.value && (isMaintainer.value || selected.value?.owner_id === user.value?.id))
const canConfigureAi = computed(() => !isReviewer.value && (isAdmin.value || aiStatus.value?.can_configure))
const isServer = computed(() => config.value?.mode ? config.value.mode === 'server' : Boolean(config.value && !config.value.can_create_projects))
const contributorCount = computed(() => members.value?.filter(member => member.access_level !== 'viewer').length ?? selected.value?.member_count)
const pullCount = computed(() => analyses.value.filter(item => item.task_type === 'pull_request' && item.latest_verdict !== 'approved').length)
const openNoteCount = computed(() => notes.value.filter(note => !note.resolved).length)
const dirtyCount = computed(() => gitStatus.value ? gitStatus.value.staged.length + gitStatus.value.unstaged.length + gitStatus.value.untracked.length : 0)

function resetWorkspace() {
  workspace++
  refs.value = null; gitStatus.value = null; history.value = null; offset.value = 0
  analyses.value = []; notes.value = []; members.value = null; drawerFocus.value = null
  codeTarget.value = null; taskId.value = null; presetCompare.value = null
  reviewRevision.value = ''; codeRevision.value = ''
  architectureTask.value = null; returningToReview.value = false; gitPane.value = 'changes'
  editingProject.value = false
}

function clearSession() {
  session++
  resetWorkspace()
  user.value = null; config.value = null; projects.value = []; projectId.value = undefined
  mobileSidebarOpen.value = false
  aiStatus.value = null; llmSettings.value = null; showLlm.value = false; showAccess.value = false
  showForm.value = false; candidates.value = []; serverRoots.value = []; password.value = ''
}

function expireSession() {
  if (!user.value) return
  clearSession()
  writeRoute('', true)
  error.value = '会话已过期，请重新登录。'
}

function failure(cause: unknown) {
  if (cause instanceof ApiError && cause.status === 401) expireSession()
  error.value = cause instanceof Error ? cause.message : '操作失败，请重试。'
}

async function readConfig() {
  if (user.value?.role === 'reviewer') return null
  return api<AppConfig>('/config')
}

async function loadWorkspaceMeta() {
  const token = session
  const [available, settings, status] = await Promise.all([
    api<Project[]>('/projects'), readConfig(), api<AiStatus>('/ai/status'),
  ])
  if (token !== session) return
  projects.value = available; config.value = settings; aiStatus.value = status
}

async function login() {
  loading.value = true; error.value = ''
  try {
    user.value = await api<User>('/auth/login', 'POST', { username: username.value, password: password.value })
    password.value = ''
    await loadWorkspaceMeta()
    openInitialProject()
  } catch (cause) { failure(cause) }
  finally { loading.value = false }
}

async function logout() {
  loading.value = true; error.value = ''
  loggingOut.value = true
  try { await api('/auth/logout', 'POST'); clearSession(); writeRoute('', true) }
  catch (cause) { failure(cause) }
  finally { loading.value = false; loggingOut.value = false }
}

async function openAiSettings() {
  if (!canConfigureAi.value) return
  mobileSidebarOpen.value = false
  const token = session
  try {
    const settings = await api<LlmSettings>('/settings/llm')
    if (session === token) { llmSettings.value = settings; showLlm.value = true }
  } catch (cause) { if (session === token) failure(cause) }
}

function saveAiSettings(settings: LlmSettings) {
  llmSettings.value = settings
  aiStatus.value = { ...aiStatus.value, configured: settings.configured, model: settings.model }
}

async function loadProjectForm(edit: boolean) {
  const token = session
  try {
    const [setup, users] = await Promise.all([
      isServer.value && !edit ? api<ProjectSetup>('/admin/project-setup') : null,
      api<User[]>('/users/assignable'),
    ])
    if (token !== session) return
    if (setup) serverRoots.value = setup.repository_roots
    candidates.value = users
  } catch (cause) { if (token === session) failure(cause) }
}

function toggleCreate() {
  mobileSidebarOpen.value = false
  showForm.value = !showForm.value
  if (!showForm.value) return
  drawerFocus.value = null
  if (window.scrollY) window.scrollTo({ top: 0 })
  editingProject.value = false
  source.value = 'remote'; remoteUrl.value = ''
  name.value = ''; repositoryPath.value = ''; description.value = ''; ownerId.value = null
  reviewerId.value = null
  void loadProjectForm(false)
}

function toggleEdit() {
  if (!selected.value) return
  editingProject.value = !editingProject.value
  showForm.value = false
  name.value = selected.value.name; description.value = selected.value.description
  reviewerId.value = selected.value.reviewer_id
  if (editingProject.value) {
    drawerFocus.value = null
    if (window.scrollY) window.scrollTo({ top: 0 })
    void loadProjectForm(true)
  }
}

async function saveProject(edit: boolean) {
  if (loading.value || (edit ? !canEdit.value : !canCreate.value)) return
  const remote = !edit && source.value === 'remote'
  const trimmedName = name.value.trim()
  const location = (remote ? remoteUrl.value : repositoryPath.value).trim()
  if (!remote && !trimmedName) return
  if (!edit && (!location || isServer.value && !ownerId.value)) return
  loading.value = true; error.value = ''
  const token = session
  try {
    const fields = { description: description.value.trim(), reviewer_id: reviewerId.value }
    const project = edit
      ? await api<Project>(`/projects/${projectId.value}`, 'PATCH', { ...fields, name: trimmedName })
      : await api<Project>('/projects', 'POST', {
        ...fields,
        ...(trimmedName ? { name: trimmedName } : {}),
        ...(remote ? { remote_url: location } : { repository_path: location }),
        ...(isServer.value ? { owner_id: ownerId.value } : {}),
      })
    if (token !== session) return
    projects.value = [project, ...projects.value.filter(item => item.id !== project.id)]
    showForm.value = false; editingProject.value = false
    if (!edit) openProject(project.id)
    else void refreshMembers()
  } catch (cause) { if (token === session) failure(cause) }
  finally { loading.value = false }
}

async function refreshProjectPermissions(updated?: User) {
  const token = session
  const request = ++projectsRequest
  if (updated?.id === user.value?.id && updated) {
    user.value = updated
    aiStatus.value = null
    const [status, nextConfig] = await Promise.all([
      api<AiStatus>('/ai/status'), readConfig(),
    ]).catch(cause => { if (session === token) failure(cause); return [null, null] as const })
    if (token !== session || request !== projectsRequest) return
    aiStatus.value = status; config.value = nextConfig
  }
  try {
    const next = await api<Project[]>('/projects')
    if (token !== session || request !== projectsRequest) return
    projects.value = next
    if (!selected.value) openInitialProject()
    else await refreshMembers()
    if (!isAdmin.value && !isMaintainer.value) showAccess.value = false
  } catch (cause) { if (token === session && request === projectsRequest) failure(cause) }
}

async function refreshRefs() {
  const token = workspace
  const next = await api<RepoRefs>(`/projects/${projectId.value}/refs`).catch(() => null)
  if (token === workspace) refs.value = next
}

async function refreshGitStatus() {
  const token = workspace
  const next = await api<GitStatus>(`/projects/${projectId.value}/git/status`).catch(() => null)
  if (token === workspace) gitStatus.value = next
}

async function refreshMembers() {
  const token = workspace
  const next = await api<ProjectMemberItem[]>(`/projects/${projectId.value}/members`).catch(() => null)
  if (token === workspace) members.value = next
}

async function refreshNotes() {
  const token = workspace
  const request = ++notesRequest
  try {
    const next = await api<MaintenanceNote[]>(`/projects/${projectId.value}/notes`)
    if (token === workspace && request === notesRequest) notes.value = next
  } catch (cause) { if (token === workspace && request === notesRequest) failure(cause) }
}

async function refreshAnalyses(updated?: AnalysisSummary) {
  const token = workspace
  const request = ++analysesRequest
  if (updated) {
    const index = analyses.value.findIndex(item => item.id === updated.id)
    if (index === -1) analyses.value.unshift(updated)
    else analyses.value[index] = updated
  }
  try {
    const next = await api<AnalysisSummary[]>(`/projects/${projectId.value}/analyses`)
    if (token === workspace && request === analysesRequest) analyses.value = next
  } catch (cause) { if (token === workspace && request === analysesRequest) failure(cause) }
}

async function loadHistory() {
  const token = workspace
  const request = ++historyRequest
  try {
    const next = await api<History>(`/projects/${projectId.value}/commits?offset=${offset.value}`)
    if (token === workspace && request === historyRequest) history.value = next
  } catch (cause) { if (token === workspace && request === historyRequest) failure(cause) }
}

function paginate(delta: number) {
  offset.value = Math.max(0, offset.value + delta)
  void loadHistory()
}

function refreshGit() {
  offset.value = 0
  void Promise.all([refreshRefs(), refreshGitStatus(), loadHistory()])
}

function readRoute(): { id: number; tab: 'review' | 'code'; task: number | null } | null {
  const match = /^#\/projects\/(\d+)\/(code|pulls(?:\/(\d+))?)$/.exec(window.location.hash)
  return match && { id: Number(match[1]), tab: match[2] === 'code' ? 'code' : 'review', task: Number(match[3]) || null }
}

function writeRoute(hash: string, replace = false) {
  if (window.location.hash === hash) return
  const url = window.location.pathname + window.location.search + hash
  if (replace) window.history.replaceState(null, '', url)
  else window.history.pushState(null, '', url)
}

function pullRoute() {
  return `#/projects/${projectId.value}/pulls${taskId.value ? '/' + taskId.value : ''}`
}

function selectTask(id: number | null) {
  reviewRevision.value = ''
  taskId.value = id
  drawerFocus.value = null
  writeRoute(pullRoute())
}

function openProject(id: number, tab: Tab = 'overview', task: number | null = null) {
  mobileSidebarOpen.value = false
  resetWorkspace()
  projectId.value = id
  activeTab.value = tab
  taskId.value = task
  writeRoute(tab === 'review' ? pullRoute() : tab === 'code' ? `#/projects/${id}/code` : '', true)
  if (user.value) void loadProjectChats(getProjectChat(user.value.id, id))
  void Promise.all([refreshRefs(), refreshGitStatus(), loadHistory(), refreshAnalyses(), refreshNotes(), refreshMembers()])
}

function openInitialProject() {
  const route = readRoute()
  const requested = route && projects.value.some(project => project.id === route.id)
  if (route && !requested) error.value = '当前账号无法打开链接中的仓库。'
  if (route && requested) openProject(route.id, route.tab, route.task)
  else if (projects.value[0]) openProject(projects.value[0].id)
  else { projectId.value = undefined; resetWorkspace(); writeRoute('', true) }
}

function navigate(tab: Tab) {
  activeTab.value = tab; drawerFocus.value = null; codeTarget.value = null
  architectureTask.value = null; returningToReview.value = false; presetCompare.value = null
  if (tab === 'review') selectTask(null)
  else writeRoute('')
}

function applyHistoryRoute() {
  if (!user.value) return
  const route = readRoute()
  if (!route) { navigate('overview'); return }
  const { id, tab, task } = route
  if (!projects.value.some(project => project.id === id)) { error.value = '当前账号无法打开链接中的仓库。'; return }
  if (projectId.value !== id) openProject(id, tab, task)
  else {
    if (tab === 'review') {
      if (taskId.value !== task) reviewRevision.value = ''
      taskId.value = task
    }
    activeTab.value = tab
    returningToReview.value = tab === 'code' && !!taskId.value && !!codeTarget.value
    architectureTask.value = null; drawerFocus.value = null; presetCompare.value = null
  }
}

function openGit(pane: 'changes' | 'commits') {
  gitPane.value = pane
  navigate('git')
}

function openArchitecture(task: AnalysisDetail) {
  architectureTask.value = task
  returningToReview.value = true
  drawerFocus.value = null
  activeTab.value = 'overview'
}

function jumpToAnchor(anchor: Anchor, revision: string) {
  if (activeTab.value === 'review' && taskId.value && projectId.value) {
    writeRoute(`#/projects/${projectId.value}/code`)
  }
  returningToReview.value ||= activeTab.value === 'review'
  drawerFocus.value = null
  codeTarget.value = { revision: revision || 'HEAD', path: anchor.path, range: [anchor.line, anchor.end || anchor.line] }
  activeTab.value = 'code'
}

function openSource(path: string, revision: string) {
  codeTarget.value = { revision, path, range: null }
  activeTab.value = 'code'
}

function openDraft(base: string, head: string, title: string, taskType: ComparePreset['taskType'] = 'pull_request') {
  navigate('review')
  presetCompare.value = { base, head, title, taskType }
}

const repositoryRevision = computed(() => {
  if (activeTab.value === 'review' && taskId.value) {
    return reviewRevision.value || analyses.value.find(item => item.id === taskId.value)?.head_sha
  }
  if (activeTab.value === 'code') return codeRevision.value || codeTarget.value?.revision || 'HEAD'
  return architectureTask.value?.head_sha || 'HEAD'
})

function onCodeRevision(revision: string) {
  codeRevision.value = revision
  if (drawerFocus.value?.repositoryWide) focusRepository()
  else if (drawerFocus.value?.revision !== revision) drawerFocus.value = null
}

function focusRepository() {
  if (!repositoryRevision.value) return
  drawerFocus.value = {
    title: selected.value?.name ?? '仓库', subtitle: '全仓问答与批注', howPlain: '', targetType: 'module',
    targetKey: `repository:${projectId.value}`, revision: repositoryRevision.value, anchors: [], repositoryWide: true,
  }
}

function toggleDrawer() {
  if (drawerFocus.value) drawerFocus.value = null
  else focusRepository()
}

onUnmounted(() => {
  setUnauthorizedHandler(null)
  session++; workspace++; loggingOut.value = true
  window.removeEventListener('resize', resizeWorkspace)
  window.removeEventListener('keydown', onSidebarKeydown)
  window.removeEventListener('hashchange', applyHistoryRoute)
  window.removeEventListener('scroll', updateBackToTop)
})
onMounted(async () => {
  setUnauthorizedHandler(expireSession)
  window.addEventListener('resize', resizeWorkspace)
  window.addEventListener('keydown', onSidebarKeydown)
  window.addEventListener('hashchange', applyHistoryRoute)
  window.addEventListener('scroll', updateBackToTop, { passive: true })
  updateBackToTop()
  try {
    user.value = await api<User>('/auth/me')
    await loadWorkspaceMeta()
    openInitialProject()
  } catch (cause) {
    if (cause instanceof ApiError && cause.status === 401) clearSession()
    else failure(cause)
  } finally { restoring.value = false }
})
</script>

<template>
  <div class="workspace-shell">
    <template v-if="user && !restoring">
      <div v-if="mobileSidebarOpen" class="sidebar-backdrop" aria-hidden="true" @click="setSidebarOpen(false)"></div>
      <aside v-if="sidebarVisible" class="workspace-sidebar" aria-label="工作台侧边栏">
        <div class="sidebar-header">
          <a class="logo" href="/" aria-label="ImpactTrace"><span class="logo-mark">IT</span><span class="logo-text">ImpactTrace</span></a>
          <button ref="collapseButton" type="button" class="sidebar-toggle" aria-label="收起侧边栏" @click="setSidebarOpen(false)">
            <UiIcon name="panel-left-close" />
          </button>
        </div>
        <div class="sidebar-repos">
          <h2 class="sidebar-section-label">代码仓库</h2>
          <nav class="repo-list" aria-label="仓库列表">
            <button v-for="project in projects" :key="project.id" type="button" class="repo-item" :title="project.name"
              :class="{ active: project.id === projectId }" :aria-pressed="project.id === projectId"
              :disabled="loading" @click="openProject(project.id)">
              <UiIcon name="repo" :size="14" /><span>{{ project.name }}</span>
            </button>
          </nav>
          <button v-if="canCreate" type="button" class="repo-add" :disabled="loading" :aria-expanded="showForm" @click="toggleCreate">
            <UiIcon :name="showForm ? 'close' : 'plus'" />{{ showForm ? '取消接入' : '接入仓库' }}
          </button>
        </div>
        <div class="sidebar-footer">
          <button v-if="canConfigureAi" type="button" class="ai-status-btn" @click="openAiSettings">
            <UiIcon name="sparkles" :size="14" /><span>AI 模型 · {{ aiStatus?.configured ? aiStatus.model : '未配置' }}</span>
          </button>
          <span v-else-if="aiStatus" class="ai-status-btn">
            <UiIcon name="sparkles" :size="14" /><span>AI 模型 · {{ aiStatus.configured ? aiStatus.model : '未配置' }}</span>
          </span>
          <button v-if="isAdmin || selected && isMaintainer" type="button" class="sidebar-members" @click="mobileSidebarOpen = false; showAccess = true">
            <UiIcon name="users" :size="14" />{{ isAdmin ? '成员与权限' : '仓库成员' }}
          </button>
          <div class="sidebar-user-card">
            <div class="user-chip">
              <span class="user-name" :title="user.username">{{ user.username }}</span>
              <span class="user-role">{{ roleLabels[user.role] }}</span>
            </div>
            <div class="user-actions">
              <button type="button" class="nav-logout" :disabled="loading" @click="logout"><UiIcon name="logout" :size="14" />退出</button>
              <button type="button" class="theme-toggle" aria-label="切换明暗主题" @click="toggleTheme">
                <UiIcon :name="theme === 'light' ? 'moon' : 'sun'" :size="14" />{{ theme === 'light' ? '深色' : '浅色' }}
              </button>
            </div>
          </div>
        </div>
      </aside>
    </template>

    <div class="shell" :inert="mobileSidebarOpen">
      <header v-if="restoring || !user" class="auth-topbar">
        <a class="logo" href="/" aria-label="ImpactTrace"><span class="logo-mark">IT</span><span class="logo-text">ImpactTrace</span></a>
        <nav v-if="!restoring" class="landing-switcher" aria-label="首页风格预览">
          <button v-for="option in landingOptions" :key="option.id" type="button" class="landing-pill"
            :class="{ active: landingStyle === option.id }" :aria-pressed="landingStyle === option.id"
            @click="selectLandingStyle(option.id)">{{ option.label }}</button>
        </nav>
        <button type="button" class="theme-toggle" aria-label="切换明暗主题" @click="toggleTheme">
          <UiIcon :name="theme === 'light' ? 'moon' : 'sun'" :size="14" />
          <span>{{ theme === 'light' ? '深色' : '浅色' }}</span>
        </button>
      </header>
      <header v-else class="workspace-topbar">
        <div class="topbar-left">
          <button v-if="sidebarCollapsed || isMobile" ref="expandButton" type="button" class="sidebar-toggle"
            aria-label="展开侧边栏" :aria-expanded="sidebarVisible" @click="setSidebarOpen(true)">
            <UiIcon name="panel-left" />
          </button>
          <template v-if="selected">
            <h1 class="repo-name" :title="selected.name">{{ selected.name }}</h1>
            <span v-if="refs?.current_branch" class="branch-badge" :title="refs.current_branch">
              <UiIcon name="git-branch" :size="13" /><span>{{ refs.current_branch }}</span>
            </span>
            <button v-if="dirtyCount" type="button" class="dirty-badge" :title="`${dirtyCount} 处未提交变更`" @click="openGit('changes')">
              {{ dirtyCount }}<span class="topbar-label"> 处未提交变更</span>
            </button>
          </template>
          <h1 v-else class="repo-name">工作台</h1>
        </div>
        <template v-if="selected">
          <nav class="repo-tabs" aria-label="仓库视图">
            <button type="button" :class="{ active: activeTab === 'overview' }" @click="navigate('overview')"><UiIcon name="layers" />架构拓扑</button>
            <button type="button" :class="{ active: activeTab === 'code' }" @click="navigate('code')"><UiIcon name="file-code" />代码仓库</button>
            <button type="button" :class="{ active: activeTab === 'git' }" @click="openGit('changes')"><UiIcon name="git-branch" />提交与分支</button>
            <button type="button" :class="{ active: activeTab === 'review' }" @click="navigate('review')">
              <UiIcon name="git-pull-request" />合并请求 <span v-if="pullCount" class="tab-count">{{ pullCount }}</span>
            </button>
          </nav>
          <div class="topbar-right">
            <button type="button" class="btn btn-sm topbar-qa-btn" title="问答与批注" :disabled="!drawerFocus && !repositoryRevision"
              :aria-pressed="Boolean(drawerFocus)" @click="toggleDrawer">
              <UiIcon name="message" /><span class="topbar-label">问答与批注</span> <span v-if="openNoteCount" class="tab-count">{{ openNoteCount }}</span>
            </button>
            <button v-if="canEdit" type="button" class="btn btn-sm topbar-settings-btn" :title="editingProject ? '收起设置' : '仓库设置'"
              :aria-expanded="editingProject" :disabled="loading" @click="toggleEdit">
              <UiIcon name="settings" /><span class="topbar-label">{{ editingProject ? '收起设置' : '仓库设置' }}</span>
            </button>
          </div>
        </template>
      </header>
      <form v-if="selected && editingProject && canEdit" class="edit-inline" @submit.prevent="saveProject(true)">
        <input v-model="name" name="editProjectName" aria-label="仓库名称" required maxlength="100" />
        <input v-model="description" name="editDescription" aria-label="仓库说明" maxlength="2000" />
        <select v-model="reviewerId" name="editReviewerId" aria-label="审核者（可选）">
          <option :value="null">不指定审核者</option>
          <option v-for="person in reviewers" :key="person.id" :value="person.id">{{ person.username }}</option>
        </select>
        <button class="btn btn-primary btn-sm" :disabled="loading">保存</button>
      </form>

      <div v-if="error && (user || restoring)" class="container workspace-alert">
        <div class="alert-bar err" role="alert">
          <span class="icon-label"><UiIcon name="alert" />{{ error }}</span>
          <button type="button" class="icon-close" aria-label="关闭提示" @click="error = ''"><UiIcon name="close" /></button>
        </div>
      </div>
      <div v-if="restoring" class="empty-box large" role="status">加载中…</div>
      <div v-else-if="!user" class="auth-stage">
        <Transition name="landing-fade" mode="out-in">
          <component
            :is="activeLanding"
            :key="landingStyle"
            v-model:username="username"
            v-model:password="password"
            :loading="loading"
            :error="error"
            :theme="theme"
            @submit="login"
            @clear-error="error = ''"
          />
        </Transition>
      </div>
      <template v-else>
        <div v-if="showForm && canCreate" class="container workspace-alert">
          <form class="card form-panel" @submit.prevent="saveProject(false)">
            <div class="row-gap">
              <strong>接入仓库</strong>
              <div class="pill-group repo-source" role="group" aria-label="仓库来源">
                <button type="button" class="tab-pill" :class="{ active: source === 'remote' }" :aria-pressed="source === 'remote'"
                  :disabled="loading" @click="source = 'remote'"><UiIcon name="github" />GitHub / Git 链接</button>
                <button type="button" class="tab-pill" :class="{ active: source === 'local' }" :aria-pressed="source === 'local'"
                  :disabled="loading" @click="source = 'local'"><UiIcon name="hard-drive" />本地工作副本</button>
              </div>
            </div>
            <div class="grid-2">
              <label v-if="source === 'remote'">仓库链接
                <input v-model="remoteUrl" name="remoteUrl" placeholder="https://github.com/owner/repo.git" required maxlength="1000" spellcheck="false" />
              </label>
              <label v-else>工作副本路径<input v-model="repositoryPath" name="repositoryPath" required maxlength="1000" />
                <small v-if="(isServer ? serverRoots : config?.repository_roots)?.length" class="muted">允许目录 {{ (isServer ? serverRoots : config?.repository_roots)?.join('、') }}</small>
              </label>
              <label>仓库名称
                <input v-model="name" name="projectName" :required="source === 'local'" maxlength="100"
                  :placeholder="source === 'remote' ? '留空将自动从链接推断' : undefined" />
              </label>
              <label v-if="isServer">仓库所有者
                <select v-model="ownerId" name="ownerId" required>
                  <option :value="null" disabled>选择所有者</option>
                  <option v-for="person in owners" :key="person.id" :value="person.id">{{ person.username }}</option>
                </select>
              </label>
              <label>审核者（可选）
                <select v-model="reviewerId" name="reviewerId">
                  <option :value="null">不指定审核者</option>
                  <option v-for="person in reviewers" :key="person.id" :value="person.id">{{ person.username }}</option>
                </select>
              </label>
              <label>说明（可选）<input v-model="description" name="description" maxlength="2000" /></label>
            </div>
            <div class="row-end">
              <button type="submit" class="btn btn-primary" :disabled="loading || isServer && !ownerId">
                {{ loading && source === 'remote' ? '正在克隆仓库…' : '确认接入' }}
              </button>
            </div>
          </form>
        </div>
        <main v-if="!selected" class="container workspace-main">
          <p class="card empty-box large">{{ canCreate ? '尚未接入仓库。' : '暂无可访问的仓库。' }}</p>
        </main>
        <main v-else :key="`${user.id}:${selected.id}`" class="container workspace-main stack-md">
          <div v-if="returningToReview" class="row-between">
            <button type="button" class="btn btn-sm" @click="activeTab = 'review'; returningToReview = false; architectureTask = null; drawerFocus = null; selectTask(taskId)"><UiIcon name="arrow-left" />返回合并请求</button>
            <span v-if="architectureTask" class="muted">{{ architectureTask.title }}</span>
          </div>
          <OverviewView v-if="activeTab === 'overview'" :project-id="selected.id" :revision="architectureTask?.head_sha || 'HEAD'"
            :notes="notes" :impact="architectureTask?.result?.impactTopology"
            @inspect="drawerFocus = $event" @open-code="jumpToAnchor" @error="failure" />
          <CodeExplorerView v-else-if="activeTab === 'code'" :project-id="selected.id" :repo-name="selected.name" :refs="refs"
            :latest-commit="history?.commits[0] || null" :total-commits="history?.total || 0"
            :initial-ref="codeTarget?.revision" :target-file="codeTarget?.path" :highlight-range="codeTarget?.range"
            :notes="notes" :can-manage-notes="canManageNotes" @revision-changed="onCodeRevision" @inspect="drawerFocus = $event" @open-commits="openGit('commits')" @error="failure" />
          <GitWorkspaceView v-else-if="activeTab === 'git'" :key="gitPane" :project-id="selected.id" :can-write="canAnalyze" :can-preview="canAnalyze"
            :git-status="gitStatus" :commits="history?.commits || []" :total-commits="history?.total || 0" :offset="offset" :initial-pane="gitPane"
            @refresh="refreshGit" @status-changed="gitStatus = $event" @committed="refreshGit" @branch-changed="refreshGit" @paginate="paginate"
            @open-source="openSource" @review-refs="openDraft" @preview-worktree="openDraft('HEAD', 'WORKTREE', '工作区变动预审', 'commit_compare')" @error="failure" />
          <ReviewView v-else :project-id="selected.id" :can-write="canAnalyze" :can-manage-notes="canManageNotes" :can-fetch="canAnalyze"
            :current-user="user" :can-review="canReview" :member-count="contributorCount" :llm-configured="Boolean(aiStatus?.configured)"
            :analyses="analyses" :commits="history?.commits || []" :refs-data="refs" :initial-task-id="taskId" :preset-compare="presetCompare" :notes="notes"
            @select-task="selectTask" @revision-changed="reviewRevision = $event" @analyses-changed="refreshAnalyses" @notes-changed="refreshNotes" @refs-updated="refs = $event"
            @preset-consumed="presetCompare = null" @inspect="drawerFocus = $event" @open-anchor="jumpToAnchor" @open-architecture="openArchitecture" />
          <Transition name="drawer-slide">
            <ContextDrawer v-if="drawerFocus" :project-id="selected.id" :user-id="user.id" :focus="drawerFocus" :notes="notes" :can-manage-notes="canManageNotes"
              @close="drawerFocus = null" @clear-focus="focusRepository" @notes-changed="refreshNotes" @open-anchor="jumpToAnchor" />
          </Transition>
        </main>
        <AdminAccessModal v-if="showAccess && isMaintainer" :projects="projects" :project-id="projectId" :is-admin="isAdmin"
          @close="showAccess = false" @updated="refreshProjectPermissions" />
        <LlmSettingsModal v-if="showLlm && canConfigureAi" :settings="llmSettings" :is-admin="canConfigureAi"
          @close="showLlm = false" @updated="saveAiSettings" />
      </template>
      <button v-if="user && !restoring && showBackToTop" type="button" class="btn back-to-top" :class="{ 'beside-drawer': drawerFocus }"
        aria-label="回到顶部" @click="scrollToTop"><UiIcon name="arrow-up" /><span>回到顶部</span></button>
    </div>
  </div>
</template>
