<script setup lang="ts">
import MarkdownIt from 'markdown-it'
import { computed, inject, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import {
  api, type AnalysisDetail, type Anchor, type ChatThreadDetail, type DrawerFocus, type MaintenanceNote,
  type SendChatMessagePayload, type SendChatMessageResponse,
} from '../api'
import { createProjectChatCache, loadProjectChats, projectChatCacheKey, refreshProjectChats, runChatAction, type ProjectChatState } from '../projectChats'
import UiIcon from './UiIcon.vue'

const props = withDefaults(defineProps<{
  projectId: number; userId?: number; focus: DrawerFocus; notes: MaintenanceNote[]; canManageNotes?: boolean
}>(), { userId: 0 })
const emit = defineEmits<{ close: []; clearFocus: []; openAnchor: [anchor: Anchor, revision: string]; notesChanged: [] }>()

const kinds: Record<MaintenanceNote['kind'], string> = { issue: '问题', pitfall: '避坑', refactor: '重构', note: '备注' }
const globalFocus = computed(() => props.focus.repositoryWide)
const revision = computed(() => props.focus.revision || 'HEAD')
const previousRevision = ref('')
function shortRevision(value: string) {
  return /^[a-f0-9]{40,64}$/i.test(value) ? value.slice(0, 8) : value
}
watch(revision, (_, previous) => { previousRevision.value = previous })
function closeOnEscape(event: KeyboardEvent) {
  if (event.key === 'Escape' && !document.querySelector('.modal-mask')) emit('close')
}
onMounted(() => window.addEventListener('keydown', closeOnEscape))
onBeforeUnmount(() => window.removeEventListener('keydown', closeOnEscape))
const scope = ref<'related' | 'all'>('related')
const onlyOpen = ref(true)
const primaryPath = computed(() => props.focus.filePath || props.focus.anchors[0]?.path || '')
const primaryLine = computed(() => props.focus.lineNumber ?? props.focus.anchors[0]?.line ?? 0)
const shownNotes = computed(() => props.notes.filter(note => {
  if (onlyOpen.value && note.resolved) return false
  if (scope.value === 'all' || globalFocus.value) return true
  const focus = props.focus
  if (focus.targetType === 'pr') return note.task_id === focus.taskId
  if (focus.taskId && note.task_id && note.task_id !== focus.taskId) return false
  if (focus.relatedNoteIds?.includes(note.id) || note.target_type === focus.targetType && note.target_key === focus.targetKey) return true
  const path = note.file_path || note.target_key.split('::', 1)[0]
  if (focus.targetType === 'line') return path === primaryPath.value && note.line_number === primaryLine.value
  return Boolean(path && (path === primaryPath.value || focus.anchors.some(anchor => anchor.path === path)))
}))

const markdown = new MarkdownIt({ html: false, breaks: true, linkify: false })
markdown.validateLink = url => /^(?:https?:|mailto:)/i.test(url)
markdown.renderer.rules.link_open = (tokens, index, options, _env, renderer) => {
  tokens[index].attrSet('target', '_blank')
  tokens[index].attrSet('rel', 'noopener noreferrer')
  return renderer.renderToken(tokens, index, options)
}
// Keep image descriptions without loading resources supplied by an answer.
markdown.renderer.rules.image = (tokens, index, options, env, renderer) =>
  markdown.utils.escapeHtml(renderer.renderInlineAsText(tokens[index].children ?? [], options, env))

type DrawerChat = ProjectChatState & { pendingQuestion?: SendChatMessagePayload }
const getChat = inject(projectChatCacheKey, createProjectChatCache, true)
const chat = computed<DrawerChat>(() => getChat(props.userId, props.projectId))
const chatDisabled = computed(() => !chat.value.loaded || !!chat.value.pending || !chat.value.canRequest())
const shownTab = computed(() => globalFocus.value && chat.value.tab === 'details' ? 'chat' : chat.value.tab)
const messages = computed(() => chat.value.activeThread?.messages.map(message => ({
  ...message, html: message.role === 'assistant' ? markdown.render(message.content) : '',
})) ?? [])
const messageLog = ref<HTMLElement | null>(null)
watch(chat, loadProjectChats, { immediate: true })
watch([messageLog, messages, () => chat.value.pendingQuestion], () => {
  const log = messageLog.value
  if (!log || (!messages.value.length && !chat.value.pendingQuestion)) return
  if (log.scrollTo) log.scrollTo({ top: log.scrollHeight, behavior: 'smooth' })
  else log.scrollTop = log.scrollHeight
}, { flush: 'post' })

const questionInput = ref<HTMLTextAreaElement | null>(null)
const composing = ref(false)
watch([questionInput, () => chat.value.draftQuestion], () => {
  const input = questionInput.value
  if (!input) return
  input.style.height = 'auto'
  input.style.height = Math.min(120, Math.max(36, input.scrollHeight)) + 'px'
}, { flush: 'post' })

function onEnter(event: KeyboardEvent) {
  if (event.shiftKey || composing.value || event.isComposing || event.keyCode === 229) return
  event.preventDefault()
  ask()
}

let noteLink = 0

const showNoteForm = ref(false)
const editingNoteId = ref<number | null>(null)
const savingNote = ref(false)
const noteError = ref('')
const noteForm = reactive({ kind: 'issue' as MaintenanceNote['kind'], title: '', content: '' })

function setNoteForm(open: boolean, note?: MaintenanceNote) {
  showNoteForm.value = open
  editingNoteId.value = note?.id ?? null
  noteError.value = ''
  Object.assign(noteForm, { kind: note?.kind ?? 'issue', title: note?.title ?? '', content: note?.content ?? '' })
}

watch(() => props.focus, () => {
  noteLink++
  setNoteForm(false)
  scope.value = globalFocus.value ? 'all' : 'related'
}, { immediate: true })

const quickPrompts = computed(() => globalFocus.value
  ? ['这个项目的整体架构是如何分层的？', '核心数据流是从哪里进出的？', '新人上手建议优先阅读哪些文件？']
  : ['这里的核心职责和实现逻辑是什么？', '哪些上游模块或调用方依赖这里？', '如果改动这里，最需要注意哪些风险？'])

function selectThread(event: Event) {
  const picker = event.target as HTMLSelectElement
  const id = Number(picker.value)
  const state = chat.value
  picker.value = state.activeThread ? String(state.activeThread.id) : ''
  if (chatDisabled.value || !id || state.activeThread?.id === id) return
  void runChatAction(state, 'select', async () => {
    state.activeThread = await api<ChatThreadDetail>(`${state.path}/${id}`)
  })
}

function createThread() {
  if (chatDisabled.value) return
  const state = chat.value
  void runChatAction(state, 'create', async () => {
    const { messages, ...thread } = await api<ChatThreadDetail>(state.path, 'POST', {})
    state.threads = [thread, ...state.threads]
    state.activeThread = { ...thread, messages }
  })
}

function deleteThread() {
  const state = chat.value
  const id = state.activeThread?.id
  if (chatDisabled.value || id == null) return
  void runChatAction(state, 'delete', async () => {
    await api(`${state.path}/${id}`, 'DELETE')
    state.threads = state.threads.filter(thread => thread.id !== id)
    state.activeThread = null
    state.loaded = false
    if (state.canRequest()) await refreshProjectChats(state)
    else state.error = '对话已删除，请重新加载列表。'
  })
}

function ask(preset?: string) {
  const state = chat.value
  const draft = state.draftQuestion
  const question = (preset ?? draft).trim()
  if (!question || chatDisabled.value) return
  const previous = state.activeThread
  const payload: SendChatMessagePayload = {
    thread_id: previous?.id ?? null, question, revision: revision.value,
    ...(!globalFocus.value && {
      target_path: primaryPath.value, target_line: primaryLine.value, target_label: props.focus.title.slice(0, 200),
    }),
  }
  void runChatAction(state, 'send', async () => {
    state.pendingQuestion = payload
    if (!preset) state.draftQuestion = ''
    try {
      const { thread, user_message, assistant_message } = await api<SendChatMessageResponse>(`${state.path}/messages`, 'POST', payload)
      state.activeThread = { ...thread, messages: [...(previous?.messages ?? []), user_message, assistant_message] }
      state.threads = [thread, ...state.threads.filter(item => item.id !== thread.id)]
    } catch (cause) {
      if (!state.draftQuestion) state.draftQuestion = draft || question
      throw cause
    } finally {
      state.pendingQuestion = undefined
    }
    if (state.canRequest()) {
      try { await refreshProjectChats(state, true) }
      catch { state.error = '消息已保存，暂时无法更新对话列表。' }
    }
  })
}

async function saveNote(action: () => Promise<unknown>) {
  if (!props.canManageNotes || savingNote.value) return
  const focus = props.focus
  savingNote.value = true; noteError.value = ''
  try {
    await action()
    emit('notesChanged')
  } catch (err) {
    if (focus === props.focus) noteError.value = err instanceof Error ? err.message : '更新批注失败。'
  } finally {
    savingNote.value = false
  }
}

function submitNote() {
  if (!noteForm.title.trim() || !noteForm.content.trim()) return
  const focus = props.focus
  const fields = { kind: noteForm.kind, title: noteForm.title.trim(), content: noteForm.content.trim() }
  void saveNote(async () => {
    const url = `/projects/${props.projectId}/notes`
    if (editingNoteId.value != null) {
      await api(`${url}/${editingNoteId.value}`, 'PATCH', fields)
    } else await api(url, 'POST', {
      ...fields,
      target_type: focus.targetType === 'pr' ? 'symbol' : focus.targetType,
      target_key: focus.targetKey.slice(0, 300),
      target_label: focus.title.slice(0, 200),
      file_path: primaryPath.value,
      line_number: primaryLine.value,
      task_id: focus.taskId ?? null,
    })
    if (focus === props.focus) setNoteForm(false)
  })
}

function resolveNote(note: MaintenanceNote) {
  void saveNote(() => api(`/projects/${props.projectId}/notes/${note.id}`, 'PATCH', { resolved: !note.resolved }))
}

function deleteNote(note: MaintenanceNote) {
  void saveNote(() => api(`/projects/${props.projectId}/notes/${note.id}`, 'DELETE'))
}

async function openNote(note: MaintenanceNote) {
  if (!note.file_path) return
  const request = ++noteLink
  const focus = props.focus
  let revision = scope.value === 'related' ? focus.revision : 'HEAD'
  if (note.task_id && (scope.value === 'all' || note.task_id !== focus.taskId || focus.targetType === 'pr')) {
    try {
      const detail = await api<AnalysisDetail>(`/projects/${props.projectId}/analyses/${note.task_id}`)
      const oldFile = detail.result?.fileChanges?.some(file =>
        file.status === 'deleted' && file.path === note.file_path || file.oldPath === note.file_path && file.path !== note.file_path)
      revision = oldFile ? detail.base_sha : detail.head_sha
    } catch (err) {
      if (request === noteLink) noteError.value = err instanceof Error ? err.message : '无法定位批注关联的版本。'
      return
    }
  }
  if (request !== noteLink) return
  emit('openAnchor', { path: note.file_path, line: note.line_number || 1, label: note.title }, revision)
}
</script>

<template>
  <aside class="inspector-drawer" aria-label="问答与批注面板">
    <header class="drawer-top">
      <div>
        <h3>{{ focus.title }}</h3>
        <span v-if="focus.subtitle" class="muted">{{ focus.subtitle }}</span>
      </div>
      <button type="button" class="icon-close" aria-label="关闭详情抽屉" @click="emit('close')"><UiIcon name="close" /></button>
    </header>

    <nav class="drawer-tabs pill-group" aria-label="问答与批注页签">
      <button type="button" class="tab-pill" :class="{ active: shownTab === 'chat' }" :aria-pressed="shownTab === 'chat'" @click="chat.tab = 'chat'"><UiIcon name="message" />对话问答</button>
      <button type="button" class="tab-pill" :class="{ active: shownTab === 'notes' }" :aria-pressed="shownTab === 'notes'" @click="chat.tab = 'notes'"><UiIcon name="alert" />问题批注 ({{ shownNotes.length }})</button>
      <button v-if="!globalFocus" type="button" class="tab-pill" :class="{ active: shownTab === 'details' }" :aria-pressed="shownTab === 'details'" @click="chat.tab = 'details'"><UiIcon name="layers" />当前详情</button>
    </nav>

    <div class="drawer-body" :class="{ 'drawer-body-chat': shownTab === 'chat' }">
      <section v-if="shownTab === 'details'" class="drawer-block" aria-label="当前详情">
        <p v-if="focus.howPlain" class="drawer-text">{{ focus.howPlain }}</p>
        <p v-else-if="!focus.anchors.length" class="muted">当前上下文没有更多详情。</p>
        <div v-if="focus.anchors.length" class="row-gap">
          <button v-for="(anchor, index) in focus.anchors" :key="index" type="button" class="code-chip icon-label"
            @click="emit('openAnchor', anchor, focus.revision)">
            <UiIcon name="file-code" :size="13" />{{ anchor.path }}:L{{ anchor.line }}{{ anchor.end && anchor.end !== anchor.line ? `–${anchor.end}` : '' }}
          </button>
        </div>
      </section>

      <section v-else-if="shownTab === 'chat'" class="drawer-chat" aria-label="对话问答">
        <div class="chat-session-bar chat-toolbar">
          <select aria-label="选择对话" :value="chat.activeThread?.id ?? ''" :disabled="chatDisabled || !chat.threads.length" @change="selectThread">
            <option v-if="!chat.activeThread" value="" disabled>{{ chat.threads.length ? '选择对话' : '暂无对话' }}</option>
            <option v-for="thread in chat.threads" :key="thread.id" :value="thread.id">{{ thread.title }}</option>
          </select>
          <button type="button" aria-label="新建对话" :disabled="chatDisabled" @click="createThread"><UiIcon name="plus" />新建</button>
          <button type="button" aria-label="删除对话" :disabled="chatDisabled || !chat.activeThread" @click="deleteThread"><UiIcon name="trash" :size="14" />删除</button>
          <span class="chat-version" :title="revision"><span>当前问答版本 · </span>{{ shortRevision(revision) }}</span>
        </div>
        <p v-if="previousRevision" aria-live="polite" class="chat-version-notice">已从 {{ shortRevision(previousRevision) }} 切换版本，历史消息保留原版本。</p>
        <div v-if="chat.error" class="alert-bar err" role="alert">
          {{ chat.error }}
          <button v-if="!chat.loaded" type="button" class="btn btn-sm" @click="loadProjectChats(chat)"><UiIcon name="refresh" />重试加载</button>
        </div>
        <div ref="messageLog" class="chat-messages" role="log" aria-label="对话记录">
          <p v-if="chat.pending === 'load'" class="muted" role="status">正在加载对话…</p>
          <div v-else-if="chat.loaded && !messages.length && !chat.pendingQuestion" class="chat-welcome">
            <h4>{{ globalFocus ? '想从哪里开始了解这个仓库？' : '想进一步了解这段代码吗？' }}</h4>
            <p class="muted">可以从下面的问题开始，也可以直接提问。</p>
            <div class="prompt-chips">
              <button v-for="prompt in quickPrompts" :key="prompt" type="button" class="chip-btn" :disabled="chatDisabled" @click="ask(prompt)">{{ prompt }}</button>
            </div>
          </div>
          <article v-for="message in messages" :key="message.id" class="chat-message"
            :class="message.role === 'user' ? 'chat-question' : 'qa-answer'" :aria-label="message.role === 'user' ? '你的问题' : '助手回答'">
            <span v-if="message.role === 'user' && message.meta.targetLabel" class="badge badge-blue">{{ message.meta.targetLabel }}</span>
            <small v-if="message.meta.revision && message.meta.revision !== revision" :title="message.meta.revision" class="muted">历史版本 {{ shortRevision(message.meta.revision) }}</small>
            <p v-if="message.role === 'user'">{{ message.content }}</p>
            <div v-else class="chat-markdown" v-html="message.html"></div>
            <ul v-if="message.meta.keyPoints?.length"><li v-for="(point, index) in message.meta.keyPoints" :key="index">{{ point }}</li></ul>
            <div v-if="message.meta.anchors?.length" class="row-gap">
              <button v-for="(anchor, index) in message.meta.anchors" :key="index" type="button" class="code-chip icon-label"
                @click="emit('openAnchor', anchor, message.meta.revision || 'HEAD')"><UiIcon name="file-code" :size="13" />{{ anchor.path }}:L{{ anchor.line }}</button>
            </div>
          </article>
          <template v-if="chat.pendingQuestion">
            <article class="chat-message chat-question" aria-label="你的问题">
              <span v-if="chat.pendingQuestion.target_label" class="badge badge-blue">{{ chat.pendingQuestion.target_label }}</span>
              <small v-if="chat.pendingQuestion.revision && chat.pendingQuestion.revision !== revision" :title="chat.pendingQuestion.revision" class="muted">历史版本 {{ shortRevision(chat.pendingQuestion.revision) }}</small>
              <p>{{ chat.pendingQuestion.question }}</p>
            </article>
            <div class="chat-message qa-thinking" role="status">
              <span aria-hidden="true"><i></i><i></i><i></i></span>正在结合源码思考…
            </div>
          </template>
        </div>
        <form class="chat-composer" @submit.prevent="ask()">
          <div v-if="!globalFocus" class="chat-context">
            <span :title="focus.title">当前上下文：{{ focus.title }}</span>
            <button type="button" @click="emit('clearFocus')"><UiIcon name="close" :size="13" />切回全仓</button>
          </div>
          <div class="chat-input-row">
            <textarea ref="questionInput" v-model="chat.draftQuestion" name="drawerQuestion" aria-label="问题" maxlength="1500" rows="1"
              :placeholder="globalFocus ? '提问整个仓库…' : '提问当前上下文…'" title="Enter 发送，Shift+Enter 换行"
              @compositionstart="composing = true" @compositionend="composing = false" @blur="composing = false"
              @keydown.enter="onEnter"></textarea>
            <button type="submit" class="btn btn-primary chat-send" :disabled="chatDisabled || !chat.draftQuestion.trim()">
              <UiIcon name="send" />发送
            </button>
          </div>
        </form>
      </section>

      <section v-else class="drawer-block" aria-label="问题批注">
        <div class="row-between">
          <h4 class="block-label">批注（{{ shownNotes.length }}）</h4>
          <button v-if="canManageNotes" type="button" class="btn btn-sm" :disabled="savingNote" @click="setNoteForm(!showNoteForm)"><UiIcon :name="showNoteForm ? 'close' : 'plus'" />{{ showNoteForm ? '收起' : '新建批注' }}</button>
        </div>
        <div class="row-between">
          <div class="pill-group" aria-label="批注范围">
            <button type="button" class="tab-pill" :class="{ active: scope === 'related' }" :aria-pressed="scope === 'related'" :disabled="globalFocus" @click="scope = 'related'">当前关联</button>
            <button type="button" class="tab-pill" :class="{ active: scope === 'all' }" :aria-pressed="scope === 'all'" @click="scope = 'all'">全仓批注</button>
          </div>
          <label class="check-inline"><input v-model="onlyOpen" type="checkbox" />仅看未解决</label>
        </div>
        <form v-if="showNoteForm && canManageNotes" class="stack-sm" :aria-label="editingNoteId ? '编辑批注' : '新建批注'" @submit.prevent="submitNote">
          <label>类型<select v-model="noteForm.kind" name="noteKind">
            <option v-for="(label, kind) in kinds" :key="kind" :value="kind">{{ label }}</option>
          </select></label>
          <label>标题<input v-model="noteForm.title" name="noteTitle" required maxlength="200" /></label>
          <label>内容<textarea v-model="noteForm.content" name="noteContent" rows="3" required maxlength="4000"></textarea></label>
          <button type="submit" class="btn btn-primary btn-sm" :disabled="savingNote">保存批注</button>
        </form>
        <p v-if="noteError" class="alert-bar err" role="alert">{{ noteError }}</p>
        <p v-if="!shownNotes.length" class="muted">当前范围没有批注。</p>
        <article v-for="note in shownNotes" :key="note.id" class="drawer-note">
          <div class="row-between">
            <strong>{{ note.title }}</strong>
            <span class="badge" :class="{ 'badge-red': note.kind === 'issue' && !note.resolved }">{{ kinds[note.kind] }}</span>
          </div>
          <p>{{ note.content }}</p>
          <div class="row-gap">
            <small class="muted">{{ note.author_username }} · {{ note.resolved ? '已解决' : '未解决' }}</small>
            <button v-if="note.file_path" class="code-chip icon-label" type="button" @click="openNote(note)"><UiIcon name="file-code" :size="13" />{{ note.file_path }}{{ note.line_number ? `:L${note.line_number}` : '' }}</button>
          </div>
          <div v-if="canManageNotes" class="row-gap">
            <button class="btn btn-sm" type="button" :disabled="savingNote" @click="setNoteForm(true, note)">编辑批注</button>
            <button class="btn btn-sm" type="button" :disabled="savingNote" @click="resolveNote(note)">{{ note.resolved ? '重新打开' : '标记已解决' }}</button>
            <button class="btn btn-sm" type="button" :disabled="savingNote" @click="deleteNote(note)"><UiIcon name="trash" :size="14" />删除</button>
          </div>
        </article>
      </section>
    </div>
  </aside>
</template>
