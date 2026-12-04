import type { AuthSession } from '@/lib/auth-api';

export function loggedInRedirect(session: AuthSession | null): '/dashboard' | null {
  return session ? '/dashboard' : null;
}

export function loggedOutRedirect(session: AuthSession | null, destination: string): string | null {
  return session ? null : `/login?next=${encodeURIComponent(destination)}`;
}
