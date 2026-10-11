import { useCallback, useEffect, useState } from 'react';
import { Loader2, RefreshCw } from 'lucide-react';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { formatDateTime } from '../../utils/formatters';
import { apiError, tableWrapStyle } from './adminUi';

type Audit = {
  id: number;
  actor_type: string;
  actor_id: string | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  created_at: string;
};

export default function AdminAudit() {
  const { addToast } = useToast();
  const [items, setItems] = useState<Audit[]>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get<Audit[]>('/admin/audit', { params: { limit: 100 } });
      setItems(res.data);
    } catch (err) {
      addToast('error', apiError(err, 'Could not load audit'));
    } finally {
      setLoading(false);
    }
  }, [addToast]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="page animate-fade-in">
      <div className="page-header">
        <div>
          <h1 className="page-title">Audit</h1>
          <p className="page-subtitle">Recent admin / system events</p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={load}>
          {loading ? <Loader2 size={16} className="animate-spin" /> : <RefreshCw size={16} />}
          Refresh
        </button>
      </div>
      <div style={tableWrapStyle}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead>
            <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--color-surface-200)' }}>
              <th style={{ padding: 10 }}>When</th>
              <th style={{ padding: 10 }}>Actor</th>
              <th style={{ padding: 10 }}>Action</th>
              <th style={{ padding: 10 }}>Entity</th>
            </tr>
          </thead>
          <tbody>
            {items.map((a) => (
              <tr key={a.id} style={{ borderBottom: '1px solid var(--color-surface-100)' }}>
                <td style={{ padding: 10 }}>{formatDateTime(a.created_at)}</td>
                <td style={{ padding: 10 }}>
                  {a.actor_type}
                  {a.actor_id ? `:${a.actor_id}` : ''}
                </td>
                <td style={{ padding: 10 }}>{a.action}</td>
                <td style={{ padding: 10 }}>
                  {a.entity_type || '—'}
                  {a.entity_id ? ` #${a.entity_id}` : ''}
                </td>
              </tr>
            ))}
            {items.length === 0 && (
              <tr>
                <td colSpan={4} style={{ padding: 16, color: 'var(--color-surface-500)' }}>
                  {loading ? 'Loading…' : 'No events'}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
