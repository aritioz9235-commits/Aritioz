import { getBackendBaseUrl } from '@/lib/backend-url';

export type GitHubConnection = { connected: boolean; status: string; username?: string; avatar_url?: string | null; connected_at?: string | null; installation_required?: boolean; error?: string };
export type GitHubRepository = { id: number; name: string; full_name: string; html_url: string; description?: string | null; private: boolean; updated_at?: string };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${getBackendBaseUrl()}${path}`, { ...init, credentials: 'include' });
  const data = await response.json().catch(() => null) as GitHubConnection | { detail?: string; error?: string } | null;
  if (!response.ok) throw new Error((data && 'error' in data && data.error) || (data && 'detail' in data && data.detail) || 'GitHub integration request failed');
  return data as T;
}
export const getGitHubStatus = () => request<GitHubConnection>('/api/plugins/github/status');
export const disconnectGitHub = () => request<GitHubConnection>('/api/plugins/github/disconnect', { method: 'POST' });
export const getGitHubRepositories = (query = '') => request<GitHubRepository[]>(`/api/plugins/github/repositories${query ? `?q=${encodeURIComponent(query)}` : ''}`);
export const githubConnectUrl = () => `${getBackendBaseUrl()}/api/plugins/github/connect`;
