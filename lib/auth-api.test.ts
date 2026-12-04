import { afterEach, describe, expect, it, vi } from 'vitest';

import { clearSession, getSession, login, logout, saveSession, signup } from './auth-api';

class MemoryStorage {
  private values = new Map<string, string>();

  getItem(key: string) { return this.values.get(key) ?? null; }
  setItem(key: string, value: string) { this.values.set(key, value); }
  removeItem(key: string) { this.values.delete(key); }
}

const session = {
  access_token: 'signed-token',
  token_type: 'bearer' as const,
  user: { id: 'user-1', email: 'hello@aritioz.ai', display_name: 'Aritioz User' },
};

function browser() {
  const localStorage = new MemoryStorage();
  const sessionStorage = new MemoryStorage();
  vi.stubGlobal('window', { localStorage, sessionStorage, location: { origin: 'http://localhost:5173' } });
  return { localStorage, sessionStorage };
}

afterEach(() => vi.unstubAllGlobals());

describe('authentication API', () => {
  it('uses the existing login endpoint and returns its session', async () => {
    browser();
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(session), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);

    await expect(login({ email: 'hello@aritioz.ai', password: 'password123' })).resolves.toEqual(session);
    expect(fetchMock).toHaveBeenCalledWith('http://localhost:5173/api/auth/login', expect.objectContaining({ method: 'POST' }));
  });

  it('uses the FastAPI signup endpoint for registration', async () => {
    browser();
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(session), { status: 201 }));
    vi.stubGlobal('fetch', fetchMock);

    await signup({ name: 'Aritioz User', email: 'hello@aritioz.ai', password: 'password123' });
    expect(fetchMock).toHaveBeenCalledWith('http://localhost:5173/api/auth/signup', expect.objectContaining({ method: 'POST' }));
  });

  it('turns an unreachable API into an actionable authentication error', async () => {
    browser();
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));

    await expect(login({ email: 'hello@aritioz.ai', password: 'password123' })).rejects.toThrow(
      'Unable to reach Aritioz. Check that the API server is running, then try again.',
    );
  });

  it('persists only display metadata and clears it during logout', () => {
    const { localStorage, sessionStorage } = browser();
    saveSession(session, true);
    expect(getSession()).toEqual({ token_type: 'bearer', user: session.user });
    expect(localStorage.getItem('aritioz_auth')).not.toBeNull();
    expect(localStorage.getItem('aritioz_auth')).not.toContain('signed-token');

    clearSession();
    expect(getSession()).toBeNull();
    expect(localStorage.getItem('aritioz_auth')).toBeNull();
    expect(sessionStorage.getItem('aritioz_auth')).toBeNull();
  });

  it('expires the server session cookie when logging out', async () => {
    const { localStorage } = browser();
    saveSession(session);
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal('fetch', fetchMock);

    await logout();

    expect(fetchMock).toHaveBeenCalledWith(
      'http://localhost:5173/api/auth/logout',
      { method: 'POST', credentials: 'include' },
    );
    expect(localStorage.getItem('aritioz_auth')).toBeNull();
  });
});
