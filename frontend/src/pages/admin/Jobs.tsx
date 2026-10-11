import { useCallback, useEffect, useState } from 'react';
import { Loader2, RefreshCw, Play } from 'lucide-react';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { formatDateTime } from '../../utils/formatters';
import { apiError, panelStyle, tableWrapStyle } from './adminUi';

type JobStatus = {
  job_name: string;
  last_attempt_at: string | null;
  last_attempt_status: string | null;
  last_success_at: string | null;
  last_duration_ms: number | null;
  last_error: string | null;
  failure_count: number;
  records_processed: number;
  records_rejected: number;
  skipped_reason: string | null;
};

type JobRun = {
  id: number;
  job_name: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  rows_touched: number;
  error_message: string | null;
};

type JobConfig = {
  worker_enabled: boolean;
  sta_sync_seconds: number;
  ruijie_enabled: boolean;
  live_sta_sync: boolean;
  traffic_unit: string;
  traffic_unit_verified: boolean;
};

export default function AdminJobs() {
  const { addToast } = useToast();
  const [statuses, setStatuses] = useState<JobStatus[]>([]);
  const [runs, setRuns] = useState<JobRun[]>([]);
  const [config, setConfig] = useState<JobConfig | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [filter, setFilter] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [s, r, c] = await Promise.all([
        api.get<JobStatus[]>('/admin/jobs'),
        api.get<JobRun[]>('/admin/jobs/runs', { params: { limit: 40, job_name: filter || undefined } }),
        api.get<JobConfig>('/admin/jobs/config'),
      ]);
      setStatuses(s.data);
      setRuns(r.data);
      setConfig(c.data);
    } catch (err) {
      addToast('error', apiError(err, 'Could not load jobs'));
    } finally {
      setLoading(false);
    }
  }, [addToast, filter]);

  useEffect(() => {
    load();
  }, [load]);

  const runNow = async (name: string) => {
    setBusy(name);
    try {
      await api.post(`/admin/jobs/${name}/run`);
      addToast('success', `Ran ${name}`);
      await load();
    } catch (err) {
      addToast('error', apiError(err, 'Run failed'));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="page animate-fade-in">
      <div className="page-header">
        <div>
          <h1 className="page-title">Jobs</h1>
          <p className="page-subtitle">
            Background workers including STA/Ruijie sync — health check for live sync
          </p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={load} disabled={loading}>
          {loading ? <Loader2 size={16} className="animate-spin" /> : <RefreshCw size={16} />}
          Refresh
        </button>
      </div>

      {config && (
        <div style={panelStyle}>
          <div style={{ fontWeight: 700, marginBottom: 8 }}>Worker / Ruijie flags</div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, fontSize: 13 }}>
            <Flag label="Worker" on={config.worker_enabled} />
            <Flag label="Ruijie enabled" on={config.ruijie_enabled} />
            <Flag label="Live STA sync" on={config.live_sta_sync} />
            <div>STA interval: {config.sta_sync_seconds}s</div>
            <div>Traffic unit: {config.traffic_unit}</div>
            <Flag label="Unit verified" on={config.traffic_unit_verified} />
          </div>
        </div>
      )}

      <div style={tableWrapStyle}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead>
            <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--color-surface-200)' }}>
              <th style={{ padding: 10 }}>Job</th>
              <th style={{ padding: 10 }}>Last status</th>
              <th style={{ padding: 10 }}>Last success</th>
              <th style={{ padding: 10 }}>Processed</th>
              <th style={{ padding: 10 }}>Error</th>
              <th style={{ padding: 10 }} />
            </tr>
          </thead>
          <tbody>
            {statuses.map((j) => (
              <tr key={j.job_name} style={{ borderBottom: '1px solid var(--color-surface-100)' }}>
                <td style={{ padding: 10, fontWeight: 600 }}>{j.job_name}</td>
                <td style={{ padding: 10 }}>{j.last_attempt_status || '—'}</td>
                <td style={{ padding: 10 }}>{formatDateTime(j.last_success_at)}</td>
                <td style={{ padding: 10 }}>
                  {j.records_processed}
                  {j.records_rejected ? ` / rej ${j.records_rejected}` : ''}
                </td>
                <td style={{ padding: 10, color: j.last_error ? '#b91c1c' : undefined, maxWidth: 220 }}>
                  {j.last_error || j.skipped_reason || '—'}
                </td>
                <td style={{ padding: 10 }}>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    style={{ padding: '4px 8px', fontSize: 12 }}
                    disabled={busy === j.job_name}
                    onClick={() => runNow(j.job_name)}
                  >
                    {busy === j.job_name ? <Loader2 size={12} className="animate-spin" /> : <Play size={12} />}
                    Run
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div>
        <div style={{ display: 'flex', gap: 8, marginBottom: 8, alignItems: 'center' }}>
          <strong style={{ fontSize: 14 }}>Recent runs</strong>
          <input
            className="field"
            style={{ maxWidth: 220, padding: '6px 10px' }}
            placeholder="Filter job name"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        </div>
        <div style={tableWrapStyle}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--color-surface-200)' }}>
                <th style={{ padding: 10 }}>ID</th>
                <th style={{ padding: 10 }}>Job</th>
                <th style={{ padding: 10 }}>Status</th>
                <th style={{ padding: 10 }}>Started</th>
                <th style={{ padding: 10 }}>Rows</th>
                <th style={{ padding: 10 }}>Error</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id} style={{ borderBottom: '1px solid var(--color-surface-100)' }}>
                  <td style={{ padding: 10 }}>#{r.id}</td>
                  <td style={{ padding: 10 }}>{r.job_name}</td>
                  <td style={{ padding: 10 }}>{r.status}</td>
                  <td style={{ padding: 10 }}>{formatDateTime(r.started_at)}</td>
                  <td style={{ padding: 10 }}>{r.rows_touched}</td>
                  <td style={{ padding: 10, color: '#b91c1c' }}>{r.error_message || '—'}</td>
                </tr>
              ))}
              {runs.length === 0 && (
                <tr>
                  <td colSpan={6} style={{ padding: 16, color: 'var(--color-surface-500)' }}>
                    No runs yet
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function Flag({ label, on }: { label: string; on: boolean }) {
  return (
    <div>
      {label}:{' '}
      <strong style={{ color: on ? '#065f46' : '#92400e' }}>{on ? 'on' : 'off'}</strong>
    </div>
  );
}
