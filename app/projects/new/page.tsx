'use client';

import { type SyntheticEvent, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { clearSession } from '@/lib/auth-api';
import { type DashboardData, createProject, getDashboard } from '@/lib/dashboard-api';

export default function NewProjectPage() {
  const router = useRouter();
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    getDashboard().then(setData).catch(() => {
      clearSession();
      router.replace('/login?next=/projects/new');
    });
  }, [router]);

  const submit = async (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    const workspace = data?.workspaces[0];
    if (!workspace) { setError('No workspace is available for this account.'); return; }
    const values = new FormData(event.currentTarget);
    const value = (name: string) => {
      const field = values.get(name);
      return typeof field === 'string' ? field : '';
    };
    setSaving(true); setError(null);
    try {
      await createProject({ workspace_id: workspace.id, name: value('name'), description: value('description') });
      router.replace('/dashboard');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to create project.'); }
    finally { setSaving(false); }
  };

  if (!data) return <main className="dashboard-page">Loading project setup…</main>;
  return <main className="dashboard-page"><p className="section-kicker">Project setup</p><h1>Start a new project</h1><form className="project-form" onSubmit={submit}><input required name="name" maxLength={200} placeholder="Project name" /><textarea name="description" maxLength={10000} placeholder="What are you building?" />{error && <p className="auth-error">{error}</p>}<button className="button button-primary" disabled={saving}>{saving ? 'Creating…' : 'Create project'}</button></form></main>;
}
