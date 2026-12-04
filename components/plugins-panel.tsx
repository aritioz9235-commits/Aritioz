'use client';

import { useEffect, useMemo, useState, type ComponentType } from 'react';
import { ArrowLeft, CalendarDays, Cloud, Database, GitFork, HeartPulse, Mail, Plane, Plus, Search, Share2, ShoppingBag } from 'lucide-react';
import { disconnectInstagram, getInstagramStatus, instagramConnectUrl, type InstagramConnection } from '@/lib/instagram-integration';
import { disconnectGitHub, getGitHubRepositories, getGitHubStatus, githubConnectUrl, type GitHubConnection, type GitHubRepository } from '@/lib/github-integration';

type Plugin = { name: string; description: string; icon: ComponentType<{ size?: number }>; installed?: boolean; mark?: string; color?: string };

const plugins: Plugin[] = [
  { name: 'Gmail', description: 'Read and manage Gmail', icon: Mail, installed: true },
  { name: 'Google Drive', description: 'Drive, Docs, Sheets or Slides', icon: Cloud, installed: true },
  { name: 'GitHub', description: 'Triage PRs, issues, CI, and publish flows', icon: GitFork, installed: true },
  { name: 'Supabase', description: 'Manage and query databases', icon: Database },
  { name: 'Health', description: 'Explore your health data', icon: HeartPulse },
  { name: 'Calendar', description: 'Plan events and protect focus time', icon: CalendarDays },
  { name: 'Shop', description: 'Shop millions of stores', icon: ShoppingBag },
  { name: 'Expedia', description: 'Plan travel, flights and hotels', icon: Plane },
  { name: 'Instagram', description: 'Photos, Reels, Stories', icon: Share2, mark: '◎', color: '#e4405f' },
  { name: 'Facebook', description: 'Pages, Groups, Ads', icon: Share2, mark: 'f', color: '#1877f2' },
  { name: 'LinkedIn', description: 'Professional networking, B2B', icon: Share2, mark: 'in', color: '#0a66c2' },
  { name: 'YouTube', description: 'Videos, Shorts', icon: Share2, mark: '▶', color: '#ff0033' },
  { name: 'X (Twitter)', description: 'News, Updates, Networking', icon: Share2, mark: '𝕏', color: '#dbe8f8' },
  { name: 'TikTok', description: 'Short videos', icon: Share2, mark: '♪', color: '#ff4d82' },
  { name: 'Pinterest', description: 'Images, Ideas, Inspiration', icon: Share2, mark: 'P', color: '#e60023' },
  { name: 'Snapchat', description: 'Stories, Short content', icon: Share2, mark: '●', color: '#f8d400' },
  { name: 'Reddit', description: 'Communities, Discussions', icon: Share2, mark: '●', color: '#ff5b26' },
  { name: 'Threads', description: 'Text-based social networking', icon: Share2, mark: '@', color: '#d7e4f6' },
];

export function PluginsPanel({ onBack }: { onBack: () => void }) {
  const [query, setQuery] = useState('');
  const [installed, setInstalled] = useState(() => new Set(plugins.filter((plugin) => plugin.installed && plugin.name !== 'GitHub').map((plugin) => plugin.name)));
  const [github, setGitHub] = useState<GitHubConnection>({ connected: false, status: 'loading' });
  const [githubBusy, setGitHubBusy] = useState(false);
  const [githubError, setGitHubError] = useState('');
  const [githubRepositories, setGitHubRepositories] = useState<GitHubRepository[]>([]);
  const [instagram, setInstagram] = useState<InstagramConnection>({ connected: false, status: 'loading' });
  const [instagramBusy, setInstagramBusy] = useState(false);
  const [instagramError, setInstagramError] = useState('');
  const visible = useMemo(() => plugins.filter((plugin) => `${plugin.name} ${plugin.description}`.toLowerCase().includes(query.trim().toLowerCase())), [query]);
  const installedPlugins = plugins.filter((plugin) => installed.has(plugin.name) || (plugin.name === 'Instagram' && instagram.connected) || (plugin.name === 'GitHub' && github.connected));

  useEffect(() => {
    getInstagramStatus().then(setInstagram).catch((error) => setInstagramError(error instanceof Error ? error.message : 'Could not load Instagram status.'));
    getGitHubStatus().then((connection) => { setGitHub(connection); if (connection.connected) return getGitHubRepositories().then(setGitHubRepositories); return undefined; }).catch((error) => setGitHubError(error instanceof Error ? error.message : 'Could not load GitHub status.'));
  }, []);

  function connectInstagram() {
    if (instagramBusy) return;
    setInstagramBusy(true);
    window.location.assign(instagramConnectUrl());
  }

  function connectGitHub() { if (!githubBusy) { setGitHubBusy(true); window.location.assign(githubConnectUrl()); } }
  async function removeGitHub() {
    if (githubBusy || !window.confirm(`Disconnect @${github.username ?? 'this GitHub account'}?`)) return;
    setGitHubBusy(true); setGitHubError('');
    try { setGitHub(await disconnectGitHub()); setGitHubRepositories([]); } catch (error) { setGitHubError(error instanceof Error ? error.message : 'Could not disconnect GitHub.'); } finally { setGitHubBusy(false); }
  }

  async function removeInstagram() {
    if (instagramBusy || !window.confirm(`Disconnect @${instagram.username ?? 'this Instagram account'}?`)) return;
    setInstagramBusy(true); setInstagramError('');
    try { setInstagram(await disconnectInstagram()); }
    catch (error) { setInstagramError(error instanceof Error ? error.message : 'Could not disconnect Instagram.'); }
    finally { setInstagramBusy(false); }
  }

  return <section className="plugins-panel" aria-label="Aritioz plugins">
    <button className="plugins-panel-back" type="button" onClick={onBack}><ArrowLeft size={16} /> Back to chat</button>
    <header className="plugins-panel-heading">
      <div><span className="workbench-kicker">ARITIOZ</span><h2>Plugins</h2><p>Connect plugins to let Aritioz work across your tools.</p></div>
      <label className="plugins-search"><Search size={16} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search plugins" aria-label="Search plugins" /></label>
    </header>
    <section className="plugins-installed" aria-labelledby="installed-plugins"><h3 id="installed-plugins">Installed <small>{installedPlugins.length}</small></h3><div>{installedPlugins.map((plugin) => { const Icon = plugin.icon; return <span key={plugin.name} title={plugin.name}>{plugin.mark ? <b className="plugin-brand" style={{ color: plugin.color }}>{plugin.mark}</b> : <Icon size={19} />}</span>; })}</div></section>
    <section className="plugins-directory" aria-labelledby="popular-plugins"><h3 id="popular-plugins">{query ? 'Results' : 'Popular'}</h3>{instagramError && <output className="plugins-error" role="alert">{instagramError}</output>}{githubError && <output className="plugins-error" role="alert">{githubError}</output>}<div className="plugins-grid">{visible.map((plugin) => { const Icon = plugin.icon; const isInstagram = plugin.name === 'Instagram'; const isGitHub = plugin.name === 'GitHub'; const active = isInstagram ? instagram.connected : isGitHub ? github.connected : installed.has(plugin.name); const profile = isInstagram ? instagram.profile_picture_url : isGitHub ? github.avatar_url : null; const busy = isInstagram ? instagramBusy || instagram.status === 'loading' : isGitHub ? githubBusy || github.status === 'loading' : false; const action = () => { if (isInstagram) { if (active) void removeInstagram(); else connectInstagram(); return; } if (isGitHub) { if (active) void removeGitHub(); else connectGitHub(); return; } setInstalled((current) => { const next = new Set(current); if (active) next.delete(plugin.name); else next.add(plugin.name); return next; }); }; return <article key={plugin.name} className="plugin-card"><span className="plugin-icon">{profile ? /* oxlint-disable-next-line next/no-img-element */ <img src={profile} alt="" referrerPolicy="no-referrer" /> : plugin.mark ? <b className="plugin-brand" style={{ color: plugin.color }}>{plugin.mark}</b> : <Icon size={21} />}</span><div><strong>{(isInstagram && instagram.username) || (isGitHub && github.username) ? `@${isInstagram ? instagram.username : github.username}` : plugin.name}</strong><p>{active && (isInstagram ? instagram.connected_at : github.connected_at) ? `Connected ${new Date((isInstagram ? instagram.connected_at : github.connected_at)!).toLocaleDateString()}` : plugin.description}</p></div><button type="button" disabled={busy} aria-label={`${active ? 'Disconnect' : 'Connect'} ${plugin.name}`} aria-pressed={active} onClick={action}>{(isInstagram || isGitHub) ? (busy ? 'Working…' : active ? 'Disconnect' : 'Connect') : active ? 'Added' : <Plus size={17} />}</button></article>; })}</div>{!visible.length && <p className="plugins-empty">No Aritioz plugins match your search.</p>}</section>{github.connected && <section className="plugins-directory" aria-labelledby="github-repositories"><h3 id="github-repositories">GitHub repositories</h3>{github.installation_required ? <p className="plugins-empty">Install the GitHub App to grant repository access.</p> : githubRepositories.length ? <div className="plugins-grid">{githubRepositories.map((repository) => <a className="plugin-card" key={repository.id} href={repository.html_url} target="_blank" rel="noreferrer"><span className="plugin-icon"><GitFork size={21} /></span><div><strong>{repository.full_name}</strong><p>{repository.description || (repository.private ? 'Private repository' : 'Public repository')}</p></div></a>)}</div> : <p className="plugins-empty">No repositories are available to this GitHub App installation.</p>}</section>}
  </section>;
}
