import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import PurchaseStatusBanner from '../../components/customer/PurchaseStatusBanner';
import { purchaseStatusFromApi } from '../../features/checkout/purchaseStatus';

const CASES: { status: string; label: string }[] = [
  { status: 'pending', label: 'Payment pending' },
  { status: 'verified', label: 'Payment verified' },
  { status: 'provisioning', label: 'Provisioning' },
  { status: 'completed', label: 'Active' },
  { status: 'provisioning_failed', label: 'Provisioning failed' },
];

describe('PurchaseStatusBanner', () => {
  it.each(CASES)('renders $label for API status $status', ({ status, label }) => {
    const view = purchaseStatusFromApi(status);
    render(<PurchaseStatusBanner view={view} apiStatus={status} />);
    expect(screen.getByTestId('purchase-status-label')).toHaveTextContent(label);
    expect(screen.getByTestId('purchase-status-banner')).toHaveAttribute(
      'data-status-key',
      view.key
    );
    expect(screen.getByText(`API payment.status: ${status}`)).toBeInTheDocument();
  });
});
