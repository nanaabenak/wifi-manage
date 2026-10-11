import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Loader2, RefreshCw } from 'lucide-react';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { formatDateTime } from '../../utils/formatters';
import { apiError, panelStyle, tableWrapStyle } from './adminUi';

type Sub = {
  id: number;
  customer_id: number;
  plan_id: number;
  service_type: string;
  status: string;
  provisioning_state: string;
  provider_status: string;
  quota_mb: number | null;
  used_mb: string | number;
  remaining_mb: string | number | null;
  max_devices: number;
  starts_at: string | null;
  ends_at: string | null;
  last_error: string | null;
  credentials?: { display_code?: string; auth_kind?: string } | null;
};

const STATUS_FILTERS = [
  { value: '', label: 'All' },
  { value: 'active', label: 'Active' },
  { value: 'pending_provision', label: 'Pending provision' },
  { value: 'quota_exhausted', label: 'Exhausted' },
  { value: 'expired', label: 'Expired' },
  { value: 'revoked', label: 'Revoked' },
];

const ACTIONS: { key: string; path: string; label: string; danger?: boolean }[] = [
  { key: 'activate', path: 'activate', label: 'Activate' },
  { key: 'retry-provision', path: 'retry-provision', label: 'Retry provision' },
  { key: 'enforce', path: 'enforce', label: 'Enforce now' },
  { key: 'force-expire', path: 'force-expire', label: 'Force expire', danger: true },
  { key: 'restore', path: 'restore', label: 'Restore' },
  { key: 'retry-revoke', path: 'retry-revoke', label: 'Retry revoke', danger: true },
];

export default function AdminSubscriptions() {
  const { addToast } = useToast();
  const [params, setParams] = useSearchParams();
  const status = params.get('status') || '';
  const [items, setItems] = useState<Sub[]>([]);
  const [selected, setSelected] = useState<Sub | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get<Sub[]>('/admin/subscriptions', {
        params: status ? { status } : undefined,
      });
      setItems(res.data);
      if (selected) {
        const fresh = res.data.find((s) => s.id === selected.id) || null;
        setSelected(fresh);
      }
    } catch (err) {
      addToast('error', apiError(err, 'Could not load subscriptions'));
    } finally {
      setLoading(false);
    }
  }, [status, selected, addToast]);

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);

  const runAction = async (actionPath: string, label: string) => {
    if (!selected) return;
    setBusy(actionPath);
    setLastResult(null);
    try {
      const res = await api.post(`/admin/subscriptions/${selected.id}/${actionPath}`);
      setLastResult(JSON.stringify(res.data, null, 2));
      addToast('success', `${label} ok`);
      const list = await api.get<Sub[]>('/admin/subscriptions', {
        params: status ? { status } : undefined,
      });
      setItems(list.data);
      setSelected(list.data.find((s) => s.id === selected.id) || null);
    } catch (err) {
      addToast('error', apiError(err, `${label} failed`));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="page animate-fade-in">
      <div className="page-header">
        <div>
          <h1 className="page-title">Subscriptions</h1>
          <p className="page-subtitle">List, inspect, and run admin lifecycle actions</p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={load} disabled={loading}>
          {loading ? <Loader2 size={16} className="animate-spin" /> : <RefreshCw size={16} />}
          Refresh
        </button>
      </div>

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {STATUS_FILTERS.map((f) => (
          <button
            key={f.value || 'all'}
            type="button"
            className={`btn ${status === f.value ? 'btn-primary' : 'btn-secondary'}`}
            style={{ padding: '6px 12px', fontSize: 13 }}
            onClick={() => {
              if (f.value) setParams({ status: f.value });
              else setParams({});
            }}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="admin-split" style={{ display: 'grid', gridTemplateColumns: '1.2fr 0.9fr', gap: 16, alignItems: 'start' }}>
        <div style={tableWrapStyle}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--color-surface-200)' }}>
                <th style={{ padding: 10 }}>ID</th>
                <th style={{ padding: 10 }}>Customer</th>
                <th style={{ padding: 10 }}>Plan</th>
                <th style={{ padding: 10 }}>Status</th>
                <th style={{ padding: 10 }}>Provision</th>
              </tr>
            </thead>
            <tbody>
              {items.length === 0 && (
                <tr>
                  <td colSpan={5} style={{ padding: 20, color: 'var(--color-surface-500)' }}>
                    {loading ? 'Loading…' : 'No subscriptions'}
                  </td>
                </tr>
              )}
              {items.map((s) => (
                <tr
                  key={s.id}
                  onClick={() => setSelected(s)}
                  style={{
                    cursor: 'pointer',
                    background: selected?.id === s.id ? 'var(--color-primary-50)' : undefined,
                    borderBottom: '1px solid var(--color-surface-100)',
                  }}
                >
                  <td style={{ padding: 10 }}>#{s.id}</td>
                  <td style={{ padding: 10 }}>{s.customer_id}</td>
                  <td style={{ padding: 10 }}>{s.plan_id}</td>
                  <td style={{ padding: 10 }}>{s.status}</td>
                  <td style={{ padding: 10 }}>{s.provisioning_state}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div style={panelStyle}>
          {!selected ? (
            <p style={{ margin: 0, color: 'var(--color-surface-500)' }}>Select a subscription</p>
          ) : (
            <>
              <div style={{ fontSize: 18, fontWeight: 700 }}>Subscription #{selected.id}</div>
              <Meta label="Status" value={selected.status} />
              <Meta label="Provisioning" value={selected.provisioning_state} />
              <Meta label="Provider" value={selected.provider_status} />
              <Meta label="Customer" value={String(selected.customer_id)} />
              <Meta label="Plan" value={String(selected.plan_id)} />
              <Meta label="Type" value={selected.service_type} />
              <Meta
                label="Quota"
                value={
                  selected.quota_mb == null
                    ? 'Unlimited'
                    : `${selected.used_mb} / ${selected.quota_mb} MB`
                }
              />
              <Meta label="Starts" value={formatDateTime(selected.starts_at)} />
              <Meta label="Ends" value={formatDateTime(selected.ends_at)} />
              {selected.credentials?.display_code && (
                <Meta label="Credential" value={selected.credentials.display_code} />
              )}
              {selected.last_error && (
                <p style={{ margin: '10px 0 0', fontSize: 12, color: '#b91c1c' }}>{selected.last_error}</p>
              )}

              <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 16 }}>
                {ACTIONS.map((a) => (
                  <button
                    key={a.key}
                    type="button"
                    className={a.danger ? 'btn btn-danger' : 'btn btn-secondary'}
                    style={{ justifyContent: 'center', flex: 'none' }}
                    disabled={busy !== null}
                    onClick={() => runAction(a.path, a.label)}
                  >
                    {busy === a.path ? <Loader2 size={14} className="animate-spin" /> : null}
                    {a.label}
                  </button>
                ))}
              </div>

              {lastResult && (
                <pre
                  style={{
                    marginTop: 12,
                    fontSize: 11,
                    background: 'var(--color-surface-50)',
                    padding: 10,
                    borderRadius: 8,
                    overflow: 'auto',
                    maxHeight: 180,
                  }}
                >
                  {lastResult}
                </pre>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function Meta({ label, value }: { label: string; value: string }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, marginTop: 8, fontSize: 13 }}>
      <span style={{ color: 'var(--color-surface-500)' }}>{label}</span>
      <span style={{ fontWeight: 600, textAlign: 'right' }}>{value}</span>
    </div>
  );
}
