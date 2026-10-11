import { describe, expect, it } from 'vitest';
import {
  cutoffViewFromAccess,
  deviceSlotSummary,
  formatQuotaSentence,
  pickFocusSubscription,
  quotaPercent,
} from './usageView';
import type { CustomerSubscription } from '../../types';

describe('formatQuotaSentence', () => {
  it('shows used of total clearly', () => {
    const text = formatQuotaSentence({
      used_mb: 7.4 * 1024,
      quota_mb: 10 * 1024,
      remaining_mb: 2.6 * 1024,
    });
    expect(text).toMatch(/7\.40 GB used of 10\.00 GB/);
    expect(text).toMatch(/2\.60 GB left/);
  });
});

describe('quotaPercent', () => {
  it('caps at 100', () => {
    expect(quotaPercent({ used_mb: 12000, quota_mb: 10240 })).toBe(100);
  });
});

describe('pickFocusSubscription', () => {
  it('prefers active then cutoff', () => {
    const items = [
      { id: 1, status: 'expired' },
      { id: 2, status: 'active' },
      { id: 3, status: 'quota_exhausted' },
    ] as CustomerSubscription[];
    expect(pickFocusSubscription(items)?.id).toBe(2);
    expect(pickFocusSubscription(items.filter((s) => s.status !== 'active'))?.status).toBe(
      'expired'
    );
  });
});

describe('cutoffViewFromAccess', () => {
  it('explains quota exhaustion with renew', () => {
    const view = cutoffViewFromAccess({
      status: 'quota_exhausted',
      message: 'Your data allowance is used up. Renew to get back online.',
      can_renew: true,
      renew_plan_id: 9,
      reasons: ['quota_exhausted'],
    });
    expect(view?.kind).toBe('quota_exhausted');
    expect(view?.title.toLowerCase()).toContain('data');
    expect(view?.showRenew).toBe(true);
    expect(view?.renewPlanId).toBe(9);
  });

  it('explains expiry with renew', () => {
    const view = cutoffViewFromAccess({
      status: 'expired',
      message: 'Your subscription has ended. Renew to get back online.',
      can_renew: true,
      renew_plan_id: 3,
      reasons: ['expired'],
    });
    expect(view?.kind).toBe('expired');
    expect(view?.title.toLowerCase()).toContain('expired');
  });

  it('returns null for active (no vague inactive)', () => {
    expect(
      cutoffViewFromAccess({
        status: 'active',
        message: null,
        can_renew: false,
        renew_plan_id: 1,
        reasons: [],
      })
    ).toBeNull();
  });
});

describe('deviceSlotSummary', () => {
  it('flags limit reached at 2 of 2', () => {
    const slots = deviceSlotSummary(2, 2);
    expect(slots.label).toBe('2 of 2 device slots in use');
    expect(slots.atLimit).toBe(true);
  });

  it('is not at limit with one device', () => {
    expect(deviceSlotSummary(1, 2).atLimit).toBe(false);
  });
});
