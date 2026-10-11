import type { AccessState, CustomerSubscription, UsageSummary } from '../../types';
import { formatBytes } from '../../utils/formatters';

/** Prefer active sub; otherwise the newest cut-off so the customer can see why. */
export function pickFocusSubscription(
  items: CustomerSubscription[]
): CustomerSubscription | null {
  if (!items.length) return null;
  const active = items.find((s) => s.status === 'active');
  if (active) return active;
  const cutoff = items.find((s) =>
    ['quota_exhausted', 'expired', 'revoked'].includes(s.status)
  );
  if (cutoff) return cutoff;
  return [...items].sort((a, b) => b.id - a.id)[0] ?? null;
}

export function formatQuotaSentence(summary: Pick<UsageSummary, 'quota_mb' | 'used_mb' | 'remaining_mb'>): string {
  const used = formatBytes(Number(summary.used_mb) || 0);
  if (summary.quota_mb == null) {
    return `${used} used (unlimited plan)`;
  }
  const total = formatBytes(summary.quota_mb);
  const remaining =
    summary.remaining_mb != null
      ? formatBytes(Math.max(0, Number(summary.remaining_mb)))
      : formatBytes(Math.max(0, summary.quota_mb - Number(summary.used_mb)));
  return `${used} used of ${total} · ${remaining} left`;
}

export function quotaPercent(summary: Pick<UsageSummary, 'quota_mb' | 'used_mb'>): number | null {
  if (summary.quota_mb == null || summary.quota_mb <= 0) return null;
  return Math.min(100, Math.max(0, (Number(summary.used_mb) / summary.quota_mb) * 100));
}

export type CutoffKind = 'quota_exhausted' | 'expired' | 'revoked' | null;

export type CutoffView = {
  kind: CutoffKind;
  title: string;
  body: string;
  renewPlanId: number | null;
  showRenew: boolean;
};

export function cutoffViewFromAccess(
  access: Pick<AccessState, 'status' | 'message' | 'can_renew' | 'renew_plan_id' | 'reasons'> | null,
  subscription?: Pick<CustomerSubscription, 'status' | 'plan_id'> | null
): CutoffView | null {
  const status = (access?.status || subscription?.status || '').toLowerCase();
  if (!status || status === 'active') return null;

  if (status === 'quota_exhausted') {
    return {
      kind: 'quota_exhausted',
      title: 'Data allowance used up',
      body:
        access?.message ||
        'You have used all of the data on this plan, so Wi‑Fi access was cut off. Renew to get back online.',
      renewPlanId: access?.renew_plan_id ?? subscription?.plan_id ?? null,
      showRenew: access?.can_renew ?? true,
    };
  }
  if (status === 'expired') {
    return {
      kind: 'expired',
      title: 'Subscription expired',
      body:
        access?.message ||
        'This plan’s validity window has ended, so Wi‑Fi access was cut off. Renew to get back online.',
      renewPlanId: access?.renew_plan_id ?? subscription?.plan_id ?? null,
      showRenew: access?.can_renew ?? true,
    };
  }
  if (status === 'revoked') {
    return {
      kind: 'revoked',
      title: 'Subscription revoked',
      body: access?.message || 'This subscription was revoked. Purchase a plan to get back online.',
      renewPlanId: access?.renew_plan_id ?? subscription?.plan_id ?? null,
      showRenew: true,
    };
  }
  return null;
}

export function expiryLabel(endsAt: string | null | undefined, now = new Date()): string | null {
  if (!endsAt) return null;
  const end = new Date(endsAt);
  if (Number.isNaN(end.getTime())) return null;
  const ms = end.getTime() - now.getTime();
  if (ms <= 0) {
    return `Ended ${end.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })}`;
  }
  const hours = Math.ceil(ms / (1000 * 60 * 60));
  if (hours < 48) {
    return `Expires in ${hours} hour${hours === 1 ? '' : 's'} (${end.toLocaleString()})`;
  }
  const days = Math.ceil(hours / 24);
  return `Expires in ${days} day${days === 1 ? '' : 's'} · ${end.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  })}`;
}

export function deviceSlotSummary(onlineCount: number, maxDevices: number): {
  label: string;
  atLimit: boolean;
} {
  const max = Math.max(0, maxDevices);
  const used = Math.min(onlineCount, max || onlineCount);
  return {
    label: `${used} of ${max} device slots in use`,
    atLimit: max > 0 && onlineCount >= max,
  };
}

export const ONLINE_DEVICE_STATUSES = new Set(['online', 'disconnect_requested']);

export function countOnlineDevices(
  devices: { status: string }[],
  statuses: Set<string> = ONLINE_DEVICE_STATUSES
): number {
  return devices.filter((d) => statuses.has(d.status)).length;
}
