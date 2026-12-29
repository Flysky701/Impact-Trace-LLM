import type { FlowGraphDiff, FlowGraphNode, FlowGraphEdge, FlowGraphSide } from './components/FlowDiffCanvas.vue'
import type { ChecksPayload, CoverageEvaluation, CoverageReportItem, ExistingTestItem, UncoveredChangedFile } from './components/ChecksView.vue'

export type { FlowGraphDiff, FlowGraphNode, FlowGraphEdge, FlowGraphSide }
export type { ChecksPayload, CoverageEvaluation, CoverageReportItem, ExistingTestItem, UncoveredChangedFile }

export interface User { id: number; username: string; role: 'admin' | 'user' | 'developer' | 'reviewer' }

export type ProjectMemberAccess = 'maintainer' | 'collaborator' | 'viewer'

export interface Project {
  id: number; name: string; description: string; repository_path: string;
  owner_id: number; reviewer_id: number | null; created_at: number;
  my_access?: ProjectMemberAccess | null; member_count?: number;
}

export type ProjectMemberItem = User & { access_level: ProjectMemberAccess; is_owner: boolean }
export type AdminUserItem = User & {
  memberships: { project_id: number; project_name: string; access_level: ProjectMemberAccess }[]
}
export interface AppConfig { repository_roots: string[]; can_create_projects: boolean; mode?: 'local' | 'server' }
export interface AiStatus { configured: boolean; model: string; can_configure?: boolean }

export interface ProjectSetup {
  enabled: boolean
  developers: User[]
  reviewers: User[]
  repository_roots: string[]
  projects: Project[]
}

export interface BranchRef {
  name: string; sha: string; short_sha: string; date: string; subject: string; current: boolean;
}

export interface TagRef {
  name: string; short_sha: string; date: string;
}

export interface RepoRefs {
  current_branch: string; head_sha: string; branches: BranchRef[]; tags: TagRef[];
  remote_branches?: BranchRef[]; has_origin?: boolean;
}

export interface Commit {
  sha: string; short_sha: string; author?: string; date: string; subject: string;
}

export interface History { revision: string; total: number; commits: Commit[] }
export interface Tree { revision: string; files: { path: string; oid: string }[]; truncated: boolean }
export interface Source { revision: string; path: string; content: string }

export interface FileChange {
  path: string; status: 'added' | 'modified' | 'deleted' | 'renamed' | 'untracked';
  additions: number; deletions: number; diff: string;
  oldPath?: string; diffTruncated?: boolean; changedHeadLines?: number[]; binary?: boolean;
}

export interface CommitDetail {
  sha: string; short_sha: string; author: string; email: string; date: string;
  parents: string[]; subject: string; body: string;
  files: FileChange[];
  stats: { files: number; additions: number; deletions: number };
}

export interface GitStatusEntry {
  path: string; status: 'added' | 'modified' | 'deleted' | 'renamed' | 'untracked';
}

export interface GitStatus {
  branch: string; head_sha: string; clean: boolean;
  staged: GitStatusEntry[]; unstaged: GitStatusEntry[]; untracked: GitStatusEntry[];
}

export interface Anchor {
  path: string; line: number; end?: number; label: string; revision?: 'base' | 'head';
}

export interface TopoEdge {
  from: string; to: string; weight: number;
  evidence?: Record<string, number>; kind?: string; childColumns?: string[]; parentColumns?: string[];
  anchors?: Anchor[]; onDelete?: string; onUpdate?: string;
}

export interface TopoL1Node {
  id: string; title: string; description: string; fileCount: number; lineCount: number;
  anchors: Anchor[]; issueCount: number; submoduleCount: number; sourceModules: string[];
}

export interface TopoL2Node {
  id: string; title: string; description: string; fileCount: number; lineCount: number;
  anchors: Anchor[]; issueCount: number; filePaths: string[];
}

export interface TopoL3Node {
  id: string; path: string; title: string; subtitle: string; lineCount: number;
  anchors: Anchor[]; issueCount: number;
}

export interface MacroFlow {
  id: string; filePath: string; title: string; when: string; outcome: string;
  steps: { stepNo: number; what: string; why?: string; howPlain?: string; anchors: Anchor[] }[];
}

export interface DataEntityNode {
  id: string; title: string; subtitle: string; fieldCount: number;
  fields: { name: string; type: string; primary?: boolean; line?: number }[]; anchors: Anchor[];
}

// The topology builder emits foreign keys without a weight.
export type DataGraphEdge = TopoEdge | (Omit<TopoEdge, 'weight'> & { kind: 'foreignKey'; weight?: never })

export interface RepoTopology {
  repoName: string; language: string; revision: string; commit: string; stats: RepoOverview['stats'];
  l1: { nodes: TopoL1Node[]; edges: TopoEdge[]; semanticEdges?: TopoEdge[] };
  l2: Record<string, { nodes: TopoL2Node[]; edges: TopoEdge[]; semanticEdges?: TopoEdge[]; externalLinks: TopoEdge[] }>;
  l3: Record<string, { nodes: TopoL3Node[]; edges: TopoEdge[]; semanticEdges?: TopoEdge[]; macroFlows: MacroFlow[] }>;
  dataGraph: { nodes: DataEntityNode[]; edges: DataGraphEdge[]; semanticEdges?: DataGraphEdge[] };
}

export interface ImpactTopology {
  changedL1: string[]; affectedL1: string[]; changedL2: string[]; affectedL2: string[]; changedFiles: string[];
}

export interface RoleBlock {
  id: string; title: string; subtitle: string; plainHow: string;
  fileCount: number; lineCount: number; anchors: Anchor[];
}

export interface RoleFlow {
  from: string; to: string; action: string; detail: string;
}

export interface FlowStep {
  stepNo: number; what: string; why: string; howPlain: string;
  moduleId: string; anchors: Anchor[];
  changeTag?: 'unchanged' | 'modified' | 'added' | 'deleted';
}

export interface Storyline {
  id: string; title: string; when: string; outcome: string; steps: FlowStep[];
}

export interface DataCard {
  id: string; plainName: string; rawName: string; purpose: string;
  fieldCount: number; relations: string[]; anchors: Anchor[];
}

export interface Hotspot {
  id: string; title: string; whyHard: string; splitIdea: string;
  severity: 'high' | 'medium' | 'low'; metrics: string; moduleId: string; anchors: Anchor[];
}

export interface RepoOverview {
  repoName: string; revision: string; commit: string; language: string;
  sourceMode: 'heuristic' | 'llm'; modelName: string;
  headline: string; narrative: string;
  roles: RoleBlock[]; roleFlows: RoleFlow[]; storylines: Storyline[];
  dataCards: DataCard[]; hotspots: Hotspot[];
  stats: {
    files: number; lines: number; functions: number; classes: number;
    testFiles: number; parseErrorFiles: number;
  };
}

export interface LlmPreset {
  id: string; label: string; provider: string; base_url: string; model: string;
}

export interface LlmSettings {
  provider: string; base_url: string; model: string;
  lifetime_limit_usd?: number | null;
  configured: boolean; masked_key: string; presets: LlmPreset[];
}

export interface FlowComparison {
  id: string; plainTitle: string; symbolName: string; moduleId: string;
  status: 'modified' | 'added' | 'deleted'; path: string;
  beforeSteps: FlowStep[]; afterSteps: FlowStep[];
  flowGraph?: FlowGraphDiff;
}

export interface ImpactItem {
  id: string; plainName: string; symbolName: string; moduleId: string;
  distance: number; alsoChanged: boolean; chain: string; reason: string;
  anchor: Anchor;
}

export interface ReviewRecord {
  id: number; task_id: number; author_id: number; author_username: string;
  verdict: 'approved' | 'attention' | 'needs_work';
  comment: string;
  test_status: 'not_run' | 'passed' | 'failed' | 'blocked';
  test_notes: string; created_at: number;
}

export interface LlmMeta {
  model?: string; promptVersion?: string; latencyMs?: number; usage?: Record<string, unknown>;
  llmError?: string; droppedAnchorsCount?: number;
}

export interface AnalysisDiagnostics {
  changedFileCount: number; changedFlowCount: number; impactCount: number; parseErrorFiles: number;
  parseErrorFilePaths?: string[];
  skippedFiles?: { path: string; reason: string }[];
  unresolvedCallCount?: number;
  unresolvedCalls?: ChecksPayload['diagnostics']['unresolvedCalls'];
  truncated?: boolean; truncationReason?: string;
}

export interface AnalysisSummary {
  id: number; project_id: number; created_by: number;
  task_type: 'commit_compare' | 'ai_change' | 'pull_request';
  title: string; user_prompt: string;
  base_ref: string; head_ref: string; base_sha: string; head_sha: string;
  base_tip_sha?: string;
  parent_task_id?: number | null;
  status: 'completed' | 'partial' | 'failed';
  error_message?: string;
  raw_log_source?: string;
  missing_stages?: string | string[];
  llm_meta?: LlmMeta;
  llm_status: 'not_requested' | 'not_configured' | 'generated' | 'failed';
  headline: string;
  diagnostics: AnalysisDiagnostics;
  review_count: number;
  latest_verdict: 'approved' | 'attention' | 'needs_work' | null;
  created_at: number;
}

export interface AnalysisResult {
  baseSha: string; headSha: string; headCommit: string; language: string;
  plainSummary: {
    mode: string; model: string; headline: string; beforeVsAfter: string;
    riskPoints: { title: string; detail: string; anchors: Anchor[] }[];
    testSuggestions: string[];
    llmError?: string;
  };
  flowComparisons: FlowComparison[];
  impactRadius: ImpactItem[];
  impactTopology?: ImpactTopology;
  architectureImpact?: { changedModules: string[]; affectedModules: string[] }
    | { moduleId: string; title: string; files: string[]; callers: ImpactItem[] }[];
  fileChanges: FileChange[];
  diagnostics: AnalysisDiagnostics;
  rawLogMeta?: { source?: string; missingStages?: string | string[] };
  existingTests?: ExistingTestItem[];
}

export type AnalysisDetail = AnalysisSummary & { raw_log: string; reviews: ReviewRecord[] } & (
  | { status: 'completed' | 'partial'; result: AnalysisResult }
  | { status: 'failed'; result?: Partial<AnalysisResult> | null }
)

export interface MaintenanceNote {
  id: number; project_id: number; author_id: number; author_username: string;
  target_type: 'module' | 'submodule' | 'file' | 'line' | 'flow' | 'symbol' | 'pr';
  target_key: string; target_label: string;
  kind: 'issue' | 'pitfall' | 'refactor' | 'note';
  title: string; content: string; resolved: boolean; created_at: number;
  file_path?: string | null; line_number?: number | null; task_id?: number | null;
}

export interface AskResponse {
  mode: 'heuristic' | 'llm'; model: string;
  answer: string; keyPoints: string[]; anchors: Anchor[];
}

export interface ChatThreadSummary {
  id: number; project_id: number; title: string;
  created_at: number; updated_at: number; message_count: number;
}

export interface ChatMessageMeta {
  keyPoints?: string[]; anchors?: Anchor[]; mode?: string; model?: string;
  targetLabel?: string; targetPath?: string; targetLine?: number; revision?: string;
}

export interface ChatMessageItem {
  id: number; thread_id: number; role: 'user' | 'assistant'; content: string;
  meta: ChatMessageMeta; created_at: number;
}

export interface ChatThreadDetail extends ChatThreadSummary { messages: ChatMessageItem[] }

export interface ProjectChatsResponse {
  threads: ChatThreadSummary[]; active_thread: ChatThreadDetail | null;
}

export interface SendChatMessagePayload {
  thread_id?: number | null; question: string; revision?: string;
  target_path?: string; target_line?: number; target_label?: string;
}

export interface SendChatMessageResponse {
  thread: ChatThreadSummary; user_message: ChatMessageItem; assistant_message: ChatMessageItem;
}

export interface DrawerFocus {
  title: string;
  subtitle: string;
  howPlain: string;
  targetType: MaintenanceNote['target_type'];
  targetKey: string;
  revision: string;
  anchors: Anchor[];
  filePath?: string | null;
  lineNumber?: number | null;
  taskId?: number | null;
  repositoryWide?: boolean;
  relatedNoteIds?: number[];
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

let unauthorizedHandler: (() => void) | null = null

export function setUnauthorizedHandler(handler: (() => void) | null) {
  unauthorizedHandler = handler
}

function errorMessage(detail: unknown) {
  if (typeof detail === 'string' && detail) return detail
  if (Array.isArray(detail)) {
    const messages = detail.filter(item => typeof item?.msg === 'string').map(item => {
      const field = Array.isArray(item.loc) ? item.loc.filter((part: string) => !['body', 'query', 'path'].includes(part)).join('.') : ''
      let reason = item.msg
      if (item.type === 'missing' || item.msg === 'Field required') reason = '必填项未填写'
      else if (item.type === 'string_too_short' && item.ctx?.min_length) reason = `请至少输入 ${item.ctx.min_length} 个字符`
      else if (item.type === 'string_too_long' && item.ctx?.max_length) reason = `最多可输入 ${item.ctx.max_length} 个字符`
      else if (item.type === 'int_parsing') reason = '请输入整数'
      return [field, reason].filter(Boolean).join('：')
    })
    if (messages.length) return '输入校验失败。' + messages.join('；')
  }
  return '请求未完成，请检查输入后重试。'
}

async function apiResponse(path: string, method = 'GET', body?: unknown): Promise<Response> {
  let response: Response
  try {
    response = await fetch('/api' + path, {
      method, credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'ImpactTrace' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch { throw new ApiError(0, '无法连接服务，请检查后端是否正在运行。') }
  if (!response.ok) {
    if (response.status === 401 && path.split('?')[0] !== '/auth/login') unauthorizedHandler?.()
    const data = await response.json().catch(() => ({}))
    throw new ApiError(response.status, errorMessage(data?.detail))
  }
  return response
}

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await apiResponse(path, method, body)
  return response.status === 204 ? undefined as T : response.json()
}

export async function readPdf(path: string): Promise<Blob> {
  const response = await apiResponse(path)
  if (response.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !== 'application/pdf') {
    throw new ApiError(response.status, '服务未返回 PDF 文档。')
  }
  return response.blob()
}

function downloadName(disposition: string) {
  const encoded = /(?:^|;)\s*filename\*\s*=\s*"?UTF-8'[^']*'([^";]+)/i.exec(disposition)
  if (encoded) {
    try { return decodeURIComponent(encoded[1].trim()) } catch { /* try the plain filename */ }
  }
  const plain = /(?:^|;)\s*filename\s*=\s*(?:"([^"]+)"|([^;]+))/i.exec(disposition)
  return (plain?.[1] || plain?.[2])?.trim()
}

export async function downloadBlob(path: string, fallbackFilename = 'download'): Promise<void> {
  const response = await apiResponse(path)
  const link = document.createElement('a')
  link.download = downloadName(response.headers.get('Content-Disposition') ?? '') || fallbackFilename
  link.href = URL.createObjectURL(await response.blob())
  try {
    document.body.append(link)
    link.click()
  } finally {
    link.remove()
    URL.revokeObjectURL(link.href)
  }
}

export function exportAnalysis(projectId: number, taskId: number, format: 'markdown' | 'json'): Promise<void> {
  return downloadBlob(`/projects/${projectId}/analyses/${taskId}/export?format=${format}`,
    `analysis-${taskId}.${format === 'markdown' ? 'md' : 'json'}`)
}
