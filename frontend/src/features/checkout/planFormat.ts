import type { Plan } from '../../types';

export function formatPlanPrice(plan: Pick<Plan, 'currency' | 'price_amount'>): string {
  const amount = Number(plan.price_amount);
  const formatted = Number.isFinite(amount) ? amount.toFixed(2) : String(plan.price_amount);
  return `${plan.currency} ${formatted}`;
}

export function formatPlanQuota(plan: Pick<Plan, 'service_type' | 'quota_mb'>): string {
  if (plan.service_type === 'account' || plan.quota_mb == null) return 'Unlimited data';
  const gb = plan.quota_mb / 1024;
  return gb >= 1 ? `${gb % 1 === 0 ? gb.toFixed(0) : gb.toFixed(1)} GB` : `${plan.quota_mb} MB`;
}

export function formatPlanValidity(hours: number): string {
  if (hours % 24 === 0) {
    const days = hours / 24;
    return days === 1 ? '1 day' : `${days} days`;
  }
  return `${hours} hours`;
}
