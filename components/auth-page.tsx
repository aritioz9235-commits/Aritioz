'use client';

import { type SyntheticEvent, useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { getDashboard } from '@/lib/dashboard-api';
import { login, saveSession, signup } from '@/lib/auth-api';

export function AuthPage({ mode }: { mode: 'login' | 'register' }) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    // A local profile hint is not treated as authentication. Confirm the
    // HttpOnly session with the backend before redirecting.
    getDashboard().then(() => router.replace('/dashboard')).catch(() => undefined);
  }, [router]);
  const submit = async (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault(); setError(null); setLoading(true);
    const data = new FormData(event.currentTarget);
    const value = (name: string) => {
      const field = data.get(name);
      return typeof field === 'string' ? field : '';
    };
    const email = value('email'); const password = value('password');
    if (mode === 'register' && password !== value('confirmPassword')) { setError('Passwords do not match.'); setLoading(false); return; }
    try {
      const session = mode === 'login' ? await login({ email, password }) : await signup({ name: value('name'), email, password });
      saveSession(session, mode === 'register' || data.get('remember') === 'on');
      router.replace('/dashboard');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to authenticate.'); }
    finally { setLoading(false); }
  };
  return <main className="auth-page"><form className="login-card auth-page-card" onSubmit={submit}>
    <p className="section-kicker">Aritioz workspace</p><h1 className="login-title">{mode === 'login' ? 'Welcome back' : 'Create your account'}</h1>
    {mode === 'register' && <input className="auth-input" required name="name" placeholder="Full name" autoComplete="name" />}
    <input className="auth-input" required type="email" name="email" placeholder="Email" autoComplete="email" />
    <input className="auth-input" required type="password" name="password" placeholder="Password" minLength={8} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} />
    {mode === 'register' && <input className="auth-input" required type="password" name="confirmPassword" placeholder="Confirm password" minLength={8} autoComplete="new-password" />}
    {mode === 'login' && <label className="remember"><input type="checkbox" name="remember" /> Remember me</label>}
    {error && <p className="auth-error" role="alert">{error}</p>}
    <button className="login-submit" disabled={loading}>{loading ? 'Please wait…' : mode === 'login' ? 'Login' : 'Create account'}</button>
    <p className="login-register">{mode === 'login' ? 'New to Aritioz? ' : 'Already have an account? '}<Link href={mode === 'login' ? '/register' : '/login'}>{mode === 'login' ? 'Register' : 'Login'}</Link></p>
  </form></main>;
}
