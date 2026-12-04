import { describe, expect, it } from 'vitest';

import { loggedInRedirect, loggedOutRedirect } from './auth-navigation';

const session = {
  access_token: 'signed-token',
  token_type: 'bearer' as const,
  user: { id: 'user-1', email: 'hello@aritioz.ai', display_name: 'Aritioz User' },
};

describe('authentication redirects', () => {
  it('sends logged-in users away from Login and Register to Dashboard', () => {
    expect(loggedInRedirect(session)).toBe('/dashboard');
  });

  it('allows logged-out users to remain on Login and Register', () => {
    expect(loggedInRedirect(null)).toBeNull();
  });

  it('sends logged-out dashboard visitors to Login with a return location', () => {
    expect(loggedOutRedirect(null, '/dashboard')).toBe('/login?next=%2Fdashboard');
  });

  it('leaves authenticated dashboard visitors in place', () => {
    expect(loggedOutRedirect(session, '/dashboard')).toBeNull();
  });
});
