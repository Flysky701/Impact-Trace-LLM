import type { MaintenanceNote, RepoTopology } from '../src/api'

export const appPath = 'src/api/main.py'
export const workerPath = 'src/services/jobs.py'
export const anchor = { path: appPath, line: 2, label: '请求入口' }
const workerAnchor = { path: workerPath, line: 1, label: '任务执行器' }
const group = { fileCount: 1, lineCount: 20, issueCount: 26 }
export const topology: RepoTopology = {
  repoName: '样例仓库', revision: 'HEAD', commit: 'a'.repeat(40), language: 'python',
  stats: { files: 2, lines: 40, functions: 2, classes: 0, testFiles: 0, parseErrorFiles: 0 },
  l1: {
    nodes: [
      { ...group, id: 'app', title: '接口服务', description: '接收请求', anchors: [anchor], submoduleCount: 1, sourceModules: ['api'] },
      { ...group, id: 'ops', title: '后台任务', description: '处理队列', anchors: [workerAnchor], submoduleCount: 1, sourceModules: ['services'] },
    ],
    edges: [{ from: 'app', to: 'ops', weight: 2 }],
  },
  l2: {
    app: {
      nodes: [{ ...group, id: 'app/routes', title: '请求路由', description: '分发命令', anchors: [anchor], filePaths: [appPath] }],
      edges: [], externalLinks: [],
    },
    ops: {
      nodes: [{ ...group, id: 'ops/jobs', title: '任务执行', description: '执行命令', anchors: [workerAnchor], filePaths: [workerPath] }],
      edges: [], externalLinks: [],
    },
  },
  l3: {
    'app/routes': {
      nodes: [{ id: appPath, path: appPath, title: '入口组件', subtitle: 'main.py', anchors: [anchor], issueCount: 26, lineCount: 20 }],
      edges: [],
      macroFlows: [{
        id: `${appPath}::dispatch`, filePath: appPath, title: '请求分发流程', when: '收到请求后', outcome: '返回处理结果',
        steps: [{ stepNo: 1, what: '解析请求参数', why: '校验输入', howPlain: '检查必填字段', anchors: [anchor] }],
      }],
    },
    'ops/jobs': { nodes: [], edges: [], macroFlows: [] },
  },
  dataGraph: {
    nodes: [
      { id: 'task', title: '任务表', subtitle: 'tasks', fieldCount: 2, fields: [{ name: 'id', type: 'integer', primary: true }, { name: 'owner_id', type: 'integer' }], anchors: [anchor] },
      { id: 'account', title: '账户表', subtitle: 'accounts', fieldCount: 1, fields: [{ name: 'id', type: 'integer', primary: true }], anchors: [workerAnchor] },
    ],
    edges: [{ from: 'task', to: 'account', kind: 'foreignKey', childColumns: ['owner_id'], parentColumns: ['id'] }],
  },
}

export const lineNote: MaintenanceNote = {
  id: 1, project_id: 1, author_id: 1, author_username: 'owner', created_at: 5,
  target_type: 'line', target_key: `${appPath}::2`, target_label: '第 2 行',
  file_path: appPath, line_number: 2, task_id: null, kind: 'issue', title: '校验遗漏', content: '检查空参数', resolved: false,
}

