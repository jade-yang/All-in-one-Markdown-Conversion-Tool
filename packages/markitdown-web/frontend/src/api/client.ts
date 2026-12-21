import type { AuthPayload, TaskResponse, TaskStatusResponse, HistoryResponse, FormatsResponse, DashboardStats } from '../types';

const BASE = '/api/v1';

function extractErrorMessage(payload: unknown, fallback: string): string {
  if (typeof payload === 'object' && payload !== null && 'detail' in payload) {
    const detail = (payload as { detail?: unknown }).detail;
    if (typeof detail === 'string' && detail.trim()) return detail;
    if (Array.isArray(detail)) {
      // FastAPI request validation errors: [{loc, msg}, ...]
      const messages = detail
        .map((item) =>
          typeof item === 'object' && item !== null && 'msg' in item
            ? String((item as { msg: unknown }).msg)
            : ''
        )
        .filter(Boolean);
      if (messages.length > 0) return messages.join('; ');
    }
    if (typeof detail === 'object' && detail !== null) {
      const structured = detail as { error?: unknown; error_code?: unknown };
      if (typeof structured.error === 'string' && structured.error.trim()) {
        return structured.error;
      }
    }
  }
  return fallback;
}

async function rejectionMessage(res: Response, fallback: string): Promise<string> {
  const payload: unknown = await res.json().catch(() => null);
  return extractErrorMessage(payload, res.statusText || fallback);
}

export async function uploadFile(file: File): Promise<TaskResponse> {
  const formData = new FormData();
  formData.append('file', file);

  const res = await fetch(`${BASE}/convert/file`, {
    method: 'POST',
    body: formData,
  });

  if (!res.ok) {
    throw new Error(await rejectionMessage(res, 'Upload failed'));
  }

  return res.json();
}

export async function convertUrl(url: string): Promise<TaskResponse> {
  const res = await fetch(`${BASE}/convert/url`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url }),
  });

  if (!res.ok) {
    throw new Error(await rejectionMessage(res, 'Conversion failed'));
  }

  return res.json();
}

export async function getTask(taskId: string): Promise<TaskStatusResponse> {
  const res = await fetch(`${BASE}/convert/${taskId}`);
  if (!res.ok) throw new Error('Task not found');
  return res.json();
}

export async function getResult(taskId: string, downloadUrl?: string): Promise<string> {
  const res = await fetch(downloadUrl || `${BASE}/convert/${taskId}/download`);
  if (!res.ok) throw new Error('Result not available');
  return res.text();
}

export interface ContentSlice {
  content: string;
  offset: number;
  next_offset: number;
  length: number;
  total: number;
}

/**
 * Fetch a bounded slice of a completed result. The full document (potentially
 * tens of MB for a large EPUB) is never downloaded at once — the result page
 * pages through it with successive offset/limit calls.
 */
export async function getContentSlice(
  taskId: string,
  offset = 0,
  limit = 200000
): Promise<ContentSlice> {
  const res = await fetch(`${BASE}/convert/${taskId}/content?offset=${offset}&limit=${limit}`);
  if (!res.ok) throw new Error('Content not available');
  return res.json();
}

export async function downloadMarkdown(taskId: string): Promise<Blob> {
  const res = await fetch(`${BASE}/convert/${taskId}/download`);
  if (!res.ok) throw new Error('Download failed');
  return res.blob();
}

export async function getHistory(
  page = 1,
  limit = 20,
  format?: string
): Promise<HistoryResponse> {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  if (format) params.set('format', format);

  const res = await fetch(`${BASE}/history?${params}`);
  if (!res.ok) throw new Error('Failed to fetch history');
  return res.json();
}

export async function deleteHistory(taskId: string): Promise<void> {
  const res = await fetch(`${BASE}/history/${taskId}`, { method: 'DELETE' });
  if (!res.ok) throw new Error('Delete failed');
}

export async function getFormats(): Promise<FormatsResponse> {
  const res = await fetch(`${BASE}/formats`);
  if (!res.ok) throw new Error('Failed to fetch formats');
  return res.json();
}

export async function getDashboardStats(): Promise<DashboardStats> {
  const res = await fetch(`${BASE}/dashboard`);
  if (!res.ok) throw new Error('Failed to fetch dashboard stats');
  return res.json();
}

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function authRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}/auth${path}`, {
    credentials: 'same-origin',
    ...init,
  });
  if (!res.ok) {
    const payload: unknown = await res.json().catch(() => null);
    let message = res.statusText || 'Request failed';
    if (typeof payload === 'object' && payload !== null && 'detail' in payload) {
      const detail = payload.detail;
      if (typeof detail === 'string') message = detail;
    }
    throw new ApiError(message, res.status);
  }
  return res.json() as T;
}

export function getMe(signal?: AbortSignal): Promise<AuthPayload> {
  return authRequest<AuthPayload>('/me', { signal });
}

export function login(email: string, password: string): Promise<AuthPayload> {
  return authRequest<AuthPayload>('/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
}

export function register(
  email: string,
  password: string,
  displayName: string,
  tenantName?: string,
): Promise<AuthPayload> {
  return authRequest<AuthPayload>('/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      email,
      password,
      display_name: displayName,
      tenant_name: tenantName || null,
    }),
  });
}

export function switchTenant(tenantId: string): Promise<AuthPayload> {
  return authRequest<AuthPayload>('/switch-tenant', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ tenant_id: tenantId }),
  });
}

export async function logout(): Promise<void> {
  const res = await fetch(`${BASE}/auth/logout`, {
    method: 'POST',
    credentials: 'same-origin',
  });
  if (!res.ok) throw new ApiError(res.statusText || 'Logout failed', res.status);
}
