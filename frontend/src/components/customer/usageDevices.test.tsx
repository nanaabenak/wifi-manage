import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import AccessCutoffBanner from './AccessCutoffBanner';
import DeviceList from './DeviceList';
import QuotaMeter from './QuotaMeter';
import { cutoffViewFromAccess } from '../../features/usage/usageView';
import type { SubscriptionDevice, UsageSummary } from '../../types';

const summary: UsageSummary = {
  subscription_id: 1,
  quota_mb: 10 * 1024,
  used_mb: 7.4 * 1024,
  remaining_mb: 2.6 * 1024,
  source: 'import',
  live_sync_enabled: false,
  last_synced_at: null,
  message: 'Usage is measured from admin traffic imports.',
};

describe('QuotaMeter', () => {
  it('renders the used-of-total sentence for an active plan', () => {
    render(<QuotaMeter summary={summary} />);
    expect(screen.getByTestId('quota-sentence').textContent).toMatch(/7\.40 GB used of 10\.00 GB/);
  });
});

describe('AccessCutoffBanner', () => {
  it('renders exhausted state with renew path', () => {
    const view = cutoffViewFromAccess({
      status: 'quota_exhausted',
      message: 'Your data allowance is used up. Renew to get back online.',
      can_renew: true,
      renew_plan_id: 5,
      reasons: ['quota_exhausted'],
    })!;
    render(
      <MemoryRouter>
        <AccessCutoffBanner view={view} />
      </MemoryRouter>
    );
    expect(screen.getByTestId('access-cutoff-banner')).toHaveAttribute(
      'data-cutoff-kind',
      'quota_exhausted'
    );
    expect(screen.getByTestId('access-cutoff-title')).toHaveTextContent(/used up/i);
    expect(screen.getByTestId('access-cutoff-renew')).toHaveAttribute('href', '/c/plans/5');
  });

  it('renders expired state distinctly', () => {
    const view = cutoffViewFromAccess({
      status: 'expired',
      message: 'Your subscription has ended. Renew to get back online.',
      can_renew: true,
      renew_plan_id: 2,
      reasons: ['expired'],
    })!;
    render(
      <MemoryRouter>
        <AccessCutoffBanner view={view} />
      </MemoryRouter>
    );
    expect(screen.getByTestId('access-cutoff-banner')).toHaveAttribute(
      'data-cutoff-kind',
      'expired'
    );
    expect(screen.getByTestId('access-cutoff-title')).toHaveTextContent(/expired/i);
  });
});

describe('DeviceList', () => {
  const devices: SubscriptionDevice[] = [
    {
      id: 11,
      subscription_id: 1,
      mac_normalized: 'aabbccddeeff',
      mac_display: 'AA:BB:CC:DD:EE:FF',
      ip_address: '10.0.0.2',
      device_name: 'Phone',
      status: 'online',
      first_seen_at: '2026-08-01T00:00:00Z',
      last_seen_at: '2026-08-20T00:00:00Z',
      connected_at: '2026-08-20T00:00:00Z',
      disconnected_at: null,
      total_traffic_mb: 100,
    },
    {
      id: 12,
      subscription_id: 1,
      mac_normalized: '112233445566',
      mac_display: '11:22:33:44:55:66',
      ip_address: null,
      device_name: 'Laptop',
      status: 'online',
      first_seen_at: '2026-08-01T00:00:00Z',
      last_seen_at: '2026-08-20T00:00:00Z',
      connected_at: '2026-08-20T00:00:00Z',
      disconnected_at: null,
      total_traffic_mb: 50,
    },
  ];

  it('shows device limit reached at 2/2 and fires disconnect', async () => {
    const user = userEvent.setup();
    const onDisconnect = vi.fn();
    render(
      <DeviceList devices={devices} maxDevices={2} onDisconnect={onDisconnect} />
    );
    expect(screen.getByTestId('device-slots')).toHaveAttribute('data-at-limit', 'true');
    expect(screen.getByTestId('device-limit-reached')).toBeInTheDocument();
    await user.click(screen.getByTestId('disconnect-11'));
    expect(onDisconnect).toHaveBeenCalledWith(11);
  });
});
