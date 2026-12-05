import type {
  AnalysisOptions,
  AppSettings,
  CurrentDocuments,
  DocumentAnalysis,
  DocumentInfo,
  DocumentRole,
  HealthResponse,
  OpenProjectResponse,
  SystemInfo,
} from './types';
import { downloadBlob, safeFilename } from './utils';

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function parseError(response: Response): Promise<never> {
  let message = `Ошибка сервера (${response.status})`;
  try {
    const body = await response.json();
    if (typeof body?.detail === 'string') {
      message = body.detail;
    } else if (Array.isArray(body?.detail)) {
      message = body.detail
        .map((item: { msg?: string; loc?: unknown[] }) => item.msg ?? 'Ошибка валидации')
        .join('; ');
    }
  } catch {
    if (response.status >= 500) message = 'Локальное ядро временно недоступно';
  }
  throw new ApiError(message, response.status);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      ...(init?.body && !(init.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}),
      ...init?.headers,
    },
  });
  if (!response.ok) await parseError(response);
  return (await response.json()) as T;
}

export const api = {
  health: () => request<HealthResponse>('/api/health'),
  systemInfo: () => request<SystemInfo>('/api/system/info'),

  getSettings: () => request<AppSettings>('/api/settings'),
  updateSettings: (patch: Partial<AppSettings>) =>
    request<AppSettings>('/api/settings', { method: 'PATCH', body: JSON.stringify(patch) }),
  resetSettings: () => request<AppSettings>('/api/settings/reset', { method: 'POST' }),

  getCurrentDocuments: () => request<CurrentDocuments>('/api/documents/current'),
  uploadDocument: (role: DocumentRole, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<DocumentInfo>(`/api/documents/upload?role=${role}`, {
      method: 'POST',
      body: form,
    });
  },
  loadDemoDocuments: () =>
    request<CurrentDocuments>('/api/documents/demo', { method: 'POST' }),
  deleteDocument: (documentId: string) =>
    request<CurrentDocuments>(`/api/documents/${documentId}`, { method: 'DELETE' }),

  runAnalysis: (options: AnalysisOptions = {}) =>
    request<DocumentAnalysis>('/api/analysis/run', {
      method: 'POST',
      body: JSON.stringify(options),
    }),
  getCurrentAnalysis: () => request<DocumentAnalysis | null>('/api/analysis/current'),
  updateExclusions: (analysisId: string, options: AnalysisOptions) =>
    request<DocumentAnalysis>(`/api/analysis/${encodeURIComponent(analysisId)}/exclusions`, {
      method: 'POST',
      body: JSON.stringify(options),
    }),

  openProject: (file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<OpenProjectResponse>('/api/project/open', { method: 'POST', body: form });
  },

  async downloadProject(name: string): Promise<void> {
    const response = await fetch(`/api/project/download?name=${encodeURIComponent(name)}`);
    if (!response.ok) await parseError(response);
    const blob = await response.blob();
    downloadBlob(blob, `${safeFilename(name, 'InkFlow-проект')}.inkflow`);
  },

  async exportPageSvg(pageIndex: number, includeSafeZone: boolean): Promise<void> {
    const params = new URLSearchParams({
      page: String(pageIndex),
      include_safe_zone: String(includeSafeZone),
    });
    const response = await fetch(`/api/exports/page.svg?${params.toString()}`);
    if (!response.ok) await parseError(response);
    const blob = await response.blob();
    downloadBlob(blob, `inkflow-page-${pageIndex + 1}.svg`);
  },
};
