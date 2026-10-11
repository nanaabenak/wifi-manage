import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import api from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import type { CustomerProfile, CustomerSubscription } from '../../types';

export default function CustomerHome() {
  const { user } = useAuth();
  const [profile, setProfile] = useState<CustomerProfile | null>(null);
  const [active, setActive] = useState<CustomerSubscription | null | undefined>(
    undefined
  );
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [meRes, subRes] = await Promise.all([
          api.get<CustomerProfile>('/customers/me'),
          api.get<CustomerSubscription | null>('/subscriptions/me/active'),
        ]);
        if (cancelled) return;
        setProfile(meRes.data);
        setActive(subRes.data);
      } catch {
        if (!cancelled) setError('Could not load your account. Try again shortly.');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const name =
    profile?.full_name?.trim() ||
    user?.full_name?.trim() ||
    user?.email ||
    'there';

  return (
    <div className="customer-page animate-fade-in">
      <h1 className="customer-page-title">Hi, {name.split(' ')[0]}</h1>
      <p className="customer-page-sub">Your Wi‑Fi account at a glance</p>

      {error && (
        <div className="customer-panel" style={{ borderColor: '#fecaca', color: '#991b1b' }}>
          {error}
        </div>
      )}

      {!error && active === undefined && (
        <div className="customer-panel" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Loader2 size={18} className="animate-spin" />
          Loading…
        </div>
      )}

      {!error && active !== undefined && (
        <div className="customer-panel">
          <div className="customer-panel-label">Current access</div>
          {active ? (
            <>
              <div style={{ fontSize: 18, fontWeight: 700, marginTop: 4 }}>
                {active.status}
              </div>
              <p style={{ margin: '8px 0 0', fontSize: 14, color: 'var(--color-surface-600)' }}>
                Subscription #{active.id}
                {active.ends_at ? ` · ends ${new Date(active.ends_at).toLocaleDateString()}` : ''}
              </p>
              <Link to="/c/subscription" className="customer-inline-link">
                View details
              </Link>
            </>
          ) : (
            <>
              <div style={{ fontSize: 18, fontWeight: 700, marginTop: 4 }}>No active plan</div>
              <p style={{ margin: '8px 0 0', fontSize: 14, color: 'var(--color-surface-600)' }}>
                Browse plans when checkout is available, or check payment status.
              </p>
              <div style={{ display: 'flex', gap: 12, marginTop: 12, flexWrap: 'wrap' }}>
                <Link to="/c/plans" className="customer-inline-link">
                  View plans
                </Link>
                <Link to="/c/payments" className="customer-inline-link">
                  Payment history
                </Link>
                <Link to="/c/voucher-lookup" className="customer-inline-link">
                  Check an existing voucher
                </Link>
              </div>
            </>
          )}
        </div>
      )}

      {profile && (
        <div className="customer-panel" style={{ marginTop: 12 }}>
          <div className="customer-panel-label">Signed in as</div>
          <div style={{ fontWeight: 600, marginTop: 4 }}>{profile.email}</div>
          <Link to="/c/profile" className="customer-inline-link">
            Account settings
          </Link>
        </div>
      )}
    </div>
  );
}
