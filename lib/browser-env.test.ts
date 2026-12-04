import { readFileSync } from 'node:fs';

import { describe, expect, it } from 'vitest';

const clientModules = [
  'lib/backend-url.ts',
  'lib/chat-api.ts',
  'lib/workspace-api.ts',
];

describe('browser environment access', () => {
  it('does not use Node process globals in browser modules', () => {
    for (const modulePath of clientModules) {
      expect(readFileSync(modulePath, 'utf8')).not.toMatch(/\bprocess\.env\b/);
    }
  });
});
