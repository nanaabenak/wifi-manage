import { useCallback, useEffect, useState } from 'react';
import { Loader2, RefreshCw } from 'lucide-react';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { formatDateTime } from '../../utils/formatters';
import { apiError, money, panelStyle, tableWrapStyle } from './adminUi';

type Dash = {
  outstanding_payable: number;
  open_obligation_count: number;
  next_obligation_id: number | null;
};

type Obligation = {
  id: number;
  payment_id: number;
  customer_id: number;
  subscription_id: number | null;
  gross_amount: string | number;
  owner_share_amount: string | number;
  allocated_amount: string | number;
  status: string;
  opened_at: string;
};

type Payout = {
  id: number;
  amount: string | number;
  currency: string;
  paid_at: string;
  method_note: string | null;
  note: string | null;
  admin_id: number;
};

export default function AdminAccounting() {
  const { addToast } = useToast();
  const [dash, setDash] = useState<Dash | null>(null);
  const [obligations, setObligations] = useState<Obligation[]>([]);
  const [payouts, setPayouts] = useState<Payout[]>([]);
  const [oblStatus, setOblStatus] = useState('');
  const [loading, setLoading] = useState(true);
  const [amount, setAmount] = useState('');
  const [methodNote, setMethodNote] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [detail, setDetail] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [d, o, p] = await Promise.all([
        api.get<Dash>('/admin/accounting/dashboard'),
        api.get<Obligation[]>('/admin/accounting/obligations', {
          params: oblStatus ? { status: oblStatus } : undefined,
        }),
        api.get<Payout[]>('/admin/accounting/payouts'),
      ]);
      setDash(d.data);
      setObligations(o.data);
      setPayouts(p.data);
    } catch (err) {
      addToast('error', apiError(err, 'Could not load accounting'));
    } finally {
      setLoading(false);
    }
  }, [oblStatus, addToast]);

  useEffect(() => {
    load();
  }, [load]);

  const recordPayout = async (e: React.FormEvent) => {
    e.preventDefault();
    const n = Number(amount);
    if (!(n > 0)) {
      addToast('error', 'Enter a positive amount');
      return;
    }
    setBusy(true);
    try {
      await api.post('/admin/accounting/payouts', {
        amount: n.toFixed(2),
        method_note: methodNote || undefined,
        note: note || undefined,
      });
      addToast('success', 'Payout recorded (FIFO allocation)');
      setAmount('');
      setMethodNote('');
      setNote('');
      await load();
    } catch (err) {
      addToast('error', apiError(err, 'Payout failed'));
    } finally {
      setBusy(false);
    }
  };

  const openPayout = async (id: number) => {
    try {
      const res = await api.get(`/admin/accounting/payouts/${id}`);
      setDetail(JSON.stringify(res.data, null, 2));
    } catch (err) {
      addToast('error', apiError(err, 'Could not load payout'));
    }
  };

  return (
    <div className="page animate-fade-in">
      <div className="page-header">
        <div>
          <h1 className="page-title">Accounting</h1>
          <p className="page-subtitle">Owner obligations and FIFO payouts</p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={load} disabled={loading}>
          {loading ? <Loader2 size={16} className="animate-spin" /> : <RefreshCw size={16} />}
          Refresh
        </button>
      </div>

      <div className="stat-grid">
        <div className="stat-card">
          <div className="stat-card-accent bg-primary-500" />
          <div className="stat-card-label">Outstanding payable</div>
          <div className="stat-card-value">{money(dash?.outstanding_payable ?? 0)}</div>
        </div>
        <div className="stat-card">
          <div className="stat-card-accent bg-surface-300" />
          <div className="stat-card-label">Open obligations</div>
          <div className="stat-card-value">{dash?.open_obligation_count ?? 0}</div>
        </div>
        <div className="stat-card">
          <div className="stat-card-accent bg-surface-300" />
          <div className="stat-card-label">Next obligation</div>
          <div className="stat-card-value">
            {dash?.next_obligation_id != null ? `#${dash.next_obligation_id}` : '—'}
          </div>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
        <div>
          <div style={{ display: 'flex', gap: 8, marginBottom: 10, flexWrap: 'wrap' }}>
            {['', 'open', 'partial', 'settled'].map((s) => (
              <button
                key={s || 'all'}
                type="button"
                className={`btn ${oblStatus === s ? 'btn-primary' : 'btn-secondary'}`}
                style={{ padding: '6px 10px', fontSize: 12 }}
                onClick={() => setOblStatus(s)}
              >
                {s || 'all'}
              </button>
            ))}
          </div>
          <div style={tableWrapStyle}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--color-surface-200)' }}>
                  <th style={{ padding: 10 }}>ID</th>
                  <th style={{ padding: 10 }}>Share</th>
                  <th style={{ padding: 10 }}>Allocated</th>
                  <th style={{ padding: 10 }}>Status</th>
                </tr>
              </thead>
              <tbody>
                {obligations.map((o) => (
                  <tr key={o.id} style={{ borderBottom: '1px solid var(--color-surface-100)' }}>
                    <td style={{ padding: 10 }}>#{o.id}</td>
                    <td style={{ padding: 10 }}>{money(o.owner_share_amount)}</td>
                    <td style={{ padding: 10 }}>{money(o.allocated_amount)}</td>
                    <td style={{ padding: 10 }}>{o.status}</td>
                  </tr>
                ))}
                {obligations.length === 0 && (
                  <tr>
                    <td colSpan={4} style={{ padding: 16, color: 'var(--color-surface-500)' }}>
                      No obligations
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div>
          <form onSubmit={recordPayout} style={{ ...panelStyle, marginBottom: 12 }}>
            <div style={{ fontWeight: 700, marginBottom: 10 }}>Record payout</div>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13, marginBottom: 8 }}>
              Amount
              <input className="field" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="40.00" />
            </label>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13, marginBottom: 8 }}>
              Method note
              <input className="field" value={methodNote} onChange={(e) => setMethodNote(e.target.value)} />
            </label>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13, marginBottom: 8 }}>
              Note
              <input className="field" value={note} onChange={(e) => setNote(e.target.value)} />
            </label>
            <button type="submit" className="btn btn-primary" disabled={busy} style={{ width: '100%', justifyContent: 'center' }}>
              {busy ? <Loader2 size={16} className="animate-spin" /> : null}
              Allocate FIFO
            </button>
          </form>

          <div style={tableWrapStyle}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--color-surface-200)' }}>
                  <th style={{ padding: 10 }}>Payout</th>
                  <th style={{ padding: 10 }}>Amount</th>
                  <th style={{ padding: 10 }}>When</th>
                </tr>
              </thead>
              <tbody>
                {payouts.map((p) => (
                  <tr
                    key={p.id}
                    onClick={() => openPayout(p.id)}
                    style={{ cursor: 'pointer', borderBottom: '1px solid var(--color-surface-100)' }}
                  >
                    <td style={{ padding: 10 }}>#{p.id}</td>
                    <td style={{ padding: 10 }}>{money(p.amount, p.currency)}</td>
                    <td style={{ padding: 10 }}>{formatDateTime(p.paid_at)}</td>
                  </tr>
                ))}
                {payouts.length === 0 && (
                  <tr>
                    <td colSpan={3} style={{ padding: 16, color: 'var(--color-surface-500)' }}>
                      No payouts
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          {detail && (
            <pre style={{ marginTop: 10, fontSize: 11, background: '#fff', border: '1px solid var(--color-surface-200)', borderRadius: 12, padding: 12, overflow: 'auto' }}>
              {detail}
            </pre>
          )}
        </div>
      </div>
    </div>
  );
}
