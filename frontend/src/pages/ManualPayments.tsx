import { useCallback, useEffect, useState } from 'react';
import { CheckCircle, XCircle, RefreshCw, Banknote } from 'lucide-react';
import api from '../api/client';
import { useToast } from '../context/ToastContext';
import { formatDateTime } from '../utils/formatters';

type AdminPayment = {
  id: number;
  customer_id: number;
  plan_id: number;
  subscription_id: number | null;
  amount: string | number;
  currency: string;
  method: string;
  status: string;
  transaction_reference: string;
  manual_reference: string | null;
  manual_note: string | null;
  review_note: string | null;
  reviewer_admin_id: number | null;
  reviewed_at: string | null;
  confirmed_at: string | null;
  status_changed_at: string | null;
  created_at: string;
  customer_email: string | null;
  customer_name: string | null;
  plan_code: string | null;
  plan_name: string | null;
};

const STATUS_FILTERS = [
  { value: 'pending', label: 'Pending' },
  { value: '', label: 'All' },
  { value: 'completed', label: 'Completed' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'provisioning_failed', label: 'Provision failed' },
];

export default function ManualPayments() {
  const { addToast } = useToast();
  const [status, setStatus] = useState('pending');
  const [payments, setPayments] = useState<AdminPayment[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<AdminPayment | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [approveNote, setApproveNote] = useState('');
  const [rejectNote, setRejectNote] = useState('');

  const loadList = useCallback(async () => {
    setLoading(true);
    try {
      const params: Record<string, string> = {};
      if (status) params.status = status;
      const res = await api.get<AdminPayment[]>('/admin/payments', { params });
      setPayments(res.data);
      if (selectedId && !res.data.some((p) => p.id === selectedId)) {
        setSelectedId(null);
        setDetail(null);
      }
    } catch {
      addToast('error', 'Could not load payments');
    } finally {
      setLoading(false);
    }
  }, [status, selectedId, addToast]);

  const loadDetail = useCallback(
    async (id: number) => {
      try {
        const res = await api.get<AdminPayment>(`/admin/payments/${id}`);
        setDetail(res.data);
        setSelectedId(id);
        setApproveNote('');
        setRejectNote('');
      } catch {
        addToast('error', 'Could not load payment detail');
      }
    },
    [addToast]
  );

  useEffect(() => {
    loadList();
  }, [status]); // eslint-disable-line react-hooks/exhaustive-deps

  const approve = async () => {
    if (!detail || busy) return;
    setBusy(true);
    try {
      await api.post(`/admin/payments/${detail.id}/approve`, {
        review_note: approveNote.trim() || null,
      });
      addToast('success', `Payment #${detail.id} approved`);
      await loadList();
      await loadDetail(detail.id);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string; error?: string } } })?.response?.data
          ?.detail ||
        (err as { response?: { data?: { error?: string } } })?.response?.data?.error ||
        'Approve failed';
      addToast('error', typeof msg === 'string' ? msg : 'Approve failed');
    } finally {
      setBusy(false);
    }
  };

  const reject = async () => {
    if (!detail || busy) return;
    const reason = rejectNote.trim();
    if (!reason) {
      addToast('error', 'Rejection reason is required');
      return;
    }
    setBusy(true);
    try {
      await api.post(`/admin/payments/${detail.id}/reject`, { review_note: reason });
      addToast('success', `Payment #${detail.id} rejected`);
      await loadList();
      await loadDetail(detail.id);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string; error?: string } } })?.response?.data
          ?.detail ||
        (err as { response?: { data?: { error?: string } } })?.response?.data?.error ||
        'Reject failed';
      addToast('error', typeof msg === 'string' ? msg : 'Reject failed');
    } finally {
      setBusy(false);
    }
  };

  const canReview = detail?.status === 'pending' || detail?.status === 'processing';

  return (
    <div className="page animate-fade-in">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 16 }}>
        <div>
          <h1 className="page-title">Payments</h1>
          <p className="page-subtitle">
            Pending reviews and history. Approve / reject use POST /admin/payments/&#123;id&#125;/approve|reject.
          </p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={() => loadList()} disabled={loading}>
          <RefreshCw size={16} />
          Refresh
        </button>
      </div>

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 20, marginBottom: 16 }}>
        {STATUS_FILTERS.map((f) => (
          <button
            key={f.value || 'all'}
            type="button"
            className={`btn ${status === f.value ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setStatus(f.value)}
            style={{ padding: '6px 12px', fontSize: 13 }}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'minmax(0, 1.2fr) minmax(280px, 0.8fr)',
          gap: 20,
          alignItems: 'start',
        }}
      >
        <div
          style={{
            overflow: 'auto',
            background: '#fff',
            border: '1px solid var(--color-surface-200)',
            borderRadius: 16,
          }}
        >
          <table className="table" style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr>
                <th style={{ textAlign: 'left', padding: 10 }}>ID</th>
                <th style={{ textAlign: 'left', padding: 10 }}>Customer</th>
                <th style={{ textAlign: 'left', padding: 10 }}>Plan</th>
                <th style={{ textAlign: 'left', padding: 10 }}>Amount</th>
                <th style={{ textAlign: 'left', padding: 10 }}>Reference</th>
                <th style={{ textAlign: 'left', padding: 10 }}>Status</th>
                <th style={{ textAlign: 'left', padding: 10 }}>Submitted</th>
              </tr>
            </thead>
            <tbody>
              {payments.length === 0 && (
                <tr>
                  <td colSpan={7} style={{ padding: 24, color: 'var(--color-surface-500)' }}>
                    {loading ? 'Loading…' : 'No manual payments for this filter.'}
                  </td>
                </tr>
              )}
              {payments.map((p) => (
                <tr
                  key={p.id}
                  onClick={() => loadDetail(p.id)}
                  style={{
                    cursor: 'pointer',
                    background:
                      selectedId === p.id ? 'var(--color-primary-50)' : 'transparent',
                  }}
                >
                  <td style={{ padding: 10 }}>#{p.id}</td>
                  <td style={{ padding: 10 }}>
                    <div style={{ fontWeight: 500 }}>{p.customer_name || '—'}</div>
                    <div style={{ fontSize: 12, color: 'var(--color-surface-500)' }}>
                      {p.customer_email}
                    </div>
                  </td>
                  <td style={{ padding: 10 }}>{p.plan_code || p.plan_id}</td>
                  <td style={{ padding: 10 }}>
                    {p.currency} {p.amount}
                  </td>
                  <td style={{ padding: 10, fontFamily: 'ui-monospace, monospace', fontSize: 13 }}>
                    {p.manual_reference || p.transaction_reference}
                  </td>
                  <td style={{ padding: 10 }}>
                    <span
                      style={{
                        display: 'inline-block',
                        padding: '2px 8px',
                        borderRadius: 999,
                        fontSize: 12,
                        fontWeight: 600,
                        background: statusBg(p.status),
                        color: statusFg(p.status),
                      }}
                    >
                      {p.status}
                    </span>
                  </td>
                  <td style={{ padding: 10, fontSize: 13 }}>{formatDateTime(p.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div
          style={{
            padding: 20,
            position: 'sticky',
            top: 16,
            background: '#fff',
            border: '1px solid var(--color-surface-200)',
            borderRadius: 16,
          }}
        >
          {!detail ? (
            <div style={{ color: 'var(--color-surface-500)', textAlign: 'center', padding: 32 }}>
              <Banknote size={32} style={{ margin: '0 auto 12px', opacity: 0.5 }} />
              Select a payment to review
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <div>
                <div style={{ fontSize: 12, color: 'var(--color-surface-500)' }}>Payment</div>
                <div style={{ fontSize: 18, fontWeight: 700 }}>#{detail.id}</div>
              </div>

              <Field label="Status" value={detail.status} />
              <Field label="Customer" value={`${detail.customer_name || '—'} (${detail.customer_email || '—'})`} />
              <Field label="Plan" value={`${detail.plan_name || '—'} (${detail.plan_code || detail.plan_id})`} />
              <Field label="Amount" value={`${detail.currency} ${detail.amount}`} />
              <Field label="Reference" value={detail.manual_reference || detail.transaction_reference} />
              <Field label="Customer note" value={detail.manual_note || '—'} />
              <Field label="Submitted" value={formatDateTime(detail.created_at)} />
              {detail.reviewer_admin_id != null && (
                <>
                  <Field label="Reviewed by admin #" value={String(detail.reviewer_admin_id)} />
                  <Field label="Reviewed at" value={detail.reviewed_at ? formatDateTime(detail.reviewed_at) : '—'} />
                  <Field label="Review note" value={detail.review_note || '—'} />
                </>
              )}

              {canReview && (
                <>
                  <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13 }}>
                    Approve note (optional)
                    <input
                      className="field"
                      value={approveNote}
                      onChange={(e) => setApproveNote(e.target.value)}
                      placeholder="e.g. MoMo statement matches"
                    />
                  </label>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={approve}
                    disabled={busy}
                    style={{ justifyContent: 'center' }}
                  >
                    <CheckCircle size={16} />
                    Approve & provision
                  </button>

                  <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13 }}>
                    Reject reason (required)
                    <textarea
                      className="field"
                      rows={3}
                      value={rejectNote}
                      onChange={(e) => setRejectNote(e.target.value)}
                      placeholder="Why this payment is being rejected"
                    />
                  </label>
                  <button
                    type="button"
                    className="btn btn-danger"
                    onClick={reject}
                    disabled={busy}
                    style={{ justifyContent: 'center', flex: 'none' }}
                  >
                    <XCircle size={16} />
                    Reject
                  </button>
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div style={{ fontSize: 11, textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--color-surface-500)' }}>
        {label}
      </div>
      <div style={{ fontSize: 14, marginTop: 2, wordBreak: 'break-word' }}>{value}</div>
    </div>
  );
}

function statusBg(status: string): string {
  if (status === 'pending' || status === 'processing') return '#fef3c7';
  if (status === 'completed' || status === 'verified') return '#d1fae5';
  if (status === 'rejected' || status === 'failed') return '#fee2e2';
  return 'var(--color-primary-100)';
}

function statusFg(status: string): string {
  if (status === 'pending' || status === 'processing') return '#92400e';
  if (status === 'completed' || status === 'verified') return '#065f46';
  if (status === 'rejected' || status === 'failed') return '#991b1b';
  return 'var(--color-primary-800)';
}
