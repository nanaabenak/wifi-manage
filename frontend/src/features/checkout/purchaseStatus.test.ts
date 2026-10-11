import { describe, expect, it } from 'vitest';
import { purchaseStatusFromApi } from './purchaseStatus';

describe('purchaseStatusFromApi', () => {
  it('maps pending and processing to Payment pending', () => {
    expect(purchaseStatusFromApi('pending').label).toBe('Payment pending');
    expect(purchaseStatusFromApi('processing').label).toBe('Payment pending');
    expect(purchaseStatusFromApi('pending').poll).toBe(true);
  });

  it('maps verified to Payment verified', () => {
    const view = purchaseStatusFromApi('verified');
    expect(view.label).toBe('Payment verified');
    expect(view.key).toBe('payment_verified');
    expect(view.poll).toBe(true);
  });

  it('maps provisioning to Provisioning', () => {
    const view = purchaseStatusFromApi('provisioning');
    expect(view.label).toBe('Provisioning');
    expect(view.key).toBe('provisioning');
  });

  it('maps completed to Active', () => {
    const view = purchaseStatusFromApi('completed', 'active');
    expect(view.label).toBe('Active');
    expect(view.key).toBe('active');
    expect(view.poll).toBe(false);
  });

  it('maps provisioning_failed without implying Active', () => {
    const view = purchaseStatusFromApi('provisioning_failed', 'pending_provision');
    expect(view.label).toBe('Provisioning failed');
    expect(view.key).toBe('provisioning_failed');
    expect(view.description.toLowerCase()).toContain('payment was received');
  });

  it('maps failed and rejected as non-active', () => {
    expect(purchaseStatusFromApi('failed').label).toBe('Payment failed');
    expect(purchaseStatusFromApi('rejected').label).toBe('Payment rejected');
    expect(purchaseStatusFromApi('failed').key).not.toBe('active');
  });
});
