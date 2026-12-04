import { getBackendBaseUrl } from '@/lib/backend-url';

export type DashboardData = {
  user: { id: string; email: string; display_name: string | null };
  workspaces: { id: string; name: string; organization_id: string }[];
  projects: { id: string; name: string; description: string | null; status: string; workspace_id: string; created_at?: string }[];
};

async function request<T>(path: string, token?: string, init?: RequestInit): Promise<T> {
  const { headers, ...requestInit } = init ?? {};
  const requestHeaders = new Headers(headers);
  if (token) requestHeaders.set('Authorization', `Bearer ${token}`);
  requestHeaders.set('Content-Type', 'application/json');
  const response = await fetch(`${getBackendBaseUrl()}${path}`, {
    ...requestInit,
    headers: requestHeaders,
    credentials: 'include',
  });
  if (response.status === 401) throw new Error('SESSION_EXPIRED');
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof data === 'object' && data !== null && 'detail' in data && typeof data.detail === 'string' ? data.detail : 'Request failed.';
    throw new Error(detail);
  }
  return data as T;
}

export const getDashboard = () => request<DashboardData>('/api/dashboard');
export const createProject = (input: { workspace_id: string; name: string; description?: string }) => request<DashboardData['projects'][number]>('/api/projects', undefined, { method: 'POST', body: JSON.stringify(input) });
