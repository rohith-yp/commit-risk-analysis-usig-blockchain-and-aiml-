import type {
  AnalysisRunDetail,
  AnalysisRunSummary,
  CommitDetailResponse,
  FileHotspot,
  HealthResponse,
  RepoAnalysisResponse,
  RepoValidationResponse,
} from '../types/api';

const BASE_URL_KEY = 'jit_intel_api_base_url';
const API_KEY_SESSION_KEY = 'jit_intel_api_key';

export function getApiBaseUrl(): string {
  const saved = localStorage.getItem(BASE_URL_KEY);
  if (saved && saved.trim()) return saved.trim().replace(/\/+$/, '');
  const envUrl = import.meta.env.VITE_API_BASE_URL as string | undefined;
  if (envUrl && envUrl.trim()) return envUrl.trim().replace(/\/+$/, '');
  // On Render / production (served by FastAPI on the same origin), use relative paths.
  // On local Vite dev server (port 5173), target local FastAPI on port 8000.
  if (typeof window !== 'undefined' && window.location.port !== '5173') {
    return window.location.origin.replace(/\/+$/, '');
  }
  return 'http://127.0.0.1:8000';
}

export function setApiBaseUrl(url: string): void {
  localStorage.setItem(BASE_URL_KEY, url.trim().replace(/\/+$/, ''));
}

export function getApiKey(): string {
  return sessionStorage.getItem(API_KEY_SESSION_KEY) || '';
}

export function setApiKey(key: string): void {
  if (key.trim()) {
    sessionStorage.setItem(API_KEY_SESSION_KEY, key.trim());
  } else {
    sessionStorage.removeItem(API_KEY_SESSION_KEY);
  }
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...((init?.headers as Record<string, string>) || {}),
  };
  const key = getApiKey();
  if (key) headers['X-API-Key'] = key;

  let res: Response;
  try {
    res = await fetch(`${getApiBaseUrl()}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, `Cannot reach backend at ${getApiBaseUrl()}. Make sure FastAPI is running.`);
  }

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body?.detail === 'string') detail = body.detail;
    } catch {
      // keep generic detail
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => request<HealthResponse>('/health'),
  validateRepo: (path: string) =>
    request<RepoValidationResponse>('/api/repositories/validate', {
      method: 'POST',
      body: JSON.stringify({ path }),
    }),
  cloneRepo: (url: string, update_if_exists = false, depth: number | null = 500) =>
    request<{ url: string; local_path: string; name: string; already_existed: boolean; updated: boolean; clone_depth?: number | null }>(
      '/api/repositories/clone',
      {
        method: 'POST',
        body: JSON.stringify({ url, update_if_exists, depth }),
      },
    ),
  clonedRepos: () =>
    request<Array<{ name: string; local_path: string; current_branch: string | null }>>(
      '/api/repositories/cloned',
    ),
  analyzeRepo: (params: { path: string; branch?: string; max_commits?: number; refresh?: boolean }) =>
    request<RepoAnalysisResponse>('/api/repositories/analyze', {
      method: 'POST',
      body: JSON.stringify(params),
    }),
  commitDetail: (sha: string, path: string, branch?: string) => {
    const q = new URLSearchParams({ path });
    if (branch) q.set('branch', branch);
    return request<CommitDetailResponse>(`/api/commits/${encodeURIComponent(sha)}?${q.toString()}`);
  },
  hotspots: (path: string, branch?: string, maxCommits = 200) => {
    const q = new URLSearchParams({ path, max_commits: String(maxCommits) });
    if (branch) q.set('branch', branch);
    return request<{ hotspots: FileHotspot[]; commits_considered: number }>(
      `/api/files/hotspots?${q.toString()}`,
    );
  },
  historyRuns: (limit = 50) => request<AnalysisRunSummary[]>(`/api/history/runs?limit=${limit}`),
  historyRunDetail: (analysisId: string) =>
    request<AnalysisRunDetail>(`/api/history/runs/${encodeURIComponent(analysisId)}`),
  deleteRun: (analysisId: string) =>
    request<{ deleted: boolean; analysis_id: string }>(
      `/api/history/runs/${encodeURIComponent(analysisId)}`,
      { method: 'DELETE' },
    ),
  downloadAuditPdf: async (path: string, branch?: string, maxCommits = 100): Promise<{ blob: Blob; filename: string }> => {
    const q = new URLSearchParams({ path, max_commits: String(maxCommits) });
    if (branch) q.set('branch', branch);
    const headers: Record<string, string> = {};
    const key = getApiKey();
    if (key) headers['X-API-Key'] = key;
    const res = await fetch(`${getApiBaseUrl()}/api/reports/audit-pdf?${q.toString()}`, { headers });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const body = await res.json();
        if (typeof body?.detail === 'string') detail = body.detail;
      } catch {
        // ignore
      }
      throw new ApiError(res.status, detail);
    }
    const cd = res.headers.get('content-disposition') || '';
    const match = cd.match(/filename="?([^";]+)"?/i);
    const filename = match ? match[1] : 'commithub-audit-report.pdf';
    return { blob: await res.blob(), filename };
  },
  rawGet: <T,>(path: string) => request<T>(path),
  rawPost: <T,>(path: string, body: unknown) =>
    request<T>(path, { method: 'POST', body: JSON.stringify(body) }),
};
