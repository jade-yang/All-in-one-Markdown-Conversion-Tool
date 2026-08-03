import type { TaskResponse, TaskStatusResponse, HistoryResponse, FormatsResponse, DashboardStats } from '../types';

const BASE = '/api/v1';

export async function uploadFile(file: File): Promise<TaskResponse> {
  const formData = new FormData();
  formData.append('file', file);

  const res = await fetch(`${BASE}/convert/file`, {
    method: 'POST',
    body: formData,
  });

  if (!res.ok) {
    const error = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(error.detail || 'Upload failed');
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
    const error = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(error.detail || 'Conversion failed');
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
