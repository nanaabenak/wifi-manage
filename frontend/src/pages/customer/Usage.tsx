import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Loader2, RefreshCw } from 'lucide-react';
import api from '../../api/client';
import AccessCutoffBanner from '../../components/customer/AccessCutoffBanner';
import DeviceList from '../../components/customer/DeviceList';
import QuotaMeter from '../../components/customer/QuotaMeter';
import { useToast } from '../../context/ToastContext';
import {
  cutoffViewFromAccess,
  expiryLabel,
  pickFocusSubscription,
} from '../../features/usage/usageView';
import type {
  AccessState,
  CustomerSubscription,
  SubscriptionDevice,
  UsageSnapshot,
  UsageSummary,
} from '../../types';
import { formatDateTime } from '../../utils/formatters';

function errMessage(err: unknown, fallback: string): string {
  const detail = (err as { response?: { data?: { detail?: unknown; error?: string } } })
    ?.response?.data;
  if (typeof detail?.detail === 'string') return detail.detail;
  if (typeof detail?.error === 'string') return detail.error;
  return fallback;
}

export default function CustomerUsage() {
  const { addToast } = useToast();
  const [sub, setSub] = useState<CustomerSubscription | null>(null);
  const [summary, setSummary] = useState<UsageSummary | null>(null);
  const [access, setAccess] = useState<AccessState | null>(null);
  const [devices, setDevices] = useState<SubscriptionDevice[]>([]);
  const [snapshots, setSnapshots] = useState<UsageSnapshot[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(async () => {
    const subsRes = await api.get<CustomerSubscription[]>('/subscriptions/me');
    const focus = pickFocusSubscription(subsRes.data);
    setSub(focus);
    if (!focus) {
      setSummary(null);
      setAccess(null);
      setDevices([]);
      setSnapshots([]);
      setLoading(false);
      return;
    }
    const sid = focus.id;
    const [sumRes, accessRes, devRes, snapRes] = await Promise.all([
      api.get<UsageSummary>(`/usage/subscription/${sid}/summary`),
      api.get<AccessState>(`/subscriptions/${sid}/access`).catch(() => ({ data: null })),
      api.get<SubscriptionDevice[]>(`/devices/subscription/${sid}`),
      api.get<UsageSnapshot[]>(`/usage/subscription/${sid}/snapshots`).catch(() => ({
        data: [] as UsageSnapshot[],
      })),
    ]);
    setSummary(sumRes.data);
    setAccess(accessRes.data);
    setDevices(devRes.data);
    setSnapshots(snapRes.data.slice(0, 8));
    setLoading(false);
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        await load();
      } catch {
        if (!cancelled) {
          setError('Could not load usage.');
          setLoading(false);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [load]);

  const disconnect = async (deviceId: number) => {
    if (!sub) return;
    setBusyId(deviceId);
    try {
      const res = await api.post<SubscriptionDevice>(
        `/devices/subscription/${sub.id}/${deviceId}/disconnect`
      );
      setDevices((prev) => prev.map((d) => (d.id === deviceId ? res.data : d)));
      addToast(
        'info',
        access?.client_disconnect_supported
          ? 'Disconnect requested'
          : 'Disconnect requested — instant kick may be unavailable on the network'
      );
      await load();
    } catch (err) {
      addToast('error', errMessage(err, 'Could not disconnect device'));
    } finally {
      setBusyId(null);
    }
  };

  if (loading) {
    return (
      <div className="customer-page">
        <div className="customer-panel" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Loader2 size={18} className="animate-spin" />
          Loading usage…
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="customer-page">
        <div className="customer-panel">{error}</div>
      </div>
    );
  }

  if (!sub) {
    return (
      <div className="customer-page animate-fade-in">
        <h1 className="customer-page-title">Usage</h1>
        <div className="customer-panel">
          No subscription yet.{' '}
          <Link to="/c/plans" className="customer-inline-link" style={{ marginTop: 0 }}>
            Browse plans
          </Link>
        </div>
      </div>
    );
  }

  const cutoff = cutoffViewFromAccess(access, sub);
  const ends = expiryLabel(access?.ends_at || sub.ends_at);
  const maxDevices = access?.device_slots ?? sub.max_devices ?? 2;

  return (
    <div className="customer-page animate-fade-in">
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, alignItems: 'flex-start' }}>
        <div>
          <h1 className="customer-page-title">Usage</h1>
          <p className="customer-page-sub">
            Subscription #{sub.id}
            {sub.status === 'active' ? ' · active' : ` · ${sub.status.replace(/_/g, ' ')}`}
          </p>
        </div>
        <button
          type="button"
          className="btn btn-secondary"
          style={{ flex: 'none', padding: '8px 10px' }}
          onClick={() => {
            setLoading(true);
            load()
              .catch(() => addToast('error', 'Refresh failed'))
              .finally(() => setLoading(false));
          }}
          aria-label="Refresh"
        >
          <RefreshCw size={16} />
        </button>
      </div>

      {cutoff && <AccessCutoffBanner view={cutoff} />}

      {!cutoff && ends && (
        <div className="customer-panel" style={{ marginBottom: 12 }} data-testid="expiry-panel">
          <div className="customer-panel-label">Validity</div>
          <div style={{ fontWeight: 700, marginTop: 6 }}>{ends}</div>
        </div>
      )}

      {summary && <div style={{ marginBottom: 12 }}><QuotaMeter summary={summary} /></div>}

      <div style={{ marginBottom: 8 }}>
        <h2 style={{ fontSize: 15, fontWeight: 700, margin: '16px 0 10px' }}>Connected devices</h2>
        <DeviceList
          devices={devices}
          maxDevices={maxDevices}
          busyId={busyId}
          onDisconnect={disconnect}
          disconnectSupported={access?.client_disconnect_supported ?? false}
          disabled={Boolean(cutoff)}
        />
      </div>

      {snapshots.length > 0 && (
        <div className="customer-panel" style={{ marginTop: 8 }}>
          <div className="customer-panel-label">Recent snapshots</div>
          <ul style={{ margin: '10px 0 0', padding: 0, listStyle: 'none' }}>
            {snapshots.map((s) => (
              <li
                key={s.id}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  gap: 8,
                  fontSize: 13,
                  padding: '6px 0',
                  borderTop: '1px solid var(--color-surface-100)',
                }}
              >
                <span style={{ color: 'var(--color-surface-500)' }}>
                  {formatDateTime(s.captured_at)} · {s.source}
                </span>
                <span style={{ fontWeight: 600 }}>{Number(s.used_mb).toFixed(1)} MB</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <Link to="/c/devices" className="customer-inline-link">
        Devices only view
      </Link>
    </div>
  );
}
