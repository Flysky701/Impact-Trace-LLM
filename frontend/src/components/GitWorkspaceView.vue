<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { api, type Commit, type CommitDetail, type GitStatus } from '../api'
import UiIcon from './UiIcon.vue'

const props = defineProps<{
  projectId: number
  canWrite: boolean
  canPreview?: boolean
  gitStatus: GitStatus | null
  commits: Commit[]
  totalCommits: number
  offset: number
  initialPane?: 'changes' | 'commits'
}>()

const emit = defineEmits<{
  statusChanged: [status: GitStatus]
  refresh: []
  committed: []
  branchChanged: []
  paginate: [delta: number]
  openSource: [path: string, rev: string]
  reviewRefs: [baseRef: string, headRef: string, title: string]
  previewWorktree: []
  error: [err: unknown]
}>()

const paneMode = ref<'changes' | 'commits'>(props.initialPane || 'changes')
const commitMessage = ref('')
const branchName = ref('')
const creatingBranch = ref(false)
const busy = ref(false)

const selectedFile = ref<{ path: string; staged: boolean } | null>(null)
const fileDiffText = ref('')
const selectedCommit = ref<CommitDetail | null>(null)
let diffRequest = 0
let commitRequest = 0
onBeforeUnmount(() => { diffRequest++; commitRequest++ })

const unstagedAll = computed(() => [
  ...(props.gitStatus?.unstaged || []),
  ...(props.gitStatus?.untracked || []),
])

const changeCount = computed(() =>
  (props.gitStatus?.staged.length || 0) + unstagedAll.value.length
)
const deleted = computed(() => [...unstagedAll.value, ...(props.gitStatus?.staged ?? [])]
  .some(file => file.path === selectedFile.value?.path && file.status === 'deleted'))

async function loadWorktreeDiff(path: string, staged: boolean) {
  const request = ++diffRequest
  selectedFile.value = { path, staged }
  selectedCommit.value = null
  fileDiffText.value = ''
  try {
    const res = await api<{ diff: string }>(
      `/projects/${props.projectId}/git/diff?file=${encodeURIComponent(path)}&staged=${staged}`,
    )
    if (request === diffRequest) fileDiffText.value = res.diff
  } catch (err) {
    if (request === diffRequest) emit('error', err)
  }
}

async function loadCommitDetail(sha: string) {
  const request = ++commitRequest
  selectedCommit.value = null
  selectedFile.value = null
  try {
    const detail = await api<CommitDetail>(`/projects/${props.projectId}/commits/${sha}`)
    if (request === commitRequest) selectedCommit.value = detail
  } catch (err) {
    if (request === commitRequest) emit('error', err)
  }
}

watch(
  [() => props.projectId, () => props.gitStatus, paneMode],
  ([, st, pane]) => {
    if (pane !== 'changes') { diffRequest++; return }
    const files = [
      ...(st?.staged ?? []).map(file => ({ path: file.path, staged: true })),
      ...unstagedAll.value.map(file => ({ path: file.path, staged: false })),
    ]
    const selected = selectedFile.value
    const next = files.find(file => file.path === selected?.path && file.staged === selected.staged)
      ?? files.find(file => file.path === selected?.path) ?? files[0]
    if (next) void loadWorktreeDiff(next.path, next.staged)
    else {
      diffRequest++
      selectedFile.value = null
      fileDiffText.value = ''
    }
  },
  { immediate: true },
)

watch(() => props.commits[0]?.sha, sha => {
  if (sha && paneMode.value === 'commits' && !selectedCommit.value) loadCommitDetail(sha)
}, { immediate: true })

async function createBranch() {
  if (!props.canWrite || busy.value || !branchName.value.trim()) return
  busy.value = true
  try {
    await api(`/projects/${props.projectId}/git/branches`, 'POST', { name: branchName.value.trim() })
    creatingBranch.value = false
    branchName.value = ''
    emit('branchChanged')
  } catch (err) { emit('error', err) }
  finally { busy.value = false }
}

async function stage(files: string[], all = false) {
  if (!props.canWrite || busy.value) return
  busy.value = true
  try {
    emit('statusChanged', await api<GitStatus>(`/projects/${props.projectId}/git/stage`, 'POST', { files, all }))
  } catch (err) { emit('error', err) }
  finally { busy.value = false }
}

async function unstage(files: string[], all = false) {
  if (!props.canWrite || busy.value) return
  busy.value = true
  try {
    emit('statusChanged', await api<GitStatus>(`/projects/${props.projectId}/git/unstage`, 'POST', { files, all }))
  } catch (err) { emit('error', err) }
  finally { busy.value = false }
}

async function submitCommit() {
  if (!props.canWrite || busy.value || !props.gitStatus?.staged.length || !commitMessage.value.trim()) return
  busy.value = true
  try {
    const detail = await api<CommitDetail>(`/projects/${props.projectId}/git/commit`, 'POST', {
      message: commitMessage.value,
    })
    commitMessage.value = ''
    paneMode.value = 'commits'
    selectedCommit.value = detail
    emit('committed')
  } catch (err) { emit('error', err) }
  finally { busy.value = false }
}

function switchPane(mode: 'changes' | 'commits') {
  if (mode === paneMode.value) return
  commitRequest++
  paneMode.value = mode
  if (mode === 'commits' && !selectedCommit.value && props.commits[0]) {
    loadCommitDetail(props.commits[0].sha)
  }
}

function parseDiffLines(raw: string) {
  if (!raw.trim()) return []
  return raw.split('\n').map(line => {
    const kind = line.startsWith('+++') || line.startsWith('---') || line.startsWith('diff --git') || line.startsWith('index ')
      ? 'meta'
      : line.startsWith('@@') ? 'hunk'
      : line.startsWith('+') ? 'add'
      : line.startsWith('-') ? 'del'
      : 'ctx'
    return { kind, text: line }
  })
}

const statusLabel: Record<GitStatus['staged'][number]['status'], string> = {
  added: '新增', modified: '修改', deleted: '删除', renamed: '重命名', untracked: '未跟踪',
}
</script>

<template>
  <div class="git-split">
    <aside class="card git-left">
      <div class="seg-tabs">
        <button type="button" :class="{ active: paneMode === 'changes' }" @click="switchPane('changes')">
          <UiIcon name="diff" />工作区变更 <span class="seg-count">{{ changeCount }}</span>
        </button>
        <button type="button" :class="{ active: paneMode === 'commits' }" @click="switchPane('commits')">
          <UiIcon name="git-commit" />提交记录 <span class="seg-count">{{ totalCommits }}</span>
        </button>
      </div>

      <template v-if="paneMode === 'changes'">
        <div class="branch-tools stack-sm">
          <div class="row-between">
            <div class="row-gap">
              <span class="icon-label"><UiIcon name="git-branch" />当前分支 <strong>{{ gitStatus?.branch || '未知' }}</strong></span>
              <button type="button" class="link-xs" aria-label="刷新工作区" title="刷新工作区" :disabled="busy" @click="emit('refresh')">
                <UiIcon name="refresh" :size="14" />
              </button>
            </div>
            <button v-if="canWrite && gitStatus" type="button" class="link-xs" :disabled="busy" @click="creatingBranch = !creatingBranch">
              <UiIcon :name="creatingBranch ? 'close' : 'plus'" :size="13" />{{ creatingBranch ? '取消' : '新建功能分支' }}
            </button>
          </div>
          <form v-if="canWrite && creatingBranch" @submit.prevent="createBranch">
            <label>新分支名称<input v-model.trim="branchName" name="branchName" maxlength="200" placeholder="feature/account-sync" required /></label>
            <small>从当前提交创建分支，已暂存和未暂存的改动都会保留。</small>
            <button class="btn btn-sm" :disabled="busy || !branchName">创建并切换</button>
          </form>
          <button v-if="(canPreview ?? canWrite) && changeCount" type="button" class="btn btn-primary" @click="emit('previewWorktree')">预览工作区拓扑影响<UiIcon name="arrow-right" /></button>
        </div>
        <form v-if="canWrite" class="git-commit-box" @submit.prevent="submitCommit">
          <textarea
            v-model="commitMessage"
            name="commitMessage"
            aria-label="提交说明"
            rows="2"
            placeholder="输入提交说明…"
          ></textarea>
          <div class="row-between">
            <small class="muted">先暂存文件，提交后可<UiIcon name="git-pull-request" />发起合并请求。</small>
            <button
              type="submit"
              class="btn btn-primary btn-sm"
              :disabled="busy || !commitMessage.trim() || !(gitStatus?.staged.length)"
            >
              提交暂存文件 ({{ gitStatus?.staged.length || 0 }})
            </button>
          </div>
        </form>

        <div class="git-lists">
          <div class="git-group">
            <div class="git-group-head">
              <span>暂存区 ({{ gitStatus?.staged.length || 0 }})</span>
              <button
                v-if="canWrite && gitStatus?.staged.length"
                type="button"
                class="link-xs"
                :disabled="busy"
                @click="unstage([], true)"
              >
                全部取消暂存
              </button>
            </div>
            <div v-for="item in gitStatus?.staged || []" :key="'s-' + item.path" class="git-file-row" :class="{ active: selectedFile?.path === item.path && selectedFile?.staged }">
              <button type="button" class="git-file-btn" @click="loadWorktreeDiff(item.path, true)">
                <span class="st-badge">{{ statusLabel[item.status] }}</span>
                <UiIcon name="file-code" class="icon-file" :size="14" />
                <span class="git-fname" :title="item.path">{{ item.path }}</span>
              </button>
              <button v-if="canWrite" type="button" class="icon-action" title="取消暂存" aria-label="取消暂存" :disabled="busy" @click="unstage([item.path])"><UiIcon name="minus" /></button>
            </div>
          </div>

          <div class="git-group">
            <div class="git-group-head">
              <span>未暂存 ({{ unstagedAll.length }})</span>
              <button
                v-if="canWrite && unstagedAll.length"
                type="button"
                class="link-xs"
                :disabled="busy"
                @click="stage([], true)"
              >
                全部暂存
              </button>
            </div>
            <div v-for="item in unstagedAll" :key="'u-' + item.path" class="git-file-row" :class="{ active: selectedFile?.path === item.path && !selectedFile?.staged }">
              <button type="button" class="git-file-btn" @click="loadWorktreeDiff(item.path, false)">
                <span class="st-badge">{{ statusLabel[item.status] }}</span>
                <UiIcon name="file-code" class="icon-file" :size="14" />
                <span class="git-fname" :title="item.path">{{ item.path }}</span>
              </button>
              <button v-if="canWrite" type="button" class="icon-action" title="暂存文件" aria-label="暂存文件" :disabled="busy" @click="stage([item.path])"><UiIcon name="plus" /></button>
            </div>

            <div v-if="!changeCount" class="empty-box">工作区干净，无未提交改动</div>
          </div>
        </div>
      </template>

      <template v-else>
        <div class="git-lists">
          <button
            v-for="c in commits"
            :key="c.sha"
            type="button"
            class="commit-item"
            :class="{ active: selectedCommit?.sha === c.sha }"
            @click="loadCommitDetail(c.sha)"
          >
            <strong class="commit-item-title">{{ c.subject }}</strong>
            <div class="commit-item-meta">
              <code>{{ c.short_sha }}</code>
              <span>{{ c.author || '' }}</span>
              <span>{{ c.date }}</span>
            </div>
          </button>
        </div>
        <div class="git-pager">
          <button type="button" class="btn btn-sm" :disabled="offset === 0" @click="emit('paginate', -20)"><UiIcon name="arrow-left" :size="14" />上一页</button>
          <span>{{ offset + 1 }}–{{ offset + commits.length }} / {{ totalCommits }}</span>
          <button type="button" class="btn btn-sm" :disabled="offset + commits.length >= totalCommits" @click="emit('paginate', 20)">下一页<UiIcon name="arrow-right" :size="14" /></button>
        </div>
      </template>
    </aside>

    <section class="card git-right">
      <template v-if="paneMode === 'changes' && selectedFile">
        <div class="code-box-head">
          <div class="row-gap">
            <span class="badge">
              <UiIcon name="diff" :size="14" />{{ selectedFile.staged ? '暂存区差异' : '工作区差异' }}
            </span>
            <code class="mono-path">{{ selectedFile.path }}</code>
          </div>
          <button v-if="!deleted" type="button" class="btn btn-sm" @click="emit('openSource', selectedFile.path, 'WORKTREE')">
            <UiIcon name="file-code" />打开工作区文件
          </button>
        </div>
        <div v-if="!fileDiffText" class="empty-box">无行级文本差异</div>
        <div v-else class="diff-scroll">
          <div v-for="(ln, idx) in parseDiffLines(fileDiffText)" :key="idx" class="diff-line" :class="ln.kind">{{ ln.text }}</div>
        </div>
      </template>

      <template v-else-if="paneMode === 'commits' && selectedCommit">
        <div class="commit-detail-head">
          <div class="row-between">
            <h3>{{ selectedCommit.subject }}</h3>
            <button
              v-if="selectedCommit.parents.length && (canPreview ?? canWrite)"
              type="button"
              class="btn btn-primary btn-sm"
              @click="emit('reviewRefs', selectedCommit.parents[0], selectedCommit.sha, selectedCommit.subject)"
            >
              <UiIcon name="git-pull-request" />发起合并请求
            </button>
          </div>
          <p v-if="selectedCommit.body" class="commit-body">{{ selectedCommit.body }}</p>
          <div class="commit-meta-bar">
            <span><strong>{{ selectedCommit.author }}</strong> 提交于 {{ selectedCommit.date }}</span>
            <code class="sha-chip">{{ selectedCommit.short_sha }}</code>
            <span>
              {{ selectedCommit.stats.files }} 个文件 ·
              <em class="plus">+{{ selectedCommit.stats.additions }}</em>
              <em class="minus"> -{{ selectedCommit.stats.deletions }}</em>
            </span>
          </div>
        </div>

        <div class="commit-files-scroll">
          <details v-for="f in selectedCommit.files" :key="f.path" class="commit-file-block" open>
            <summary>
              <div class="row-gap">
                <UiIcon name="chevron-right" class="file-chevron" />
                <span class="st-badge">{{ statusLabel[f.status] }}</span>
                <code>{{ f.path }}</code>
              </div>
              <div class="row-gap">
                <em class="plus">+{{ f.additions }}</em>
                <em class="minus">-{{ f.deletions }}</em>
                <button type="button" class="btn btn-sm" @click.stop="emit('openSource', f.path, f.status === 'deleted' ? selectedCommit.parents[0] : selectedCommit.sha)"><UiIcon name="file-code" />源码</button>
              </div>
            </summary>
            <div v-if="f.diff" class="diff-scroll compact">
              <div v-for="(ln, idx) in parseDiffLines(f.diff)" :key="idx" class="diff-line" :class="ln.kind">{{ ln.text }}</div>
            </div>
          </details>
        </div>
      </template>

      <div v-else class="empty-box large">
        {{ paneMode === 'changes' ? '选择左侧变更文件查看差异' : '选择左侧提交记录查看详情与差异' }}
      </div>
    </section>
  </div>
</template>

<style scoped>
.branch-tools { padding: 12px 14px; border-bottom: 1px solid var(--border-soft); }
.commit-file-block[open] .file-chevron { transform: rotate(90deg); }
.branch-tools strong { font-family: var(--mono); overflow-wrap: anywhere; }
.branch-tools form { display: grid; justify-items: start; gap: 8px; margin-top: 12px; }
.branch-tools label { width: 100%; }
.branch-tools small { color: var(--muted); }
</style>
