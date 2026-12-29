<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { api, type AdminUserItem, type Project, type ProjectMemberAccess, type ProjectMemberItem, type User } from '../api'
import UiIcon from './UiIcon.vue'

const props = defineProps<{ projects: Project[]; projectId?: number; isAdmin: boolean }>()
const emit = defineEmits<{ close: []; updated: [user?: User] }>()
const accessLabels: Record<ProjectMemberAccess, string> = { maintainer: '可维护', collaborator: '可协作', viewer: '仅浏览' }
const roleLabels: Record<User['role'], string> = { admin: '系统管理员', user: '普通用户', developer: '开发者', reviewer: '审核者' }
const managed = computed(() => props.projects.filter(project => props.isAdmin || project.my_access === 'maintainer'))
const projectId = ref<number>()
const page = ref<'members' | 'users'>(props.projectId || !props.isAdmin ? 'members' : 'users')
const members = ref<ProjectMemberItem[]>([])
const assignable = ref<User[]>([])
const users = ref<AdminUserItem[]>([])
const available = computed(() => assignable.value.filter(user => !members.value.some(member => member.id === user.id)))
const assignment = reactive({ user_id: 0, access_level: 'collaborator' as ProjectMemberAccess })
const newUser = reactive({ username: '', password: '', role: 'user' as 'user' | 'admin' })
const editing = ref<number | null>(null)
const change = reactive({ role: '' as '' | User['role'], password: '' })
const loading = ref(false)
const saving = ref(false)
const error = ref('')
let request = 0
onBeforeUnmount(() => { request++ })

watch([managed, () => props.projectId], ([projects, current], previous) => {
  if (previous?.[1] === current && projects.some(project => project.id === projectId.value)) return
  projectId.value = projects.find(project => project.id === current)?.id ?? projects[0]?.id
}, { immediate: true })

async function load() {
  const token = ++request
  loading.value = true
  error.value = ''
  const id = projectId.value
  try {
    if (page.value === 'users' && props.isAdmin) {
      const result = await api<{ users: AdminUserItem[] }>('/admin/users')
      if (token === request) users.value = result.users
    } else if (page.value === 'members' && id !== undefined) {
      const [current, candidates] = await Promise.all([
        api<ProjectMemberItem[]>(`/projects/${id}/members`),
        api<User[]>(`/users/assignable?project_id=${id}`),
      ])
      if (token === request) { members.value = current; assignable.value = candidates }
    }
  } catch (cause) {
    if (token === request) error.value = cause instanceof Error ? cause.message : '读取权限信息失败。'
  } finally {
    if (token === request) loading.value = false
  }
}

watch([page, projectId, () => props.isAdmin], () => {
  members.value = []; assignable.value = []; users.value = []
  assignment.user_id = 0
  editing.value = null
  change.password = ''
  newUser.password = ''
  void load()
}, { immediate: true })

async function save(action: () => Promise<User | void>) {
  if (saving.value || loading.value) return
  const token = request
  saving.value = true
  error.value = ''
  try {
    const updated = await action()
    if (token !== request) return
    emit('updated', updated || undefined)
    await load()
  } catch (cause) {
    if (token === request) error.value = cause instanceof Error ? cause.message : '保存权限失败。'
  } finally {
    saving.value = false
  }
}

function setMember(userId: number, access: ProjectMemberAccess) {
  if (!projectId.value || !userId || members.value.some(member => member.id === userId && member.is_owner)) return
  void save(async () => {
    await api<ProjectMemberItem>(`/projects/${projectId.value}/members`, 'PUT', { user_id: userId, access_level: access })
    assignment.user_id = 0
  })
}

function changeMember(member: ProjectMemberItem, event: Event) {
  const select = event.target as HTMLSelectElement
  const access = select.value as ProjectMemberAccess
  select.value = member.access_level
  setMember(member.id, access)
}

function removeMember(member: ProjectMemberItem) {
  if (!projectId.value || member.is_owner) return
  void save(() => api<void>(`/projects/${projectId.value}/members/${member.id}`, 'DELETE'))
}

function createUser() {
  if (!props.isAdmin || !newUser.username.trim() || newUser.password.length < 6) return
  void save(async () => {
    const created = await api<User>('/admin/users', 'POST', { ...newUser, username: newUser.username.trim() })
    Object.assign(newUser, { username: '', password: '', role: 'user' })
    return created
  })
}

function editUser(user: AdminUserItem) {
  editing.value = user.id
  Object.assign(change, { role: '', password: '' })
}

function updateUser(user: AdminUserItem) {
  if (!props.isAdmin || (!change.role && !change.password) || (change.password && change.password.length < 6)) return
  void save(async () => {
    const updated = await api<User>(`/admin/users/${user.id}`, 'PATCH', {
      ...(change.role ? { role: change.role } : {}),
      ...(change.password ? { password: change.password } : {}),
    })
    editing.value = null
    change.password = ''
    return updated
  })
}
</script>

<template>
  <div class="modal-mask" role="dialog" aria-modal="true" aria-label="成员与权限" @click.self="emit('close')" @keydown.esc="emit('close')">
    <section class="card access-panel">
      <header class="card-head row-between">
        <h2 class="card-title icon-label"><UiIcon name="users" :size="17" />{{ isAdmin ? '成员与权限' : '仓库成员' }}</h2>
        <button type="button" class="icon-close" aria-label="关闭成员与权限" @click="emit('close')"><UiIcon name="close" /></button>
      </header>
      <div class="pad-md stack-md access-body">
        <nav class="pill-group" aria-label="权限管理范围">
          <button type="button" class="tab-pill" :class="{ active: page === 'members' }" :aria-pressed="page === 'members'" :disabled="saving" @click="page = 'members'">仓库成员权限</button>
          <button v-if="isAdmin" type="button" class="tab-pill" :class="{ active: page === 'users' }" :aria-pressed="page === 'users'" :disabled="saving" @click="page = 'users'">全局用户管理</button>
        </nav>
        <p v-if="error" class="alert-bar err" role="alert">{{ error }}</p>
        <p v-if="loading" class="muted" role="status">正在读取权限信息…</p>

        <template v-if="page === 'members'">
          <label v-if="managed.length">仓库
            <select v-model="projectId" name="accessProject" :disabled="saving">
              <option v-for="project in managed" :key="project.id" :value="project.id">{{ project.name }}</option>
            </select>
          </label>
          <p v-else class="empty-box">暂无可管理的仓库。</p>
          <template v-if="projectId && !loading">
            <ul class="access-list">
              <li v-for="member in members" :key="member.id" class="row-between">
                <strong>{{ member.username }}</strong>
                <span v-if="member.is_owner" class="badge">所有者 · 可维护</span>
                <div v-else class="row-gap">
                  <select :value="member.access_level" :aria-label="`${member.username} 的仓库权限`" :disabled="saving" @change="changeMember(member, $event)">
                    <option v-for="(label, access) in accessLabels" :key="access" :value="access">{{ label }}</option>
                  </select>
                  <button class="btn btn-sm" type="button" :disabled="saving" :aria-label="`移除 ${member.username}`" @click="removeMember(member)"><UiIcon name="trash" :size="14" />移除</button>
                </div>
              </li>
            </ul>
            <form class="access-form" aria-label="添加仓库成员" @submit.prevent="setMember(assignment.user_id, assignment.access_level)">
              <label>账号
                <select v-model="assignment.user_id" name="memberUser" :disabled="saving">
                  <option :value="0" disabled>选择账号</option>
                  <option v-for="user in available" :key="user.id" :value="user.id">{{ user.username }}</option>
                </select>
              </label>
              <label>仓库权限
                <select v-model="assignment.access_level" name="memberAccess" :disabled="saving">
                  <option v-for="(label, access) in accessLabels" :key="access" :value="access">{{ label }}</option>
                </select>
              </label>
              <button class="btn btn-primary" type="submit" :disabled="!assignment.user_id || saving"><UiIcon name="plus" />添加成员</button>
            </form>
          </template>
        </template>

        <template v-else-if="isAdmin && !loading">
          <ul class="access-list">
            <li v-for="user in users" :key="user.id" class="stack-sm">
              <div class="row-between">
                <div class="row-gap"><strong>{{ user.username }}</strong><span class="badge">{{ roleLabels[user.role] }}</span></div>
                <button class="btn btn-sm" type="button" :disabled="saving" :aria-label="`编辑 ${user.username}`" @click="editUser(user)">编辑</button>
              </div>
              <div v-if="user.memberships.length" class="row-gap">
                <span v-for="membership in user.memberships" :key="membership.project_id" class="badge badge-blue">
                  {{ membership.project_name }} · {{ accessLabels[membership.access_level] }}
                </span>
              </div>
              <form v-if="editing === user.id" class="access-form" aria-label="编辑用户" @submit.prevent="updateUser(user)">
                <label>全局身份
                  <select v-model="change.role" name="editUserRole" :disabled="saving">
                    <option value="">保留当前身份</option>
                    <option v-for="(label, role) in roleLabels" :key="role" :value="role">{{ label }}</option>
                  </select>
                </label>
                <label>重置密码
                  <input v-model="change.password" name="resetPassword" type="password" minlength="6" maxlength="256" autocomplete="new-password" :disabled="saving" placeholder="留空保留当前密码" />
                </label>
                <button class="btn btn-primary" type="submit" :disabled="saving || (!change.role && !change.password)">保存修改</button>
                <button class="btn" type="button" :disabled="saving" @click="editing = null; change.password = ''"><UiIcon name="close" />取消</button>
              </form>
            </li>
          </ul>
          <form class="access-form" aria-label="新建用户" @submit.prevent="createUser">
            <label>账号<input v-model.trim="newUser.username" name="newUsername" required maxlength="80" :disabled="saving" /></label>
            <label>密码<input v-model="newUser.password" name="newPassword" type="password" required minlength="6" maxlength="256" autocomplete="new-password" :disabled="saving" /></label>
            <label>身份
              <select v-model="newUser.role" name="newUserRole" :disabled="saving">
                <option value="user">普通用户</option>
                <option value="admin">系统管理员</option>
              </select>
            </label>
            <button class="btn btn-primary" type="submit" :disabled="saving"><UiIcon name="plus" />新建用户</button>
          </form>
        </template>
      </div>
    </section>
  </div>
</template>

<style scoped>
.access-panel { width: min(740px, 96vw); max-height: 90dvh; display: flex; flex-direction: column; }
.access-body { overflow: auto; }
.access-list { margin: 0; padding: 0; list-style: none; }
.access-list li { border-bottom: 1px solid var(--border-soft); padding: 10px 0; }
.access-form { display: flex; align-items: flex-end; gap: 8px; flex-wrap: wrap; }
.access-form label { flex: 1 1 120px; }
</style>
