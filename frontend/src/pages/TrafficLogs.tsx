import { useEffect, useState, useCallback } from 'react';
import { Search, ChevronLeft, ChevronRight, Activity, AlertTriangle, CheckCircle, BarChart3 } from 'lucide-react';
import api from '../api/client';
import { useToast } from '../context/ToastContext';
import type { TrafficLog, PaginatedResponse } from '../types';
import { formatBytes, formatDateTime } from '../utils/formatters';

export default function TrafficLogs() {
  const [logs, setLogs] = useState<TrafficLog[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(0);
  const [search, setSearch] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [tab, setTab] = useState<'all' | 'unmatched'>('all');
  const [loading, setLoading] = useState(true);
  const [summary, setSummary] = useState({ total: 0, totalMB: 0, matched: 0, unmatched: 0 });
  const [macTrafficMB, setMacTrafficMB] = useState(0);
  const [showMacTotal, setShowMacTotal] = useState(false);
  const { addToast } = useToast();

  const fetchLogs = useCallback(async () => {
    setLoading(true);
    try {
      const params: any = { page, page_size: 30 };
      if (search) params.search = search;
      if (startDate) params.start_date = startDate;
      if (endDate) params.end_date = endDate;
      const endpoint = tab === 'unmatched' ? '/traffic/unmatched' : '/traffic';
      const res = await api.get<PaginatedResponse<TrafficLog>>(endpoint, { params });
      setLogs(res.data.items);
      setTotal(res.data.total);
      setTotalPages(res.data.total_pages);
    } catch { addToast('error', 'Failed to fetch traffic logs'); }
    finally { setLoading(false); }
  }, [page, search, startDate, endDate, tab]);

  // Fetch summary stats
  const fetchSummary = useCallback(async () => {
    try {
      const [allRes, unmatchedRes] = await Promise.all([
        api.get<PaginatedResponse<TrafficLog>>('/traffic', { params: { page: 1, page_size: 1 } }),
        api.get<PaginatedResponse<TrafficLog>>('/traffic/unmatched', { params: { page: 1, page_size: 1 } }),
      ]);
      const allTotal = allRes.data.total;
      const unmatchedTotal = unmatchedRes.data.total;
      // Fetch analytics for total MB
      try {
        const analyticsParams: any = { group_by: 'total' };
        const totalMBRes = await api.get('/traffic/analytics', { params: analyticsParams });
        const totalMB = totalMBRes.data?.total_mb || 0;
        setSummary({ total: allTotal, totalMB, matched: allTotal - unmatchedTotal, unmatched: unmatchedTotal });
      } catch {
        setSummary({ total: allTotal, totalMB: 0, matched: allTotal - unmatchedTotal, unmatched: unmatchedTotal });
      }
    } catch { }
  }, []);

  const isMacSearch = (value: string): boolean => {
    const trimmed = value.trim();
    return (
      /^[0-9A-Fa-f]{12}$/.test(trimmed) ||
      /^(?:[0-9A-Fa-f]{2}([:-]|$)){6}$/.test(trimmed) ||
      /^[0-9A-Fa-f]{4}\.[0-9A-Fa-f]{4}\.[0-9A-Fa-f]{4}$/.test(trimmed)
    );
  };

  const fetchMacTotal = useCallback(async () => {
    const trimmedSearch = search.trim();
    const isMac = isMacSearch(trimmedSearch);
    setShowMacTotal(isMac);

    if (!isMac) {
      setMacTrafficMB(0);
      return;
    }

    try {
      const params: any = { group_by: 'total', mac_address: trimmedSearch };
      if (startDate) params.start_date = startDate;
      if (endDate) params.end_date = endDate;
      const analyticsRes = await api.get('/traffic/analytics', { params });
      setMacTrafficMB(analyticsRes.data?.total_mb || 0);
    } catch {
      setMacTrafficMB(0);
    }
  }, [search, startDate, endDate]);

  useEffect(() => { fetchLogs(); }, [fetchLogs]);
  useEffect(() => { fetchSummary(); }, [fetchSummary]);
  useEffect(() => { fetchMacTotal(); }, [fetchMacTotal]);

  const [searchInput, setSearchInput] = useState('');
  useEffect(() => { const t = setTimeout(() => { setSearch(searchInput); setPage(1); }, 400); return () => clearTimeout(t); }, [searchInput]);

  return (
    <div className="page animate-fade-in">
      <div>
        <h1 className="page-title">Traffic Logs</h1>
        <p className="page-subtitle">
          Browse network traffic records and search usage by MAC address.
        </p>
      </div>

      {/* Summary Bar */}
      <div className="stat-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))' }}>
        <div className="glass-card" style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '16px 20px' }}>
          <div className="w-9 h-9 rounded-lg bg-primary-100 flex items-center justify-center">
            <BarChart3 className="w-4 h-4 text-primary-600" />
          </div>
          <div>
            <p className="text-xs font-medium text-surface-500 uppercase">Total Records</p>
            <p className="text-lg font-bold text-surface-900">{summary.total.toLocaleString()}</p>
          </div>
        </div>
        <div className="glass-card" style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '16px 20px' }}>
          <div className="w-9 h-9 rounded-lg bg-indigo-100 flex items-center justify-center">
            <Activity className="w-4 h-4 text-indigo-600" />
          </div>
          <div>
            <p className="text-xs font-medium text-surface-500 uppercase">Total Traffic</p>
            <p className="text-lg font-bold text-surface-900">{formatBytes(summary.totalMB)}</p>
          </div>
        </div>
        <div className="glass-card" style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '16px 20px' }}>
          <div className="w-9 h-9 rounded-lg bg-emerald-100 flex items-center justify-center">
            <CheckCircle className="w-4 h-4 text-emerald-600" />
          </div>
          <div>
            <p className="text-xs font-medium text-surface-500 uppercase">Matched</p>
            <p className="text-lg font-bold text-emerald-600">{summary.matched.toLocaleString()}</p>
          </div>
        </div>
        {showMacTotal && (
          <div className="glass-card" style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '16px 20px' }}>
            <div className="w-9 h-9 rounded-lg bg-sky-100 flex items-center justify-center">
              <Activity className="w-4 h-4 text-sky-600" />
            </div>
            <div>
              <p className="text-xs font-medium text-surface-500 uppercase">MAC Total Traffic</p>
              <p className="text-lg font-bold text-surface-900">{formatBytes(macTrafficMB)}</p>
            </div>
          </div>
        )}
        <div className="glass-card" style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '16px 20px' }}>
          <div className="w-9 h-9 rounded-lg bg-amber-100 flex items-center justify-center">
            <AlertTriangle className="w-4 h-4 text-amber-600" />
          </div>
          <div>
            <p className="text-xs font-medium text-surface-500 uppercase">Unmatched</p>
            <p className="text-lg font-bold text-amber-600">{summary.unmatched.toLocaleString()}</p>
          </div>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex items-center gap-1 p-1.5 bg-surface-100 rounded-xl w-fit">
        {(['all', 'unmatched'] as const).map(t => (
          <button key={t} onClick={() => { setTab(t); setPage(1); }}
            className={`px-5 py-2.5 rounded-lg text-sm font-medium transition-all ${tab === t ? 'bg-white shadow-sm text-surface-900' : 'text-surface-500 hover:text-surface-700'}`}>
            {t === 'all' ? `All Logs (${summary.total})` : `Unmatched (${summary.unmatched})`}
          </button>
        ))}
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 max-w-md">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-surface-400" />
          <input type="text" value={searchInput} onChange={e => setSearchInput(e.target.value)} placeholder="Search by username, MAC, IP, SSID..."
            className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-surface-300 bg-white text-sm outline-none focus:ring-2 focus:ring-primary-500/30 text-surface-900" />
        </div>
        <input type="date" value={startDate} onChange={e => { setStartDate(e.target.value); setPage(1); }}
          className="px-3 py-2.5 rounded-xl border border-surface-300 bg-white text-sm text-surface-700 outline-none" />
        <input type="date" value={endDate} onChange={e => { setEndDate(e.target.value); setPage(1); }}
          className="px-3 py-2.5 rounded-xl border border-surface-300 bg-white text-sm text-surface-700 outline-none" />
      </div>

      {/* Table */}
      <div className="glass-card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-surface-200">
                {['IP', 'Client Name', 'Total MB', 'Online Time', 'AP', 'MAC Address', 'SSID', 'Duration'].map(h =>
                  <th key={h} style={{ padding: '12px 16px', fontSize: '13px' }} className="text-left font-semibold text-surface-500 uppercase tracking-wider whitespace-nowrap">{h}</th>
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-surface-100">
              {loading ? [...Array(5)].map((_, i) => <tr key={i}><td colSpan={8} style={{ padding: '14px 16px' }}><div className="skeleton h-6 rounded" /></td></tr>) :
                logs.length === 0 ? <tr><td colSpan={8} style={{ padding: '48px 16px' }} className="text-center text-sm text-surface-400">No traffic logs found</td></tr> :
                  logs.map(l => (
                    <tr key={l.id} className="hover:bg-surface-50 transition-colors">
                      <td style={{ padding: '12px 16px', fontSize: '13px' }} className="font-mono text-surface-700">{l.ip_address || '—'}</td>
                      <td style={{ padding: '12px 16px', fontSize: '13px' }} className="font-medium text-surface-900">
                        {l.client_id ? (l.username || 'Matched') : <span className="text-amber-600 font-medium">Unmatched</span>}
                      </td>
                      <td style={{ padding: '12px 16px', fontSize: '13px' }} className="font-semibold text-surface-800">{formatBytes(l.traffic_mb)}</td>
                      <td style={{ padding: '12px 16px', fontSize: '13px' }} className="text-surface-500 whitespace-nowrap">{formatDateTime(l.online_time)}</td>
                      <td style={{ padding: '12px 16px', fontSize: '13px' }} className="text-surface-500">{l.access_point || '—'}</td>
                      <td style={{ padding: '12px 16px', fontSize: '13px' }} className="font-mono text-surface-500">{l.mac_address || '—'}</td>
                      <td style={{ padding: '12px 16px', fontSize: '13px' }} className="text-surface-500">{l.ssid || '—'}</td>
                      <td style={{ padding: '12px 16px', fontSize: '13px' }} className="text-surface-500">{l.duration || '—'}</td>
                    </tr>
                  ))}
            </tbody>
          </table>
        </div>
        {totalPages > 1 && (
          <div className="flex items-center justify-between border-t border-surface-200" style={{ padding: '12px 16px' }}>
            <span className="text-sm text-surface-500">Page {page} of {totalPages} ({total} records)</span>
            <div className="flex items-center gap-1">
              <button onClick={() => setPage(p => Math.max(1, p - 1))} disabled={page === 1} className="p-2 rounded-lg text-surface-500 hover:bg-surface-100 disabled:opacity-30"><ChevronLeft className="w-4 h-4" /></button>
              <button onClick={() => setPage(p => Math.min(totalPages, p + 1))} disabled={page === totalPages} className="p-2 rounded-lg text-surface-500 hover:bg-surface-100 disabled:opacity-30"><ChevronRight className="w-4 h-4" /></button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
