export function formatBytes(mb: number): string {
  if (mb >= 1024 * 1024) return `${(mb / (1024 * 1024)).toFixed(2)} TB`;
  if (mb >= 1024) return `${(mb / 1024).toFixed(2)} GB`;
  if (mb >= 1) return `${mb.toFixed(2)} MB`;
  return `${(mb * 1024).toFixed(0)} KB`;
}

export function formatDate(dateStr: string | null): string {
  if (!dateStr) return '—';
  const d = new Date(dateStr);
  return d.toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' });
}

export function formatDateTime(dateStr: string | null): string {
  if (!dateStr) return '—';
  const d = new Date(dateStr);
  return d.toLocaleString('en-US', {
    year: 'numeric', month: 'short', day: 'numeric',
    hour: '2-digit', minute: '2-digit',
  });
}

export function formatPercentage(value: number): string {
  return `${value.toFixed(1)}%`;
}

export function statusColor(status: string): string {
  const map: Record<string, string> = {
    active: 'text-emerald-600 bg-emerald-50',
    online: 'text-emerald-600 bg-emerald-50',
    near_limit: 'text-amber-600 bg-amber-50',
    exceeded: 'text-red-600 bg-red-50',
    expired: 'text-slate-500 bg-slate-100',
    suspended: 'text-violet-600 bg-violet-50',
    offline: 'text-slate-500 bg-slate-100',
    disabled: 'text-red-600 bg-red-50',
  };
  return map[status] || 'text-slate-500 bg-slate-100';
}

export function truncate(str: string, len: number): string {
  if (!str) return '';
  return str.length > len ? str.substring(0, len) + '...' : str;
}
