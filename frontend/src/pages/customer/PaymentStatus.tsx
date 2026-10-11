import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Loader2, RefreshCw } from 'lucide-react';
import api from '../../api/client';
import PurchaseStatusBanner from '../../components/customer/PurchaseStatusBanner';
import { purchaseStatusFromApi } from '../../features/checkout/purchaseStatus';
import type { CustomerPayment, CustomerSubscription, Plan } from '../../types';
import { formatDateTime } from '../../utils/formatters';
import { formatPlanPrice } from '../../features/checkout/planFormat';

const POLL_MS = 4000;

export default function CustomerPaymentStatus() {
  const { paymentId } = useParams();
  const id = Number(paymentId);
  const [payment, setPayment] = useState<CustomerPayment | null>(null);
  const [subscription, setSubscription] = useState<CustomerSubscription | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    if (!Number.isFinite(id)) {
      setError('Invalid payment');
      setLoading(false);
      return;
    }
    const [paymentsRes, subsRes, plansRes] = await Promise.all([
      api.get<CustomerPayment[]>('/payments/me'),
      api.get<CustomerSubscription[]>('/subscriptions/me'),
      api.get<Plan[]>('/plans').catch(() => ({ data: [] as Plan[] })),
    ]);
    const found = paymentsRes.data.find((p) => p.id === id) ?? null;
    if (!found) {
      setError('Payment not found.');
      setPayment(null);
      setSubscription(null);
      setLoading(false);
      return;
    }
    setPayment(found);
    setError(null);
    const sub =
      (found.subscription_id
        ? subsRes.data.find((s) => s.id === found.subscription_id)
        : undefined) ??
      subsRes.data.find((s) => s.plan_id === found.plan_id && s.status === 'active') ??
      null;
    setSubscription(sub);
    setPlan(plansRes.data.find((p) => p.id === found.plan_id) ?? null);
    setLoading(false);
  }, [id]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        await refresh();
      } catch {
        if (!cancelled) {
          setError('Could not load payment status.');
          setLoading(false);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [refresh]);

  const view = purchaseStatusFromApi(payment?.status, subscription?.status);

  useEffect(() => {
    if (!payment || !view.poll) return;
    const t = window.setInterval(() => {
      refresh().catch(() => undefined);
    }, POLL_MS);
    return () => window.clearInterval(t);
  }, [payment, view.poll, refresh]);

  if (loading) {
    return (
      <div className="customer-page">
        <div className="customer-panel" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Loader2 size={18} className="animate-spin" />
          Loading status…
        </div>
      </div>
    );
  }

  if (error || !payment) {
    return (
      <div className="customer-page animate-fade-in">
        <h1 className="customer-page-title">Payment status</h1>
        <div className="customer-panel">{error || 'Not found'}</div>
        <Link to="/c/payments" className="customer-inline-link">
          Payment history
        </Link>
      </div>
    );
  }

  return (
    <div className="customer-page animate-fade-in">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 }}>
        <div>
          <h1 className="customer-page-title">Payment status</h1>
          <p className="customer-page-sub">
            {plan ? plan.name : `Plan #${payment.plan_id}`} · {payment.currency}{' '}
            {payment.amount}
          </p>
        </div>
        <button
          type="button"
          className="btn btn-secondary"
          style={{ flex: 'none', padding: '8px 10px' }}
          onClick={() => refresh()}
          aria-label="Refresh status"
        >
          <RefreshCw size={16} />
        </button>
      </div>

      <PurchaseStatusBanner view={view} apiStatus={payment.status} />

      {view.key === 'payment_pending' && payment.method === 'manual' && (
        <div
          className="customer-panel"
          style={{
            marginTop: 12,
            background: '#fef3c7',
            borderColor: '#f59e0b55',
          }}
        >
          <div className="customer-panel-label">What happens next</div>
          <p style={{ margin: '8px 0 0', fontSize: 14, lineHeight: 1.5, color: '#92400e' }}>
            Your payment is pending admin approval. Expect your voucher or account within 24 hours
            after payment is received. You do not have network access yet.
          </p>
        </div>
      )}

      <div className="customer-panel" style={{ marginTop: 12 }}>
        <div className="customer-panel-label">Details</div>
        <DetailRow label="Method" value={payment.method} />
        <DetailRow label="Reference" value={payment.transaction_reference} />
        {payment.manual_reference && payment.method === 'manual' && (
          <DetailRow label="Your proof" value={payment.manual_reference} />
        )}
        <DetailRow label="Submitted" value={formatDateTime(payment.created_at)} />
        {plan && <DetailRow label="Amount" value={formatPlanPrice(plan)} />}
        {subscription && (
          <DetailRow
            label="Subscription"
            value={`#${subscription.id} · ${subscription.status}`}
          />
        )}
        {view.key === 'provisioning_failed' && subscription?.last_error && (
          <p style={{ margin: '10px 0 0', fontSize: 13, color: '#991b1b' }}>
            {subscription.last_error}
          </p>
        )}
      </div>

      {view.poll && (
        <p style={{ marginTop: 12, fontSize: 12, color: 'var(--color-surface-500)' }}>
          Refreshing automatically while this status can still change…
        </p>
      )}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 16 }}>
        {view.key === 'active' && (
          <Link to="/c/subscription" className="btn btn-primary" style={{ justifyContent: 'center', textDecoration: 'none' }}>
            Go to Access
          </Link>
        )}
        {(view.key === 'payment_failed' || view.key === 'payment_rejected') && (
          <Link to="/c/plans" className="btn btn-primary" style={{ justifyContent: 'center', textDecoration: 'none' }}>
            Try another plan
          </Link>
        )}
        <Link to="/c/payments" className="customer-inline-link">
          Payment history
        </Link>
      </div>
    </div>
  );
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, marginTop: 8, fontSize: 14 }}>
      <span style={{ color: 'var(--color-surface-500)' }}>{label}</span>
      <span style={{ fontWeight: 600, textAlign: 'right', wordBreak: 'break-word' }}>{value}</span>
    </div>
  );
}
