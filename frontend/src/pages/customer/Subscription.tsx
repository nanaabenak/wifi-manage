import { useEffect, useState } from 'react';
import { Loader2 } from 'lucide-react';
import api from '../../api/client';
import type { CustomerSubscription } from '../../types';

export default function CustomerSubscription() {
  const [items, setItems] = useState<CustomerSubscription[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .get<CustomerSubscription[]>('/subscriptions/me')
      .then((res) => {
        if (!cancelled) setItems(res.data);
      })
      .catch(() => {
        if (!cancelled) setError('Could not load subscriptions.');
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="customer-page animate-fade-in">
      <h1 className="customer-page-title">Access</h1>
      <p className="customer-page-sub">Your subscriptions from the live API</p>

      {error && <div className="customer-panel">{error}</div>}
      {!error && items === null && (
        <div className="customer-panel" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Loader2 size={18} className="animate-spin" />
          Loading…
        </div>
      )}
      {!error && items && items.length === 0 && (
        <div className="customer-panel">
          No subscriptions yet. Purchasing lands in a later milestone.
        </div>
      )}
      {!error &&
        items?.map((sub) => (
          <div key={sub.id} className="customer-panel" style={{ marginBottom: 10 }}>
            <div className="customer-panel-label">Subscription #{sub.id}</div>
            <div style={{ fontWeight: 700, marginTop: 4 }}>{sub.status}</div>
            <p style={{ margin: '6px 0 0', fontSize: 13, color: 'var(--color-surface-600)' }}>
              {sub.service_type}
              {sub.provisioning_state ? ` · provision ${sub.provisioning_state}` : ''}
            </p>
            <p style={{ margin: '4px 0 0', fontSize: 12, color: 'var(--color-surface-500)' }}>
              Credential reveal and renew CTA come later — this list is live.
            </p>
          </div>
        ))}
    </div>
  );
}
