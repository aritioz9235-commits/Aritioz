import { sites } from '@openai/sites-vite-plugin';
import tailwindcss from '@tailwindcss/postcss';
import vinext from 'vinext';
import { defineConfig, type Plugin, type ResolvedConfig } from 'vite';
import hostingConfig from './.openai/hosting.json' with { type: 'json' };

const SITE_CREATOR_PLACEHOLDER_DATABASE_ID =
  '00000000-0000-4000-8000-000000000000';

const { d1, r2 } = hostingConfig;

/**
 * Vinext exposes its Next-compatible flags as Vite `define` values. Vite 8
 * applies those values while bundling, but its development server serves
 * Vinext's unbundled browser modules without that replacement. Replace only
 * Vinext's own compile-time flags in the client environment; this never adds a
 * global `process` object or makes application environment values public.
 */
function inlineVinextClientFlags(): Plugin {
  let clientDefine: Record<string, string> = {};

  return {
    name: 'aritioz:inline-vinext-client-flags',
    enforce: 'pre',
    applyToEnvironment(environment) {
      return environment.name === 'client';
    },
    configResolved(config: ResolvedConfig) {
      clientDefine = (config.environments.client?.define ?? config.define ?? {}) as Record<string, string>;
    },
    transform(code, id) {
      if (!id.includes('/node_modules/vinext/dist/')) return null;

      let changed = false;
      const transformed = code.replace(
        /\bprocess\.env\.(NODE_ENV|NEXT_DEPLOYMENT_ID|NEXT_RUNTIME|__NEXT_[A-Z0-9_]+|__VINEXT_[A-Z0-9_]+)\b/g,
        (reference) => {
          const value = clientDefine[reference];
          if (value === undefined) return reference;
          changed = true;
          return value;
        },
      );

      return changed ? { code: transformed, map: null } : null;
    },
  };
}

// macOS Seatbelt blocks FSEvents, so Codex previews need polling for HMR.
const isCodexSeatbeltSandbox = process.env.CODEX_SANDBOX === 'seatbelt';

const localBindingConfig = {
  main: 'vinext/server/fetch-handler',
  compatibility_flags: ['nodejs_compat'],
  d1_databases: d1
    ? [
        {
          binding: d1,
          database_name: 'site-creator-d1',
          database_id: SITE_CREATOR_PLACEHOLDER_DATABASE_ID,
        },
      ]
    : [],
  r2_buckets: r2
    ? [
        {
          binding: r2,
          bucket_name: 'site-creator-r2',
        },
      ]
    : [],
};

export default defineConfig(async () => {
  // Keep Wrangler and Miniflare state project-local. These are non-secret tool
  // settings; application environment belongs in ignored `.env*` files.
  process.env.WRANGLER_WRITE_LOGS ??= 'false';
  process.env.WRANGLER_LOG_PATH ??= '.wrangler/logs';
  process.env.MINIFLARE_REGISTRY_PATH ??= '.wrangler/registry';

  const isNodeDeployment = process.env.ARITIOZ_DEPLOY_TARGET === 'node';
  // Wrangler snapshots its log path while the Cloudflare plugin is imported.
  const cloudflarePlugin = isNodeDeployment
    ? null
    : (await import('@cloudflare/vite-plugin')).cloudflare({
        viteEnvironment: { name: 'rsc', childEnvironments: ['ssr'] },
        config: localBindingConfig,
      });

  return {
    css: { postcss: { plugins: [tailwindcss()] } },
    server: {
      proxy: {
        '/api': {
          target: process.env.AI_BACKEND_URL ?? 'http://127.0.0.1:8000',
          changeOrigin: true,
        },
        '/health': {
          target: process.env.AI_BACKEND_URL ?? 'http://127.0.0.1:8000',
          changeOrigin: true,
        },
      },
      watch: {
        ignored: [
          '**/backend/.venv/**',
          '**/.venv/**',
          '**/__pycache__/**',
          '**/node_modules/**',
        ],
        ...(isCodexSeatbeltSandbox
          ? { useFsEvents: false, usePolling: true }
          : {}),
      },
    },
    plugins: [vinext(), inlineVinextClientFlags(), sites(), ...(cloudflarePlugin ? [cloudflarePlugin] : [])],
  };
});
