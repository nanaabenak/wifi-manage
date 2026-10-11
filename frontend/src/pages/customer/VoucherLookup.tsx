import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Loader2, Wifi } from 'lucide-react';
import api from '../../api/client';
import type { VoucherLookupResult } from '../../types';

function errMessage(err: unknown, fallback: string): string {
  const detail = (err as { response?: { data?: { detail?: { message?: string; code?: string } } } })
    ?.response?.data?.detail;
  if (detail && typeof detail === 'object' && typeof detail.message === 'string') {
    return detail.message;
  }
  return fallback;
}

function formatMb(mb: number | null | undefined): string {
  if (mb == null || Number.isNaN(mb)) return 'Unlimited';
  if (mb >= 1024) return `${(mb / 1024).toFixed(2)} GB`;
  return `${mb.toFixed(0)} MB`;
}

export default function CustomerVoucherLookup() {
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<VoucherLookupResult | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = code.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const res = await api.get<VoucherLookupResult>('/vouchers/lookup', {
        params: { code: trimmed },
      });
      setResult(res.data);
    } catch (err) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      if (status === 429) {
        setError('Too many attempts. Please wait a minute and try again.');
      } else if (status === 404) {
        setError('Voucher not found');
      } else {
        setError(errMessage(err, 'Could not look up this code'));
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="customer-auth-screen">
      <div className="customer-auth-card animate-fade-in" style={{ maxWidth: 420 }}>
        <div className="customer-auth-logo">
          <div className="customer-auth-icon">
            <Wifi size={28} color="#fff" />
          </div>
          <h1>Check voucher usage</h1>
          <p>Already have a code? See quota and remaining data — no account required.</p>
        </div>

        <form onSubmit={submit} className="customer-auth-form">
          <label>
            Voucher code
            <input
              className="field"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="e.g. abcd-efgh"
              autoComplete="off"
              autoCapitalize="off"
              spellCheck={false}
              required
              autoFocus
            />
          </label>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={busy}
            style={{ width: '100%', justifyContent: 'center' }}
          >
            {busy ? <Loader2 size={18} className="animate-spin" /> : null}
            {busy ? 'Checking…' : 'Check usage'}
          </button>
        </form>

        {error && (
          <div
            style={{
              marginTop: 14,
              padding: '10px 12px',
              borderRadius: 10,
              background: '#fef2f2',
              color: '#991b1b',
              fontSize: 14,
            }}
          >
            {error}
          </div>
        )}

        {result && (
          <div className="customer-panel" style={{ marginTop: 14, textAlign: 'left' }}>
            <div className="customer-panel-label">Usage</div>
            <LookupRow label="Status" value={result.status} />
            <LookupRow label="Quota" value={formatMb(result.quota_mb)} />
            <LookupRow label="Used" value={formatMb(result.used_mb)} />
            <LookupRow label="Remaining" value={formatMb(result.remaining_mb)} />
            <LookupRow
              label="Expires"
              value={
                result.expires_at
                  ? new Date(result.expires_at).toLocaleString()
                  : 'Not set'
              }
            />
            <p style={{ margin: '14px 0 0', fontSize: 13, color: 'var(--color-surface-600)' }}>
              Want to manage this online?{' '}
              <Link to="/c/register" className="customer-inline-link" style={{ marginTop: 0 }}>
                Register an account
              </Link>{' '}
              (linking an existing voucher comes later).
            </p>
          </div>
        )}

        <p className="customer-auth-footer" style={{ marginTop: 18 }}>
          <Link to="/c/login">Sign in</Link>
          {' · '}
          <Link to="/c/register">Create account</Link>
          {' · '}
          <Link to="/c/plans">Browse plans</Link>
        </p>
      </div>
    </div>
  );
}

function LookupRow({ label, value }: { label: string; value: string }) {
  return (
    <div
      style={{
        display: 'flex',
        justifyContent: 'space-between',
        gap: 12,
        marginTop: 8,
        fontSize: 14,
      }}
    >
      <span style={{ color: 'var(--color-surface-500)' }}>{label}</span>
      <span style={{ fontWeight: 600, textAlign: 'right' }}>{value}</span>
    </div>
  );
}
