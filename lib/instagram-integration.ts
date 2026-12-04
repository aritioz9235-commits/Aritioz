import { getBackendBaseUrl } from '@/lib/backend-url';

export type InstagramConnection = {
  connected: boolean;
  status: string;
  username?: string;
  profile_picture_url?: string | null;
  connected_at?: string | null;
  error?: string;
};

async function request(path: string, init?: RequestInit): Promise<InstagramConnection> {
  const response = await fetch(`${getBackendBaseUrl()}${path}`, { ...init, credentials: 'include' });
  const data = await response.json().catch(() => null) as InstagramConnection | { detail?: string } | null;
  if (!response.ok) throw new Error((data && 'error' in data && data.error) || (data && 'detail' in data && data.detail) || 'Instagram integration request failed');
  return data as InstagramConnection;
}

export const getInstagramStatus = () => request('/api/integrations/instagram/status');
export const disconnectInstagram = () => request('/api/integrations/instagram/disconnect', { method: 'POST' });
export const instagramConnectUrl = () => `${getBackendBaseUrl()}/api/integrations/instagram/connect`;
