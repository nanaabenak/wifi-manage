import { useCallback, useEffect, useState } from 'react';
import { Loader2, RefreshCw } from 'lucide-react';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { apiError, money, tableWrapStyle } from './adminUi';
import type { Plan } from '../../types';

export default function AdminPlans() {
  const { addToast } = useToast();
  const [plans, setPlans] = useState<Plan[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    code: '',
    name: '',
    service_type: 'voucher',
    price_amount: '20.00',
    quota_mb: '10240',
    validity_hours: '720',
    is_published: true,
  });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get<Plan[]>('/admin/plans');
      setPlans(res.data);
    } catch (err) {
      addToast('error', apiError(err, 'Could not load plans'));
    } finally {
      setLoading(false);
    }
  }, [addToast]);

  useEffect(() => {
    load();
  }, [load]);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.post('/admin/plans', {
        code: form.code,
        name: form.name,
        service_type: form.service_type,
        price_amount: form.price_amount,
        quota_mb: form.service_type === 'voucher' ? Number(form.quota_mb) : null,
        validity_hours: Number(form.validity_hours),
        is_published: form.is_published,
        is_active: true,
      });
      addToast('success', 'Plan created');
      setForm((f) => ({ ...f, code: '', name: '' }));
      await load();
    } catch (err) {
      addToast('error', apiError(err, 'Create failed'));
    } finally {
      setBusy(false);
    }
  };

  const togglePublish = async (plan: Plan) => {
    try {
      await api.patch(`/admin/plans/${plan.id}`, { is_published: !plan.is_published });
      await load();
    } catch (err) {
      addToast('error', apiError(err, 'Update failed'));
    }
  };

  return (
    <div className="page animate-fade-in">
      <div className="page-header">
        <div>
          <h1 className="page-title">Plans</h1>
          <p className="page-subtitle">Catalog from /admin/plans</p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={load}>
          <RefreshCw size={16} />
          Refresh
        </button>
      </div>

      <form
        onSubmit={create}
        style={{
          background: '#fff',
          border: '1px solid var(--color-surface-200)',
          borderRadius: 16,
          padding: 16,
          display: 'grid',
          gridTemplateColumns: 'repeat(3, 1fr)',
          gap: 10,
        }}
      >
        <input className="field" placeholder="Code" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} required />
        <input className="field" placeholder="Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
        <select className="field" value={form.service_type} onChange={(e) => setForm({ ...form, service_type: e.target.value })}>
          <option value="voucher">voucher</option>
          <option value="account">account</option>
        </select>
        <input className="field" placeholder="Price" value={form.price_amount} onChange={(e) => setForm({ ...form, price_amount: e.target.value })} />
        <input className="field" placeholder="Quota MB" value={form.quota_mb} onChange={(e) => setForm({ ...form, quota_mb: e.target.value })} />
        <input className="field" placeholder="Validity hours" value={form.validity_hours} onChange={(e) => setForm({ ...form, validity_hours: e.target.value })} />
        <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13 }}>
          <input type="checkbox" checked={form.is_published} onChange={(e) => setForm({ ...form, is_published: e.target.checked })} />
          Published
        </label>
        <button type="submit" className="btn btn-primary" disabled={busy} style={{ justifyContent: 'center' }}>
          {busy ? <Loader2 size={16} className="animate-spin" /> : null}
          Create plan
        </button>
      </form>

      <div style={tableWrapStyle}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead>
            <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--color-surface-200)' }}>
              <th style={{ padding: 10 }}>Code</th>
              <th style={{ padding: 10 }}>Name</th>
              <th style={{ padding: 10 }}>Type</th>
              <th style={{ padding: 10 }}>Price</th>
              <th style={{ padding: 10 }}>Published</th>
              <th style={{ padding: 10 }} />
            </tr>
          </thead>
          <tbody>
            {plans.map((p) => (
              <tr key={p.id} style={{ borderBottom: '1px solid var(--color-surface-100)' }}>
                <td style={{ padding: 10 }}>{p.code}</td>
                <td style={{ padding: 10 }}>{p.name}</td>
                <td style={{ padding: 10 }}>{p.service_type}</td>
                <td style={{ padding: 10 }}>{money(p.price_amount, p.currency)}</td>
                <td style={{ padding: 10 }}>{p.is_published ? 'yes' : 'no'}</td>
                <td style={{ padding: 10 }}>
                  <button type="button" className="btn btn-secondary" style={{ padding: '4px 8px', fontSize: 12 }} onClick={() => togglePublish(p)}>
                    {p.is_published ? 'Unpublish' : 'Publish'}
                  </button>
                </td>
              </tr>
            ))}
            {plans.length === 0 && (
              <tr>
                <td colSpan={6} style={{ padding: 16, color: 'var(--color-surface-500)' }}>
                  {loading ? 'Loading…' : 'No plans'}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
