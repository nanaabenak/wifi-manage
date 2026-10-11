import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import api from '../../api/client';
import { purchaseStatusFromApi } from '../../features/checkout/purchaseStatus';
import type { CustomerPayment } from '../../types';
import { formatDateTime } from '../../utils/formatters';

export default function CustomerPayments() {
  const [items, setItems] = useState<CustomerPayment[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .get<CustomerPayment[]>('/payments/me')
      .then((res) => {
        if (!cancelled) setItems(res.data);
      })
      .catch(() => {
        if (!cancelled) setError('Could not load payments.');
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="customer-page animate-fade-in">
      <h1 className="customer-page-title">Payments</h1>
      <p className="customer-page-sub">Your payment history</p>

      {error && <div className="customer-panel">{error}</div>}
      {!error && items === null && (
        <div className="customer-panel" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Loader2 size={18} className="animate-spin" />
          Loading…
        </div>
      )}
      {!error && items && items.length === 0 && (
        <div className="customer-panel">
          No payments yet.{' '}
          <Link to="/c/plans" className="customer-inline-link" style={{ marginTop: 0 }}>
            Browse plans
          </Link>
        </div>
      )}
      {!error &&
        items?.map((p) => {
          const view = purchaseStatusFromApi(p.status);
          return (
            <Link
              key={p.id}
              to={`/c/payments/status/${p.id}`}
              className="customer-panel"
              style={{
                marginBottom: 10,
                display: 'block',
                textDecoration: 'none',
                color: 'inherit',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                <div style={{ fontWeight: 700 }}>
                  {p.currency} {p.amount}
                </div>
                <span style={{ fontSize: 12, fontWeight: 700, color: 'var(--color-primary-800)' }}>
                  {view.label}
                </span>
              </div>
              <p style={{ margin: '6px 0 0', fontSize: 13, color: 'var(--color-surface-600)' }}>
                {p.method} · {p.transaction_reference}
              </p>
              <p style={{ margin: '4px 0 0', fontSize: 12, color: 'var(--color-surface-500)' }}>
                {formatDateTime(p.created_at)}
              </p>
            </Link>
          );
        })}
    </div>
  );
}
