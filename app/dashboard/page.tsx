'use client';

import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { LaunchOSWorkspace } from '@/components/launchos-workspace';
import { useDoubleClickBack } from '@/hooks/use-double-click-back';
import { getDashboard } from '@/lib/dashboard-api';

/**
 * The authenticated landing page.  Authentication is verified with the API
 * instead of relying on a browser-stored profile hint, so a stale session
 * cannot expose the workspace after a user signs out.
 */
export default function DashboardPage() {
  const router = useRouter();
  const [authorized, setAuthorized] = useState(false);
  const goBack = useCallback(() => router.push('/'), [router]);
  const onDashboardDoubleClick = useDoubleClickBack(goBack);

  useEffect(() => {
    let active = true;
    getDashboard()
      .then(() => {
        if (active) setAuthorized(true);
      })
      .catch(() => {
        if (active) router.replace('/login');
      });
    return () => { active = false; };
  }, [router]);

  if (!authorized) {
    return <main className="dashboard-loading" aria-live="polite">Opening your workspace…</main>;
  }

  return <div onDoubleClick={onDashboardDoubleClick}><LaunchOSWorkspace /></div>;
}
