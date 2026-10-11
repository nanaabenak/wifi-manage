import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import type { CustomerPayment, ManualPaymentInstructions, Plan } from '../../types';
import { formatPlanPrice } from '../../features/checkout/planFormat';

function errMessage(err: unknown, fallback: string): string {
  const detail = (err as { response?: { data?: { detail?: unknown; error?: string } } })
    ?.response?.data;
  if (typeof detail?.detail === 'string') return detail.detail;
  if (typeof detail?.error === 'string') return detail.error;
  return fallback;
}

export default function CustomerCheckout() {
  const { planId } = useParams();
  const [params] = useSearchParams();
  // V1.5.1 launch: manual is the primary path; Paystack only if explicitly requested
  const method = params.get('method') === 'paystack' ? 'paystack' : 'manual';
  const navigate = useNavigate();
  const { addToast } = useToast();

  const [plan, setPlan] = useState<Plan | null>(null);
  const [instructions, setInstructions] = useState<ManualPaymentInstructions | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [reference, setReference] = useState('');
  const [note, setNote] = useState('');
  const [customCode, setCustomCode] = useState('');

  const id = Number(planId);
  const idempotencyKey = useMemo(
    () => `web-${method}-${id}-${Date.now()}`,
    // new key per mount so retries after failure are fresh; success uses returned payment
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [method, id]
  );

  const paymentNumber =
    instructions?.payment_number ||
    instructions?.momo_number ||
    instructions?.account_number ||
    null;
  const paymentProvider =
    instructions?.payment_provider || instructions?.momo_name || null;
  const slaHours = instructions?.delivery_sla_hours ?? 24;

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const plansRes = await api.get<Plan[]>('/plans');
        if (cancelled) return;
        const found = plansRes.data.find((p) => p.id === id) ?? null;
        setPlan(found);
        if (!found) {
          setLoading(false);
          return;
        }
        if (method === 'manual') {
          const inst = await api.get<ManualPaymentInstructions>('/payments/manual/instructions');
          if (!cancelled) setInstructions(inst.data);
        }
      } catch {
        if (!cancelled) addToast('error', 'Could not load checkout');
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [id, method, addToast]);

  const startPaystack = async () => {
    if (!plan || busy) return;
    setBusy(true);
    try {
      const res = await api.post<CustomerPayment>('/payments/paystack/initialize', {
        plan_id: plan.id,
        idempotency_key: idempotencyKey,
        callback_url: `${window.location.origin}/c/payments/return`,
      });
      const url = res.data.authorization_url;
      if (!url) {
        addToast('error', 'Paystack did not return a checkout URL');
        navigate(`/c/payments/status/${res.data.id}`, { replace: true });
        return;
      }
      window.location.assign(url);
    } catch (err) {
      addToast('error', errMessage(err, 'Could not start Paystack payment'));
      setBusy(false);
    }
  };

  const submitManual = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!plan || busy) return;
    const ref = reference.trim();
    if (!ref) {
      addToast('error', 'Enter your MoMo / bank transfer reference');
      return;
    }
    setBusy(true);
    try {
      const body: Record<string, unknown> = {
        plan_id: plan.id,
        manual_reference: ref,
        manual_note: note.trim() || undefined,
        idempotency_key: idempotencyKey,
      };
      if (plan.allow_custom_voucher_code && customCode.trim()) {
        body.custom_code_requested = customCode.trim();
      }
      const res = await api.post<CustomerPayment>('/payments/manual', body);
      addToast('success', 'Submitted — pending admin approval');
      navigate(`/c/payments/status/${res.data.id}`, { replace: true });
    } catch (err) {
      addToast('error', errMessage(err, 'Could not submit payment'));
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="customer-page">
        <div className="customer-panel" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Loader2 size={18} className="animate-spin" />
          Loading checkout…
        </div>
      </div>
    );
  }

  if (!plan) {
    return (
      <div className="customer-page">
        <div className="customer-panel">Plan not found.</div>
        <Link to="/c/plans" className="customer-inline-link">
          Back to plans
        </Link>
      </div>
    );
  }

  return (
    <div className="customer-page animate-fade-in">
      <Link
        to={`/c/plans/${plan.id}`}
        className="customer-inline-link"
        style={{ marginTop: 0, marginBottom: 12 }}
      >
        ← {plan.name}
      </Link>
      <h1 className="customer-page-title">
        {method === 'manual' ? 'Mobile money payment' : 'Paystack'}
      </h1>
      <p className="customer-page-sub">
        {formatPlanPrice(plan)} · {plan.name}
      </p>

      {method === 'paystack' && (
        <div className="customer-panel">
          <p style={{ margin: 0, fontSize: 14, color: 'var(--color-surface-600)' }}>
            You will be redirected to Paystack&apos;s official checkout. After paying, we verify the
            charge on our servers — the redirect alone does not activate access.
          </p>
          <button
            type="button"
            className="btn btn-primary"
            style={{ width: '100%', justifyContent: 'center', marginTop: 16 }}
            disabled={busy}
            onClick={startPaystack}
          >
            {busy ? <Loader2 size={18} className="animate-spin" /> : null}
            {busy ? 'Starting…' : 'Continue to Paystack'}
          </button>
        </div>
      )}

      {method === 'manual' && (
        <>
          <div className="customer-panel" style={{ marginBottom: 12 }}>
            <div className="customer-panel-label">
              {instructions?.title || 'Send payment to'}
            </div>

            {paymentNumber ? (
              <div
                style={{
                  marginTop: 12,
                  padding: '14px 16px',
                  borderRadius: 12,
                  background: 'var(--color-primary-50, #eef2ff)',
                  border: '1px solid var(--color-primary-200, #c7d2fe)',
                }}
              >
                {paymentProvider && (
                  <div
                    style={{
                      fontSize: 12,
                      fontWeight: 600,
                      color: 'var(--color-surface-500)',
                      textTransform: 'uppercase',
                      letterSpacing: '0.04em',
                    }}
                  >
                    {paymentProvider}
                  </div>
                )}
                <div
                  style={{
                    marginTop: 4,
                    fontSize: 13,
                    color: 'var(--color-surface-600)',
                  }}
                >
                  Mobile money number
                </div>
                <div
                  style={{
                    marginTop: 2,
                    fontSize: 26,
                    fontWeight: 700,
                    letterSpacing: '0.02em',
                    fontVariantNumeric: 'tabular-nums',
                  }}
                >
                  {paymentNumber}
                </div>
                <p style={{ margin: '8px 0 0', fontSize: 13, color: 'var(--color-surface-600)' }}>
                  Send exactly {formatPlanPrice(plan)} to this number.
                </p>
              </div>
            ) : (
              <p style={{ margin: '10px 0 0', fontSize: 14, color: '#92400e' }}>
                Payment number is not configured yet. Contact support before transferring.
              </p>
            )}

            {(instructions?.bank_name || instructions?.account_number) && (
              <div style={{ marginTop: 12, fontSize: 14, color: 'var(--color-surface-700)' }}>
                {instructions.bank_name && <Row label="Bank" value={instructions.bank_name} />}
                {instructions.account_name && (
                  <Row label="Account name" value={instructions.account_name} />
                )}
                {instructions.account_number &&
                  instructions.account_number !== paymentNumber && (
                    <Row label="Account number" value={instructions.account_number} />
                  )}
              </div>
            )}

            {instructions?.instructions && (
              <p style={{ margin: '12px 0 0', lineHeight: 1.45, fontSize: 14 }}>
                {instructions.instructions}
              </p>
            )}

            <p
              style={{
                margin: '12px 0 0',
                fontSize: 13,
                fontWeight: 600,
                color: '#92400e',
                background: '#fef3c7',
                padding: '10px 12px',
                borderRadius: 10,
                lineHeight: 1.45,
              }}
            >
              Delivery of your voucher or account may take up to {slaHours} hours after payment is
              received. Submitting below does not activate access until an admin approves.
            </p>
          </div>

          <form
            onSubmit={submitManual}
            className="customer-panel"
            style={{ display: 'flex', flexDirection: 'column', gap: 12 }}
          >
            <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13 }}>
              Payment reference / proof
              <input
                className="field"
                value={reference}
                onChange={(e) => setReference(e.target.value)}
                placeholder="e.g. MoMo transaction ID"
                required
                autoComplete="off"
              />
            </label>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13 }}>
              Note (optional)
              <textarea
                className="field"
                rows={2}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Sender name, time, etc."
              />
            </label>
            {plan.allow_custom_voucher_code && (
              <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13 }}>
                Preferred voucher code (optional)
                <input
                  className="field"
                  value={customCode}
                  onChange={(e) => setCustomCode(e.target.value)}
                  placeholder="Only if the plan allows it"
                />
              </label>
            )}
            <button
              type="submit"
              className="btn btn-primary"
              disabled={busy || !paymentNumber}
              style={{ justifyContent: 'center' }}
            >
              {busy ? <Loader2 size={18} className="animate-spin" /> : null}
              {busy ? 'Submitting…' : 'Submit for review'}
            </button>
          </form>
        </>
      )}
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, marginTop: 6 }}>
      <span style={{ color: 'var(--color-surface-500)' }}>{label}</span>
      <span style={{ fontWeight: 600, textAlign: 'right' }}>{value}</span>
    </div>
  );
}
