/**
 * Map API payment.status (and optional subscription.status) to customer-facing labels.
 *
 * Labels come from real backend enums — never invent “success” from a redirect alone.
 */

export type PurchaseStatusKey =
  | 'payment_pending'
  | 'payment_verified'
  | 'provisioning'
  | 'active'
  | 'provisioning_failed'
  | 'payment_failed'
  | 'payment_rejected'
  | 'unknown';

export type PurchaseStatusView = {
  key: PurchaseStatusKey;
  /** Exact customer-visible label */
  label: string;
  description: string;
  /** Keep polling the API while true */
  poll: boolean;
  tone: 'pending' | 'progress' | 'success' | 'danger' | 'neutral';
};

const VIEWS: Record<PurchaseStatusKey, Omit<PurchaseStatusView, 'key'>> = {
  payment_pending: {
    label: 'Payment pending',
    description:
      'Your payment is awaiting admin approval. Expect your voucher or account within 24 hours after payment is received — access is not active yet.',
    poll: true,
    tone: 'pending',
  },
  payment_verified: {
    label: 'Payment verified',
    description:
      'Your payment was confirmed. Network access is being prepared — not active yet.',
    poll: true,
    tone: 'progress',
  },
  provisioning: {
    label: 'Provisioning',
    description: 'Setting up your network credentials. This usually takes a moment.',
    poll: true,
    tone: 'progress',
  },
  active: {
    label: 'Active',
    description: 'Your access is ready. Open Access to view connection details.',
    poll: false,
    tone: 'success',
  },
  provisioning_failed: {
    label: 'Provisioning failed',
    description:
      'Payment was received, but network setup failed. Support can retry provisioning — your payment is not lost.',
    poll: false,
    tone: 'danger',
  },
  payment_failed: {
    label: 'Payment failed',
    description: 'This payment did not complete. You can try again from Plans.',
    poll: false,
    tone: 'danger',
  },
  payment_rejected: {
    label: 'Payment rejected',
    description: 'An admin rejected this payment. Access was not granted.',
    poll: false,
    tone: 'danger',
  },
  unknown: {
    label: 'Unknown status',
    description: 'We could not map this payment status. Pull to refresh or contact support.',
    poll: false,
    tone: 'neutral',
  },
};

/**
 * Derive the customer-facing purchase status from API fields only.
 * Prefer payment.status; use subscription.status === "active" only when payment is completed.
 */
export function purchaseStatusFromApi(
  paymentStatus: string | null | undefined,
  subscriptionStatus?: string | null
): PurchaseStatusView {
  const ps = (paymentStatus || '').toLowerCase().trim();

  let key: PurchaseStatusKey;
  switch (ps) {
    case 'pending':
    case 'processing':
      key = 'payment_pending';
      break;
    case 'verified':
      key = 'payment_verified';
      break;
    case 'provisioning':
      key = 'provisioning';
      break;
    case 'completed':
      key = 'active';
      break;
    case 'provisioning_failed':
      key = 'provisioning_failed';
      break;
    case 'failed':
      key = 'payment_failed';
      break;
    case 'rejected':
      key = 'payment_rejected';
      break;
    default:
      key = 'unknown';
  }

  // Prefer subscription.active when payment completed and sub is linked/active.
  if (ps === 'completed' && subscriptionStatus?.toLowerCase() === 'active') {
    key = 'active';
  }

  return { key, ...VIEWS[key] };
}

export const PURCHASE_STATUS_LABELS = Object.fromEntries(
  (Object.keys(VIEWS) as PurchaseStatusKey[]).map((k) => [k, VIEWS[k].label])
) as Record<PurchaseStatusKey, string>;
