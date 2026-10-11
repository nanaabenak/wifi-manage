import { Link } from 'react-router-dom';
import type { CutoffView } from '../../features/usage/usageView';

type Props = {
  view: CutoffView;
};

/** Obvious cut-off explanation + renew path — never a vague “inactive”. */
export default function AccessCutoffBanner({ view }: Props) {
  const renewTo =
    view.renewPlanId != null ? `/c/plans/${view.renewPlanId}` : '/c/plans';

  return (
    <div
      className="customer-panel"
      data-testid="access-cutoff-banner"
      data-cutoff-kind={view.kind ?? ''}
      style={{
        borderColor: '#fca5a5',
        background: '#fef2f2',
        marginBottom: 12,
      }}
    >
      <div
        style={{
          fontSize: 11,
          fontWeight: 700,
          letterSpacing: '0.04em',
          textTransform: 'uppercase',
          color: '#991b1b',
        }}
      >
        Access cut off
      </div>
      <div
        data-testid="access-cutoff-title"
        style={{ fontSize: 18, fontWeight: 700, color: '#7f1d1d', marginTop: 6 }}
      >
        {view.title}
      </div>
      <p
        data-testid="access-cutoff-body"
        style={{ margin: '8px 0 0', fontSize: 14, color: '#991b1b', lineHeight: 1.45 }}
      >
        {view.body}
      </p>
      {view.showRenew && (
        <Link
          to={renewTo}
          data-testid="access-cutoff-renew"
          className="btn btn-primary"
          style={{
            display: 'inline-flex',
            justifyContent: 'center',
            marginTop: 14,
            textDecoration: 'none',
            background: '#dc2626',
            borderColor: '#dc2626',
          }}
        >
          Renew plan
        </Link>
      )}
    </div>
  );
}
