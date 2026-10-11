import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { RefreshCw, Loader2 } from 'lucide-react';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { formatDateTime } from '../../utils/formatters';
import { apiError, money, panelStyle } from './adminUi';

type Customer = { id: number; email: string; status: string };
type Sub = { id: number; status: string; customer_id: number };
type Payment = { id: number; status: string; amount: string | number; currency: string; method: string };
type AccountingDash = {
  outstanding_payable: number;
  open_obligation_count: number;
  next_obligation_id: number | null;
};
type JobStatus = {
  job_name: string;
  last_attempt_status: string | null;
  last_success_at: string | null;
  last_error: string | null;
};

export default function AdminOverview() {
  const { addToast } = useToast();
  const [loading, setLoading] = useState(true);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [subs, setSubs] = useState<Sub[]>([]);
  const [payments, setPayments] = useState<Payment[]>([]);
  const [accounting, setAccounting] = useState<AccountingDash | null>(null);
  const [jobs, setJobs] = useState<JobStatus[]>([]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [c, s, p, a, j] = await Promise.all([
        api.get<Customer[]>('/admin/customers'),
        api.get<Sub[]>('/admin/subscriptions'),
        api.get<Payment[]>('/admin/payments'),
        api.get<AccountingDash>('/admin/accounting/dashboard'),
        api.get<JobStatus[]>('/admin/jobs'),
      ]);
      setCustomers(c.data);
      setSubs(s.data);
      setPayments(p.data);
      setAccounting(a.data);
      setJobs(j.data);
    } catch (err) {
      addToast('error', apiError(err, 'Could not load overview'));
    } finally {
      setLoading(false);
    }
  }, [addToast]);

  useEffect(() => {
    load();
  }, [load]);

  const activeCustomers = customers.filter((c) => c.status === 'active').length;
  const byStatus = (status: string) => subs.filter((s) => s.status === status).length;
  const pendingPayments = payments.filter((p) => p.status === 'pending' || p.status === 'processing');
  const completedRevenue = payments
    .filter((p) => ['completed', 'verified', 'provisioning', 'provisioning_failed'].includes(p.status))
    .reduce((sum, p) => sum + Number(p.amount || 0), 0);

  const syncJob = jobs.find((j) => j.job_name.includes('sta') || j.job_name.includes('sync'));

  return (
    <div className="page animate-fade-in">
      <div className="page-header">
        <div>
          <h1 className="page-title">Overview</h1>
          <p className="page-subtitle">Live snapshot from admin APIs — no mock data</p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={load} disabled={loading}>
          {loading ? <Loader2 size={16} className="animate-spin" /> : <RefreshCw size={16} />}
          Refresh
        </button>
      </div>

      {loading && customers.length === 0 ? (
        <div style={panelStyle}>Loading…</div>
      ) : (
        <>
          <div className="stat-grid">
            <Stat label="Active customers" value={String(activeCustomers)} href="/customers" />
            <Stat label="Active subscriptions" value={String(byStatus('active'))} href="/subscriptions" />
            <Stat label="Expired" value={String(byStatus('expired'))} href="/subscriptions?status=expired" />
            <Stat
              label="Quota exhausted"
              value={String(byStatus('quota_exhausted'))}
              href="/subscriptions?status=quota_exhausted"
            />
            <Stat
              label="Pending payments"
              value={String(pendingPayments.length)}
              href="/payments"
              accent="warning"
            />
            <Stat
              label="Verified revenue*"
              value={money(completedRevenue)}
              href="/payments"
              hint="Sum of verified+ payments"
            />
            <Stat
              label="Owner payable"
              value={money(accounting?.outstanding_payable ?? 0)}
              href="/accounting"
              accent="primary"
            />
            <Stat
              label="Open obligations"
              value={String(accounting?.open_obligation_count ?? 0)}
              href="/accounting"
            />
          </div>

          <div className="admin-split" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
            <div style={panelStyle}>
              <div style={{ fontWeight: 700, marginBottom: 10 }}>Pending approvals</div>
              {pendingPayments.length === 0 && (
                <p style={{ margin: 0, fontSize: 14, color: 'var(--color-surface-500)' }}>
                  No pending payments.
                </p>
              )}
              {pendingPayments.slice(0, 8).map((p) => (
                <Link
                  key={p.id}
                  to="/payments"
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    padding: '8px 0',
                    borderTop: '1px solid var(--color-surface-100)',
                    textDecoration: 'none',
                    color: 'inherit',
                    fontSize: 14,
                  }}
                >
                  <span>
                    #{p.id} · {p.method}
                  </span>
                  <span style={{ fontWeight: 600 }}>{money(p.amount, p.currency)}</span>
                </Link>
              ))}
              <Link to="/payments" style={{ display: 'inline-block', marginTop: 12, fontSize: 13, fontWeight: 600, color: 'var(--color-primary-700)' }}>
                Open payments →
              </Link>
            </div>

            <div style={panelStyle}>
              <div style={{ fontWeight: 700, marginBottom: 10 }}>Jobs / Ruijie sync health</div>
              {jobs.length === 0 && (
                <p style={{ margin: 0, fontSize: 14, color: 'var(--color-surface-500)' }}>No jobs registered.</p>
              )}
              {jobs.slice(0, 6).map((j) => (
                <div
                  key={j.job_name}
                  style={{
                    padding: '8px 0',
                    borderTop: '1px solid var(--color-surface-100)',
                    fontSize: 13,
                  }}
                >
                  <div style={{ fontWeight: 600 }}>{j.job_name}</div>
                  <div style={{ color: 'var(--color-surface-500)' }}>
                    last: {j.last_attempt_status || '—'}
                    {j.last_success_at ? ` · ok ${formatDateTime(j.last_success_at)}` : ''}
                  </div>
                  {j.last_error && (
                    <div style={{ color: '#b91c1c', marginTop: 2 }}>{j.last_error}</div>
                  )}
                </div>
              ))}
              {syncJob && (
                <p style={{ margin: '10px 0 0', fontSize: 12, color: 'var(--color-surface-500)' }}>
                  STA/sync job: <strong>{syncJob.job_name}</strong>
                </p>
              )}
              <Link to="/jobs" style={{ display: 'inline-block', marginTop: 12, fontSize: 13, fontWeight: 600, color: 'var(--color-primary-700)' }}>
                Job console →
              </Link>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

function Stat({
  label,
  value,
  href,
  hint,
  accent,
}: {
  label: string;
  value: string;
  href: string;
  hint?: string;
  accent?: 'warning' | 'primary';
}) {
  return (
    <Link to={href} className="stat-card" style={{ textDecoration: 'none', color: 'inherit' }}>
      <div
        className={`stat-card-accent ${
          accent === 'warning' ? 'bg-amber-400' : accent === 'primary' ? 'bg-primary-500' : 'bg-surface-300'
        }`}
      />
      <div className="stat-card-label">{label}</div>
      <div className="stat-card-value">{value}</div>
      {hint && <div style={{ fontSize: 11, color: 'var(--color-surface-400)', marginTop: 4 }}>{hint}</div>}
    </Link>
  );
}
