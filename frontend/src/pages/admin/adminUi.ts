import type { CSSProperties } from 'react';

/** Shared helpers for admin console pages. */

export function apiError(err: unknown, fallback: string): string {
  const data = (err as { response?: { data?: { detail?: unknown; error?: string; message?: string } } })
    ?.response?.data;
  if (typeof data?.detail === 'string') return data.detail;
  if (typeof data?.error === 'string') return data.error;
  if (typeof data?.message === 'string') return data.message;
  return fallback;
}

export function money(amount: string | number | null | undefined, currency = 'GHS'): string {
  const n = Number(amount);
  if (!Number.isFinite(n)) return `${currency} —`;
  return `${currency} ${n.toFixed(2)}`;
}

export const panelStyle: CSSProperties = {
  background: '#fff',
  border: '1px solid var(--color-surface-200)',
  borderRadius: 16,
  padding: 16,
};

export const tableWrapStyle: CSSProperties = {
  background: '#fff',
  border: '1px solid var(--color-surface-200)',
  borderRadius: 16,
  overflow: 'auto',
};
