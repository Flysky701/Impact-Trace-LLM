import { reactive, type InjectionKey } from 'vue'
import { api, type ChatThreadDetail, type ChatThreadSummary, type ProjectChatsResponse } from './api'

export interface ProjectChatState {
  path: string
  canRequest: () => boolean
  threads: ChatThreadSummary[]
  activeThread: ChatThreadDetail | null
  draftQuestion: string
  tab: 'chat' | 'notes' | 'details'
  loaded: boolean
  pending: 'load' | 'select' | 'create' | 'delete' | 'send' | null
  error: string
}

export function createProjectChatCache(canRequest = (_userId: number) => true) {
  const workspaces = new Map<string, ProjectChatState>()
  return (userId: number, projectId: number) => {
    const key = `${userId}:${projectId}`
    let state = workspaces.get(key)
    if (!state) {
      state = reactive<ProjectChatState>({
        path: `/projects/${projectId}/chats`, canRequest: () => canRequest(userId),
        threads: [], activeThread: null, draftQuestion: '', tab: 'chat', loaded: false, pending: null, error: '',
      })
      workspaces.set(key, state)
    }
    return state
  }
}

export const projectChatCacheKey: InjectionKey<ReturnType<typeof createProjectChatCache>> = Symbol('projectChatCache')

export async function refreshProjectChats(state: ProjectChatState, preserveActive = false) {
  const result = await api<ProjectChatsResponse>(state.path)
  state.threads = result.threads
  const activeId = state.activeThread?.id
  if (!preserveActive || !result.threads.some(thread => thread.id === activeId)) {
    state.activeThread = result.active_thread
  }
  state.loaded = true
}

export async function runChatAction(
  state: ProjectChatState, pending: NonNullable<ProjectChatState['pending']>, action: () => Promise<void>,
) {
  if (state.pending || !state.canRequest()) return
  state.pending = pending
  state.error = ''
  try { await action() }
  catch (cause) { state.error = cause instanceof Error ? cause.message : '对话操作失败，请重试。' }
  finally { state.pending = null }
}

export function loadProjectChats(state: ProjectChatState) {
  if (!state.loaded) return runChatAction(state, 'load', () => refreshProjectChats(state))
}
