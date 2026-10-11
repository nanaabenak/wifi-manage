import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import api from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import type { CustomerProfile } from '../../types';

export default function CustomerProfile() {
  const { user, updateUser, logout } = useAuth();
  const { addToast } = useToast();
  const [profile, setProfile] = useState<CustomerProfile | null>(null);
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api
      .get<CustomerProfile>('/customers/me')
      .then((res) => {
        if (cancelled) return;
        setProfile(res.data);
        setFullName(res.data.full_name || '');
        setPhone(res.data.phone || '');
      })
      .catch(() => {
        if (!cancelled) addToast('error', 'Could not load profile');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [addToast]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const res = await api.patch<CustomerProfile>('/customers/me', {
        full_name: fullName,
        phone: phone || null,
      });
      setProfile(res.data);
      if (user) {
        updateUser({
          ...user,
          full_name: res.data.full_name,
          email: res.data.email,
        });
      }
      addToast('success', 'Profile updated');
    } catch {
      addToast('error', 'Could not save profile');
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="customer-page">
        <div className="customer-panel" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Loader2 size={18} className="animate-spin" />
          Loading…
        </div>
      </div>
    );
  }

  return (
    <div className="customer-page animate-fade-in">
      <h1 className="customer-page-title">Profile</h1>
      <p className="customer-page-sub">{profile?.email}</p>

      <form onSubmit={save} className="customer-panel" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13 }}>
          Full name
          <input className="field" value={fullName} onChange={(e) => setFullName(e.target.value)} />
        </label>
        <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13 }}>
          Phone
          <input className="field" value={phone} onChange={(e) => setPhone(e.target.value)} />
        </label>
        <button type="submit" className="btn btn-primary" disabled={saving} style={{ justifyContent: 'center' }}>
          {saving ? 'Saving…' : 'Save changes'}
        </button>
      </form>

      <button
        type="button"
        className="btn btn-secondary"
        style={{ width: '100%', justifyContent: 'center', marginTop: 12 }}
        onClick={() => {
          logout();
          window.location.href = '/c/login';
        }}
      >
        Sign out
      </button>

      <div style={{ marginTop: 20, display: 'flex', flexDirection: 'column', gap: 8 }}>
        <Link to="/c/usage" className="customer-inline-link" style={{ marginTop: 0 }}>
          Usage & devices
        </Link>
        <Link to="/c/subscription" className="customer-inline-link" style={{ marginTop: 0 }}>
          Access / credentials
        </Link>
        <Link to="/c/notifications" className="customer-inline-link" style={{ marginTop: 0 }}>
          Notifications (soon)
        </Link>
      </div>
    </div>
  );
}
