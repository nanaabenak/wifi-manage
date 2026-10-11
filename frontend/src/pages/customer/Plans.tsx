import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import api from '../../api/client';
import type { Plan } from '../../types';
import {
  formatPlanPrice,
  formatPlanQuota,
  formatPlanValidity,
} from '../../features/checkout/planFormat';

export default function CustomerPlans() {
  const [plans, setPlans] = useState<Plan[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .get<Plan[]>('/plans')
      .then((res) => {
        if (!cancelled) {
          setPlans([...res.data].sort((a, b) => a.sort_order - b.sort_order || a.id - b.id));
        }
      })
      .catch(() => {
        if (!cancelled) setError('Could not load plans.');
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="customer-page animate-fade-in">
      <h1 className="customer-page-title">Plans</h1>
      <p className="customer-page-sub">Choose a plan, then pay by mobile money</p>

      {error && <div className="customer-panel">{error}</div>}
      {!error && plans === null && (
        <div className="customer-panel" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Loader2 size={18} className="animate-spin" />
          Loading plans…
        </div>
      )}
      {!error && plans && plans.length === 0 && (
        <div className="customer-panel">No published plans yet. Check back soon.</div>
      )}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        {plans?.map((plan) => (
          <Link
            key={plan.id}
            to={`/c/plans/${plan.id}`}
            className="customer-panel"
            style={{ textDecoration: 'none', color: 'inherit', display: 'block' }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, alignItems: 'flex-start' }}>
              <div>
                <div style={{ fontWeight: 700, fontSize: 16 }}>{plan.name}</div>
                <div style={{ fontSize: 13, color: 'var(--color-surface-500)', marginTop: 4 }}>
                  {formatPlanQuota(plan)} · {formatPlanValidity(plan.validity_hours)}
                </div>
                {plan.description && (
                  <p style={{ margin: '8px 0 0', fontSize: 13, color: 'var(--color-surface-600)' }}>
                    {plan.description}
                  </p>
                )}
              </div>
              <div style={{ fontWeight: 700, color: 'var(--color-primary-700)', whiteSpace: 'nowrap' }}>
                {formatPlanPrice(plan)}
              </div>
            </div>
            <div style={{ marginTop: 10, fontSize: 13, fontWeight: 600, color: 'var(--color-primary-700)' }}>
              View & pay →
            </div>
          </Link>
        ))}
      </div>
    </div>
  );
}
