import type { UsageSummary } from '../../types';
import { formatQuotaSentence, quotaPercent } from '../../features/usage/usageView';

type Props = {
  summary: UsageSummary;
};

export default function QuotaMeter({ summary }: Props) {
  const pct = quotaPercent(summary);
  const warn = pct != null && pct >= 80;
  const barColor =
    pct == null
      ? 'var(--color-primary-500)'
      : pct >= 100
        ? 'var(--color-danger)'
        : warn
          ? 'var(--color-warning)'
          : 'var(--color-success)';

  return (
    <div className="customer-panel" data-testid="quota-meter">
      <div className="customer-panel-label">Data usage</div>
      <div
        data-testid="quota-sentence"
        style={{ fontSize: 18, fontWeight: 700, marginTop: 8, lineHeight: 1.35 }}
      >
        {formatQuotaSentence(summary)}
      </div>
      {pct != null && (
        <>
          <div className="progress-track" style={{ marginTop: 14 }}>
            <div
              className="progress-fill"
              data-testid="quota-bar"
              style={{ width: `${pct}%`, background: barColor }}
            />
          </div>
          <div style={{ marginTop: 8, fontSize: 12, color: 'var(--color-surface-500)' }}>
            {pct.toFixed(0)}% of allowance
            {warn && pct < 100 ? ' · Running low' : ''}
            {pct >= 100 ? ' · Exhausted' : ''}
          </div>
        </>
      )}
      {summary.message && (
        <p style={{ margin: '10px 0 0', fontSize: 12, color: 'var(--color-surface-500)' }}>
          Source: {summary.source}
          {summary.live_sync_enabled ? ' · live sync' : ''} — {summary.message}
        </p>
      )}
    </div>
  );
}
