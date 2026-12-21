export interface User {
  id: string;
  email: string;
  display_name: string;
}

export interface TenantMembership {
  tenant_id: string;
  tenant_name: string;
  tenant_slug: string;
  role: 'owner' | 'admin' | 'member';
}

export interface AuthPayload {
  user: User;
  active_tenant: {
    id: string;
    name: string;
    role: 'owner' | 'admin' | 'member';
  };
  memberships: TenantMembership[];
  access_token?: string;
  token_type?: string;
}

export interface TaskResponse {
  task_id: string;
  status: 'processing' | 'completed' | 'failed';
  filename?: string;
  source_url?: string;
  file_size?: number;
  detected_format?: string;
  markdown_preview?: string;
  markdown_full?: string;
  markdown_length?: number;
  created_at?: string;
  completed_at?: string;
  error_message?: string;
  error_code?: string;
  error_stage?: string;
  http_status?: number;
  duration_ms?: number;
  page_title?: string;
}

export interface TaskStatusResponse {
  task_id: string;
  status: 'processing' | 'completed' | 'failed';
  filename?: string;
  source_url?: string;
  file_size?: number;
  detected_format?: string;
  markdown_length?: number;
  created_at?: string;
  completed_at?: string;
  error_message?: string;
  error_code?: string;
  error_stage?: string;
  http_status?: number;
  duration_ms?: number;
  page_title?: string;
  download_url?: string;
}

export interface HistoryItem {
  task_id: string;
  filename?: string;
  source_url?: string;
  file_size?: number;
  detected_format?: string;
  markdown_length?: number;
  status: string;
  created_at: string;
  completed_at?: string;
  error_message?: string;
  error_code?: string;
  error_stage?: string;
  http_status?: number;
  duration_ms?: number;
  page_title?: string;
}

export interface HistoryResponse {
  items: HistoryItem[];
  total: number;
  page: number;
  limit: number;
}

export interface FormatCategory {
  category: string;
  extensions: string[];
  urls?: string[];
  description: string;
  icon: string;
}

export interface FormatsResponse {
  formats: FormatCategory[];
  total_count: number;
  max_file_size_mb: number;
}

export interface WSEvent {
  event: 'started' | 'detecting' | 'converting' | 'progress' | 'completed' | 'failed' | 'connected' | 'pong';
  message?: string;
  percent?: number;
  task_id?: string;
  length?: number;
  error?: string;
  error_code?: string;
  error_stage?: string;
  retryable?: boolean;
  filename?: string;
}

export interface DashboardStats {
  total_conversions: number;
  completed_conversions: number;
  today_conversions: number;
  total_characters: number;
  success_rate: number;
  top_format: string | null;
  top_format_count: number;
  recent: {
    task_id: string;
    filename: string | null;
    source_url?: string | null;
    detected_format: string | null;
    markdown_length: number;
    status: string;
    created_at: string;
    duration_ms?: number | null;
  }[];
  hourly: {
    hour: string;
    cnt: number;
    start?: string;
    label?: string;
  }[];
}
