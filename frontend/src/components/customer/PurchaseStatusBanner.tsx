import type { PurchaseStatusView } from '../../features/checkout/purchaseStatus';

type Props = {
  view: PurchaseStatusView;
  /** Raw API payment.status for transparency */
  apiStatus?: string;
};

const TONE_STYLE: Record<PurchaseStatusView['tone'], { bg: string; fg: string }> = {
  pending: { bg: '#fef3c7', fg: '#92400e' },
  progress: { bg: 'var(--color-primary-100)', fg: 'var(--color-primary-800)' },
  success: { bg: '#d1fae5', fg: '#065f46' },
  danger: { bg: '#fee2e2', fg: '#991b1b' },
  neutral: { bg: 'var(--color-surface-100)', fg: 'var(--color-surface-700)' },
};

/** Large, visible customer status from API-derived view (never invent success). */
export default function PurchaseStatusBanner({ view, apiStatus }: Props) {
  const tone = TONE_STYLE[view.tone];
  return (
    <div
      className="customer-panel"
      data-testid="purchase-status-banner"
      data-status-key={view.key}
      style={{ borderColor: tone.fg + '33' }}
    >
      <div className="customer-panel-label">Status</div>
      <div
        data-testid="purchase-status-label"
        style={{
          display: 'inline-block',
          marginTop: 8,
          padding: '6px 12px',
          borderRadius: 999,
          fontSize: 15,
          fontWeight: 700,
          background: tone.bg,
          color: tone.fg,
        }}
      >
        {view.label}
      </div>
      <p
        data-testid="purchase-status-description"
        style={{ margin: '12px 0 0', fontSize: 14, color: 'var(--color-surface-600)', lineHeight: 1.45 }}
      >
        {view.description}
      </p>
      {apiStatus && (
        <p style={{ margin: '10px 0 0', fontSize: 11, color: 'var(--color-surface-400)' }}>
          API payment.status: {apiStatus}
        </p>
      )}
    </div>
  );
}
