import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import api from '../../api/client';
import AccessCutoffBanner from '../../components/customer/AccessCutoffBanner';
import DeviceList from '../../components/customer/DeviceList';
import { useToast } from '../../context/ToastContext';
import {
  cutoffViewFromAccess,
  pickFocusSubscription,
} from '../../features/usage/usageView';
import type {
  AccessState,
  CustomerSubscription,
  SubscriptionDevice,
} from '../../types';

function errMessage(err: unknown, fallback: string): string {
  const detail = (err as { response?: { data?: { detail?: unknown; error?: string } } })
    ?.response?.data;
  if (typeof detail?.detail === 'string') return detail.detail;
  if (typeof detail?.error === 'string') return detail.error;
  return fallback;
}

export default function CustomerDevices() {
  const { addToast } = useToast();
  const [sub, setSub] = useState<CustomerSubscription | null>(null);
  const [access, setAccess] = useState<AccessState | null>(null);
  const [devices, setDevices] = useState<SubscriptionDevice[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(async () => {
    const subsRes = await api.get<CustomerSubscription[]>('/subscriptions/me');
    const focus = pickFocusSubscription(subsRes.data);
    setSub(focus);
    if (!focus) {
      setDevices([]);
      setAccess(null);
      setLoading(false);
      return;
    }
    const [devRes, accessRes] = await Promise.all([
      api.get<SubscriptionDevice[]>(`/devices/subscription/${focus.id}`),
      api.get<AccessState>(`/subscriptions/${focus.id}/access`).catch(() => ({ data: null })),
    ]);
    setDevices(devRes.data);
    setAccess(accessRes.data);
    setLoading(false);
  }, []);

  useEffect(() => {
    let cancelled = false;
    load().catch(() => {
      if (!cancelled) setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [load]);

  const disconnect = async (deviceId: number) => {
    if (!sub) return;
    setBusyId(deviceId);
    try {
      await api.post(`/devices/subscription/${sub.id}/${deviceId}/disconnect`);
      addToast('info', 'Disconnect requested');
      await load();
    } catch (err) {
      addToast('error', errMessage(err, 'Could not disconnect'));
    } finally {
      setBusyId(null);
    }
  };

  if (loading) {
    return (
      <div className="customer-page">
        <div className="customer-panel" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Loader2 size={18} className="animate-spin" />
          Loading devices…
        </div>
      </div>
    );
  }

  if (!sub) {
    return (
      <div className="customer-page animate-fade-in">
        <h1 className="customer-page-title">Devices</h1>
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
  const maxDevices = access?.device_slots ?? sub.max_devices ?? 2;

  return (
    <div className="customer-page animate-fade-in">
      <h1 className="customer-page-title">Devices</h1>
      <p className="customer-page-sub">
        Manage the phones and laptops on subscription #{sub.id}
      </p>

      {cutoff && <AccessCutoffBanner view={cutoff} />}

      <DeviceList
        devices={devices}
        maxDevices={maxDevices}
        busyId={busyId}
        onDisconnect={disconnect}
        disconnectSupported={access?.client_disconnect_supported ?? false}
        disabled={Boolean(cutoff)}
      />

      <Link to="/c/usage" className="customer-inline-link">
        Full usage view
      </Link>
    </div>
  );
}
