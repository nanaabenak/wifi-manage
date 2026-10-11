import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import api from '../../api/client';
import type { Plan } from '../../types';
import {
  formatPlanPrice,
  formatPlanQuota,
  formatPlanValidity,
} from '../../features/checkout/planFormat';

export default function CustomerPlanDetail() {
  const { planId } = useParams();
  const navigate = useNavigate();
  const [plan, setPlan] = useState<Plan | null | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const id = Number(planId);
    if (!Number.isFinite(id)) {
      setError('Invalid plan');
      setPlan(null);
      return;
    }
    api
      .get<Plan[]>('/plans')
      .then((res) => {
        if (cancelled) return;
        const found = res.data.find((p) => p.id === id) ?? null;
        setPlan(found);
        if (!found) setError('Plan not found or not published.');
      })
      .catch(() => {
        if (!cancelled) {
          setError('Could not load plan.');
          setPlan(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [planId]);

  if (plan === undefined) {
    return (
      <div className="customer-page">
        <div className="customer-panel" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Loader2 size={18} className="animate-spin" />
          Loading…
        </div>
      </div>
    );
  }

  if (!plan) {
    return (
      <div className="customer-page animate-fade-in">
        <h1 className="customer-page-title">Plan</h1>
        <div className="customer-panel">{error || 'Not found'}</div>
        <Link to="/c/plans" className="customer-inline-link">
          Back to plans
        </Link>
      </div>
    );
  }

  return (
    <div className="customer-page animate-fade-in">
      <Link to="/c/plans" className="customer-inline-link" style={{ marginTop: 0, marginBottom: 12 }}>
        ← Plans
      </Link>
      <h1 className="customer-page-title">{plan.name}</h1>
      <p className="customer-page-sub">{plan.code}</p>

      <div className="customer-panel" style={{ marginBottom: 12 }}>
        <div style={{ fontSize: 22, fontWeight: 700 }}>{formatPlanPrice(plan)}</div>
        <p style={{ margin: '8px 0 0', fontSize: 14, color: 'var(--color-surface-600)' }}>
          {formatPlanQuota(plan)} · {formatPlanValidity(plan.validity_hours)} · up to{' '}
          {plan.max_devices} devices
        </p>
        {plan.description && (
          <p style={{ margin: '12px 0 0', fontSize: 14, color: 'var(--color-surface-700)' }}>
            {plan.description}
          </p>
        )}
      </div>

      <div className="customer-panel">
        <div className="customer-panel-label">How do you want to pay?</div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 12 }}>
          <button
            type="button"
            className="btn btn-primary"
            style={{ justifyContent: 'center' }}
            onClick={() => navigate(`/c/checkout/${plan.id}?method=manual`)}
          >
            Mobile money / bank transfer
          </button>
          <p style={{ margin: 0, fontSize: 12, color: 'var(--color-surface-500)' }}>
            V1.5.1 launch uses manual payment only. Card checkout may return later.
          </p>
        </div>
        <p style={{ margin: '12px 0 0', fontSize: 12, color: 'var(--color-surface-500)' }}>
          Access is granted only after an admin verifies your payment — usually within 24 hours.
        </p>
      </div>
    </div>
  );
}
