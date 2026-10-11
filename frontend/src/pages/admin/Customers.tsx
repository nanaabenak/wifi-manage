import { useCallback, useEffect, useState } from 'react';
import { Loader2, RefreshCw } from 'lucide-react';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { formatDateTime } from '../../utils/formatters';
import { apiError, tableWrapStyle } from './adminUi';

type Customer = {
  id: number;
  email: string;
  phone: string | null;
  full_name: string;
  status: string;
  created_at: string;
};

export default function AdminCustomers() {
  const { addToast } = useToast();
  const [items, setItems] = useState<Customer[]>([]);
  const [q, setQ] = useState('');
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get<Customer[]>('/admin/customers', {
        params: q.trim() ? { q: q.trim() } : undefined,
      });
      setItems(res.data);
    } catch (err) {
      addToast('error', apiError(err, 'Could not load customers'));
    } finally {
      setLoading(false);
    }
  }, [q, addToast]);

  useEffect(() => {
    load();
  }, [load]);

  const setStatus = async (id: number, status: string) => {
    setBusyId(id);
    try {
      await api.patch(`/admin/customers/${id}`, { status });
      addToast('success', `Customer ${status}`);
      await load();
    } catch (err) {
      addToast('error', apiError(err, 'Update failed'));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="page animate-fade-in">
      <div className="page-header">
        <div>
          <h1 className="page-title">Customers</h1>
          <p className="page-subtitle">Search and disable logins</p>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <input
            className="field"
            style={{ maxWidth: 220 }}
            placeholder="Search email/name"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <button type="button" className="btn btn-secondary" onClick={load}>
            {loading ? <Loader2 size={16} className="animate-spin" /> : <RefreshCw size={16} />}
            Refresh
          </button>
        </div>
      </div>

      <div style={tableWrapStyle}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead>
            <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--color-surface-200)' }}>
              <th style={{ padding: 10 }}>ID</th>
              <th style={{ padding: 10 }}>Name</th>
              <th style={{ padding: 10 }}>Email</th>
              <th style={{ padding: 10 }}>Status</th>
              <th style={{ padding: 10 }}>Created</th>
              <th style={{ padding: 10 }} />
            </tr>
          </thead>
          <tbody>
            {items.map((c) => (
              <tr key={c.id} style={{ borderBottom: '1px solid var(--color-surface-100)' }}>
                <td style={{ padding: 10 }}>#{c.id}</td>
                <td style={{ padding: 10 }}>{c.full_name || '—'}</td>
                <td style={{ padding: 10 }}>{c.email}</td>
                <td style={{ padding: 10 }}>{c.status}</td>
                <td style={{ padding: 10 }}>{formatDateTime(c.created_at)}</td>
                <td style={{ padding: 10 }}>
                  {c.status === 'active' ? (
                    <button
                      type="button"
                      className="btn btn-danger"
                      style={{ padding: '4px 8px', fontSize: 12, flex: 'none' }}
                      disabled={busyId === c.id}
                      onClick={() => setStatus(c.id, 'disabled')}
                    >
                      Disable
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-secondary"
                      style={{ padding: '4px 8px', fontSize: 12 }}
                      disabled={busyId === c.id}
                      onClick={() => setStatus(c.id, 'active')}
                    >
                      Enable
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {items.length === 0 && (
              <tr>
                <td colSpan={6} style={{ padding: 16, color: 'var(--color-surface-500)' }}>
                  {loading ? 'Loading…' : 'No customers'}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
