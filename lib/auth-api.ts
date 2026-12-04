import { getBackendBaseUrl } from '@/lib/backend-url';

export type AuthSession = {
  /** The access token is present only in a transient login response. */
  access_token?: string;
  token_type: 'bearer';
  user: { id: string; email: string; display_name: string | null };
};

type AuthPayload = { email: string; password: string };

async function authRequest(path: string, body: AuthPayload & { name?: string }): Promise<AuthSession> {
  let response: Response;
  try {
    response = await fetch(`${getBackendBaseUrl()}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      credentials: 'include',
    });
  } catch {
    // A TypeError here means the browser could not reach the API at all (for
    // example, the local FastAPI process is stopped). Do not surface the
    // browser-specific "Failed to fetch" message to users.
    throw new Error('Unable to reach Aritioz. Check that the API server is running, then try again.');
  }
  const data = await response.json().catch(() => null) as AuthSession | { detail?: string; error?: { message?: string } } | null;
  if (!response.ok) {
    throw new Error((data && 'detail' in data && data.detail) || (data && 'error' in data && data.error?.message) || 'Unable to authenticate. Please try again.');
  }
  return data as AuthSession;
}

export const login = (payload: AuthPayload) => authRequest('/api/auth/login', payload);
export const signup = (payload: AuthPayload & { name: string }) => authRequest('/api/auth/signup', payload);

/**
 * Store only harmless display metadata. The credential itself is in the
 * backend-issued HttpOnly cookie and is never persisted in browser storage.
 */
export function saveSession(session: AuthSession, persistent = true): void {
  const storage = persistent ? window.localStorage : window.sessionStorage;
  window.localStorage.removeItem('aritioz_auth');
  window.sessionStorage.removeItem('aritioz_auth');
  storage.setItem('aritioz_auth', JSON.stringify({ token_type: 'bearer', user: session.user }));
}

export function getSession(): AuthSession | null {
  if (typeof window === 'undefined') return null;
  for (const storage of [window.localStorage, window.sessionStorage]) {
    try {
      const value = storage.getItem('aritioz_auth');
      if (value) return JSON.parse(value) as AuthSession;
    } catch { storage.removeItem('aritioz_auth'); }
  }
  return null;
}

export function clearSession(): void {
  window.localStorage.removeItem('aritioz_auth');
  window.sessionStorage.removeItem('aritioz_auth');
}

export async function logout(): Promise<void> {
  try {
    await fetch(`${getBackendBaseUrl()}/api/auth/logout`, { method: 'POST', credentials: 'include' });
  } finally {
    clearSession();
  }
}
