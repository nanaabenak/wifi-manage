import { createPortal } from 'react-dom';
import { useState, useCallback, useEffect, useMemo } from 'react';
import {
  Plus,
  Search,
  Ticket,
  Download,
  RefreshCw,
  Copy,
  X,
  Trash2,
  Pencil,
  Eye,
  Loader2,
} from 'lucide-react';
import api from '../api/client';
import { useToast } from '../context/ToastContext';
import type {
  Voucher,
  VoucherCreate,
  VoucherUpdate,
  VoucherStats,
  PaginatedResponse,
  VoucherDetail,
} from '../types';
import { formatDate, formatDateTime } from '../utils/formatters';

const statusColors: Record<string, { bar: string; badge: string; text: string }> = {
  active: {
    bar: 'bg-emerald-500',
    badge: 'bg-emerald-100 text-emerald-800',
    text: 'text-emerald-700',
  },
  nearly_full: {
    bar: 'bg-yellow-500',
    badge: 'bg-yellow-100 text-yellow-800',
    text: 'text-yellow-700',
  },
  full: {
    bar: 'bg-orange-500',
    badge: 'bg-orange-100 text-orange-800',
    text: 'text-orange-700',
  },
  exceeded: {
    bar: 'bg-red-500',
    badge: 'bg-red-100 text-red-800',
    text: 'text-red-700',
  },
};

const statusLabels: Record<string, string> = {
  active: 'Active',
  nearly_full: 'Nearly Full',
  full: 'Full',
  exceeded: 'Quota Exceeded',
};

const statusDot: Record<string, string> = {
  active: 'bg-emerald-500',
  nearly_full: 'bg-yellow-500',
  full: 'bg-orange-500',
  exceeded: 'bg-red-500',
};

const MAC_REGEX = /^([0-9A-F]{2}[:-]){5}([0-9A-F]{2})$|^[0-9A-F]{12}$/i;

function normalizeMac(mac: string): string {
  const cleaned = mac.trim().toUpperCase().replace(/[.-]/g, ':');
  if (/^[0-9A-F]{12}$/i.test(cleaned.replace(/:/g, ''))) {
    const hex = cleaned.replace(/:/g, '');
    return hex.match(/.{1,2}/g)?.join(':') || cleaned;
  }
  return cleaned;
}

function StatCard({
  label,
  value,
  accent,
}: {
  label: string;
  value: string | number;
  accent: string;
}) {
  return (
    <div className="stat-card">
      <div className={`stat-card-accent ${accent}`} />
      <div className="stat-card-label">{label}</div>
      <div className="stat-card-value">{value}</div>
    </div>
  );
}

function ProgressBar({ percentage }: { percentage: number }) {
  const color =
    percentage > 100
      ? statusColors.exceeded.bar
      : percentage === 100
        ? statusColors.full.bar
        : percentage >= 80
          ? statusColors.nearly_full.bar
          : statusColors.active.bar;

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8 }}>
        <span style={{ fontSize: 12, fontWeight: 500, color: 'var(--color-surface-500)' }}>
          Usage
        </span>
        <span style={{ fontSize: 12, fontWeight: 700, color: 'var(--color-surface-800)' }}>
          {percentage.toFixed(1)}%
        </span>
      </div>
      <div className="progress-track">
        <div
          className={`progress-fill ${color}`}
          style={{ width: `${Math.min(Math.max(percentage, 0), 100)}%` }}
        />
      </div>
    </div>
  );
}

interface VoucherModalProps {
  isOpen: boolean;
  mode: 'create' | 'edit';
  initial?: VoucherDetail | null;
  onClose: () => void;
  onSave: (data: VoucherCreate | VoucherUpdate) => Promise<void>;
}

function VoucherModal({ isOpen, mode, initial, onClose, onSave }: VoucherModalProps) {
  const { addToast } = useToast();
  const [formData, setFormData] = useState<VoucherCreate>({
    voucher_code: '',
    client_name: '',
    amount: 0,
    quota_gb: 0,
    mac_addresses: [''],
    notes: '',
  });
  const [saving, setSaving] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);

  useEffect(() => {
    if (!isOpen) return;

    if (mode === 'edit' && initial) {
      setLoadingDetail(true);
      setFormData({
        voucher_code: initial.voucher_code,
        client_name: initial.client_name,
        amount: initial.amount,
        quota_gb: initial.quota_gb,
        start_date: initial.start_date || undefined,
        mac_addresses: initial.mac_addresses?.length ? [...initial.mac_addresses] : [''],
        notes: initial.notes || '',
      });
      setLoadingDetail(false);
    } else {
      setFormData({
        voucher_code: '',
        client_name: '',
        amount: 0,
        quota_gb: 0,
        mac_addresses: [''],
        notes: '',
        start_date: undefined,
      });
    }
  }, [isOpen, mode, initial]);

  const updateMac = (index: number, value: string) => {
    setFormData((prev) => {
      const macs = [...(prev.mac_addresses || [''])];
      macs[index] = value;
      return { ...prev, mac_addresses: macs };
    });
  };

  const addMacField = () => {
    setFormData((prev) => ({
      ...prev,
      mac_addresses: [...(prev.mac_addresses || []), ''],
    }));
  };

  const removeMacField = (index: number) => {
    setFormData((prev) => {
      const macs = [...(prev.mac_addresses || [])];
      if (macs.length <= 1) return prev;
      macs.splice(index, 1);
      return { ...prev, mac_addresses: macs };
    });
  };

  const handleSave = async () => {
    if (!formData.voucher_code.trim()) {
      addToast('error', 'Voucher code is required');
      return;
    }
    if (!formData.client_name.trim()) {
      addToast('error', 'Client name is required');
      return;
    }
    if (formData.amount < 0) {
      addToast('error', 'Amount must be positive');
      return;
    }
    if (formData.quota_gb <= 0) {
      addToast('error', 'Quota must be greater than 0');
      return;
    }

    const cleanedMacs = (formData.mac_addresses || [])
      .map((m) => normalizeMac(m))
      .filter(Boolean);

    if (cleanedMacs.length === 0) {
      addToast('error', 'At least one MAC address is required');
      return;
    }

    for (const mac of cleanedMacs) {
      if (!MAC_REGEX.test(mac) && !MAC_REGEX.test(mac.replace(/:/g, ''))) {
        addToast('error', `Invalid MAC address: ${mac}`);
        return;
      }
    }

    const unique = new Set(cleanedMacs.map((m) => m.replace(/:/g, '').toUpperCase()));
    if (unique.size !== cleanedMacs.length) {
      addToast('error', 'Duplicate MAC addresses are not allowed');
      return;
    }

    setSaving(true);
    try {
      await onSave({ ...formData, mac_addresses: cleanedMacs });
      onClose();
    } catch {
      // caller handles toast
    } finally {
      setSaving(false);
    }
  };

  if (!isOpen) return null;

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-sm animate-fade-in">
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-surface-200 bg-white shadow-2xl">
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-surface-200 bg-white px-6 py-4">
          <div>
            <h3 className="text-lg font-bold text-surface-900">
              {mode === 'create' ? 'Add Voucher' : 'Edit Voucher'}
            </h3>
            <p className="text-sm text-surface-500">
              {mode === 'create'
                ? 'Create a new customer voucher'
                : 'Update voucher details and MAC addresses'}
            </p>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-2 text-surface-400 hover:bg-surface-100 hover:text-surface-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {loadingDetail ? (
          <div className="flex items-center justify-center py-16">
            <Loader2 className="h-6 w-6 animate-spin text-primary-500" />
          </div>
        ) : (
          <div className="space-y-4 px-6 py-5">
            <div>
              <label className="mb-1.5 block text-sm font-medium text-surface-700">
                Voucher Code *
              </label>
              <input
                type="text"
                placeholder="e.g., GH-001"
                value={formData.voucher_code}
                onChange={(e) =>
                  setFormData((prev) => ({ ...prev, voucher_code: e.target.value }))
                }
                disabled={mode === 'edit'}
                className="w-full rounded-xl border border-surface-300 px-3.5 py-2.5 text-sm outline-none focus:border-primary-400 focus:ring-2 focus:ring-primary-500/20 disabled:bg-surface-50"
              />
            </div>

            <div>
              <label className="mb-1.5 block text-sm font-medium text-surface-700">
                Client Name *
              </label>
              <input
                type="text"
                placeholder="e.g., John Doe"
                value={formData.client_name}
                onChange={(e) =>
                  setFormData((prev) => ({ ...prev, client_name: e.target.value }))
                }
                className="w-full rounded-xl border border-surface-300 px-3.5 py-2.5 text-sm outline-none focus:border-primary-400 focus:ring-2 focus:ring-primary-500/20"
              />
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="mb-1.5 block text-sm font-medium text-surface-700">
                  Amount *
                </label>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={formData.amount}
                  onChange={(e) =>
                    setFormData((prev) => ({
                      ...prev,
                      amount: parseFloat(e.target.value) || 0,
                    }))
                  }
                  className="w-full rounded-xl border border-surface-300 px-3.5 py-2.5 text-sm outline-none focus:border-primary-400 focus:ring-2 focus:ring-primary-500/20"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-sm font-medium text-surface-700">
                  Quota (GB) *
                </label>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={formData.quota_gb}
                  onChange={(e) =>
                    setFormData((prev) => ({
                      ...prev,
                      quota_gb: parseFloat(e.target.value) || 0,
                    }))
                  }
                  className="w-full rounded-xl border border-surface-300 px-3.5 py-2.5 text-sm outline-none focus:border-primary-400 focus:ring-2 focus:ring-primary-500/20"
                />
              </div>
            </div>

            <div>
              <label className="mb-1.5 block text-sm font-medium text-surface-700">
                Start Date
              </label>
              <input
                type="date"
                value={formData.start_date || ''}
                onChange={(e) =>
                  setFormData((prev) => ({
                    ...prev,
                    start_date: e.target.value || undefined,
                  }))
                }
                className="w-full rounded-xl border border-surface-300 px-3.5 py-2.5 text-sm outline-none focus:border-primary-400 focus:ring-2 focus:ring-primary-500/20"
              />
            </div>

            <div>
              <label className="mb-1.5 block text-sm font-medium text-surface-700">
                MAC Addresses *
              </label>
              <div className="space-y-2">
                {(formData.mac_addresses || ['']).map((mac, index) => (
                  <div key={index} className="flex gap-2">
                    <input
                      type="text"
                      placeholder={`MAC Address ${index + 1}`}
                      value={mac}
                      onChange={(e) => updateMac(index, e.target.value)}
                      className="flex-1 rounded-xl border border-surface-300 px-3.5 py-2.5 font-mono text-sm outline-none focus:border-primary-400 focus:ring-2 focus:ring-primary-500/20"
                    />
                    {(formData.mac_addresses?.length || 0) > 1 && (
                      <button
                        type="button"
                        onClick={() => removeMacField(index)}
                        className="rounded-xl border border-surface-200 px-3 text-red-500 hover:bg-red-50"
                      >
                        <X className="h-4 w-4" />
                      </button>
                    )}
                  </div>
                ))}
              </div>
              <button
                type="button"
                onClick={addMacField}
                className="mt-2 text-sm font-medium text-primary-600 hover:text-primary-700"
              >
                + Add Another MAC Address
              </button>
            </div>

            <div>
              <label className="mb-1.5 block text-sm font-medium text-surface-700">Notes</label>
              <textarea
                placeholder="Optional notes..."
                value={formData.notes}
                onChange={(e) => setFormData((prev) => ({ ...prev, notes: e.target.value }))}
                className="h-20 w-full resize-none rounded-xl border border-surface-300 px-3.5 py-2.5 text-sm outline-none focus:border-primary-400 focus:ring-2 focus:ring-primary-500/20"
              />
            </div>
          </div>
        )}

        <div className="sticky bottom-0 flex justify-end gap-3 border-t border-surface-200 bg-surface-50 px-6 py-4">
          <button
            onClick={onClose}
            className="rounded-xl border border-surface-300 px-4 py-2.5 text-sm font-medium text-surface-700 hover:bg-white"
          >
            Cancel
          </button>
          <button
            onClick={handleSave}
            disabled={saving}
            className="rounded-xl bg-primary-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-primary-700 disabled:opacity-50"
          >
            {saving ? 'Saving...' : mode === 'create' ? 'Create Voucher' : 'Save Changes'}
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}

function DetailsModal({
  isOpen,
  voucher,
  onClose,
}: {
  isOpen: boolean;
  voucher: VoucherDetail | null;
  onClose: () => void;
}) {
  const { addToast } = useToast();
  if (!isOpen || !voucher) return null;

  const copyMac = (mac: string) => {
    navigator.clipboard.writeText(mac);
    addToast('success', 'MAC address copied');
  };

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-sm animate-fade-in">
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-surface-200 bg-white shadow-2xl">
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-surface-200 bg-white px-6 py-4">
          <div>
            <h3 className="text-lg font-bold text-surface-900">Voucher Details</h3>
            <p className="text-sm text-surface-500">{voucher.voucher_code}</p>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-2 text-surface-400 hover:bg-surface-100 hover:text-surface-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-6 px-6 py-5">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            {[
              ['Client Name', voucher.client_name],
              ['Amount', `$${voucher.amount.toFixed(2)}`],
              ['Status', statusLabels[voucher.status] || voucher.status],
              ['Start Date', formatDate(voucher.start_date)],
              ['Created', formatDateTime(voucher.created_at)],
              ['Last Updated', formatDateTime(voucher.updated_at)],
            ].map(([label, value]) => (
              <div key={label as string}>
                <p className="text-xs font-medium uppercase tracking-wide text-surface-500">
                  {label}
                </p>
                <p className="mt-1 text-sm font-semibold text-surface-900">{value}</p>
              </div>
            ))}
          </div>

          <div>
            <h4 className="mb-3 text-sm font-semibold text-surface-800">Quota Usage</h4>
            <div className="mb-3 grid grid-cols-3 gap-3">
              <div className="rounded-xl bg-primary-50 p-3">
                <p className="text-xs font-medium text-primary-600">Quota</p>
                <p className="text-lg font-bold text-primary-900">{voucher.quota_gb} GB</p>
              </div>
              <div className="rounded-xl bg-emerald-50 p-3">
                <p className="text-xs font-medium text-emerald-600">Used</p>
                <p className="text-lg font-bold text-emerald-900">{voucher.used_gb} GB</p>
              </div>
              <div className="rounded-xl bg-sky-50 p-3">
                <p className="text-xs font-medium text-sky-600">Remaining</p>
                <p className="text-lg font-bold text-sky-900">{voucher.remaining_gb} GB</p>
              </div>
            </div>
            <ProgressBar percentage={voucher.usage_percentage} />
          </div>

          <div>
            <h4 className="mb-3 text-sm font-semibold text-surface-800">MAC Address Usage</h4>
            <div className="overflow-x-auto rounded-xl border border-surface-200">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-surface-200 bg-surface-50">
                    <th className="px-4 py-3 text-left font-semibold text-surface-600">
                      MAC Address
                    </th>
                    <th className="px-4 py-3 text-right font-semibold text-surface-600">
                      Upload
                    </th>
                    <th className="px-4 py-3 text-right font-semibold text-surface-600">
                      Download
                    </th>
                    <th className="px-4 py-3 text-right font-semibold text-surface-600">
                      Total GB
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {(voucher.mac_usage || []).map((usage) => (
                    <tr key={usage.mac_address} className="border-b border-surface-100">
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-surface-800">{usage.mac_address}</span>
                          <button
                            onClick={() => copyMac(usage.mac_address)}
                            className="rounded p-1 text-surface-400 hover:bg-surface-100 hover:text-primary-600"
                            title="Copy"
                          >
                            <Copy className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right text-surface-500">
                        {(usage.upload_mb / 1024).toFixed(2)}
                      </td>
                      <td className="px-4 py-3 text-right text-surface-500">
                        {(usage.download_mb / 1024).toFixed(2)}
                      </td>
                      <td className="px-4 py-3 text-right font-semibold text-surface-900">
                        {(usage.total_mb / 1024).toFixed(2)}
                      </td>
                    </tr>
                  ))}
                  {(!voucher.mac_usage || voucher.mac_usage.length === 0) && (
                    <tr>
                      <td colSpan={4} className="px-4 py-8 text-center text-surface-400">
                        No MAC usage data
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {voucher.notes && (
            <div>
              <h4 className="mb-2 text-sm font-semibold text-surface-800">Notes</h4>
              <p className="rounded-xl bg-surface-50 p-3 text-sm text-surface-600">
                {voucher.notes}
              </p>
            </div>
          )}
        </div>

        <div className="flex justify-end border-t border-surface-200 bg-surface-50 px-6 py-4">
          <button
            onClick={onClose}
            className="rounded-xl bg-primary-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-primary-700"
          >
            Close
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}

function DeleteModal({
  isOpen,
  voucher,
  onClose,
  onConfirm,
  deleting,
}: {
  isOpen: boolean;
  voucher: Voucher | null;
  onClose: () => void;
  onConfirm: () => void;
  deleting: boolean;
}) {
  if (!isOpen || !voucher) return null;

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-sm animate-fade-in">
      <div className="w-full max-w-md rounded-2xl border border-surface-200 bg-white p-6 shadow-2xl">
        <h3 className="text-lg font-bold text-surface-900">Delete Voucher?</h3>
        <p className="mt-2 text-sm text-surface-600">
          This will permanently delete <strong>{voucher.voucher_code}</strong> for{' '}
          <strong>{voucher.client_name}</strong>. This action cannot be undone.
        </p>
        <div className="mt-6 flex justify-end gap-3">
          <button
            onClick={onClose}
            className="rounded-xl border border-surface-300 px-4 py-2.5 text-sm font-medium text-surface-700 hover:bg-surface-50"
          >
            Cancel
          </button>
          <button
            onClick={onConfirm}
            disabled={deleting}
            className="rounded-xl bg-red-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
          >
            {deleting ? 'Deleting...' : 'Delete'}
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}

const SORT_OPTIONS: { value: string; label: string; order: 'asc' | 'desc' }[] = [
  { value: 'client_name', label: 'Client Name', order: 'asc' },
  { value: 'voucher_code', label: 'Voucher Code', order: 'asc' },
  { value: 'start_date', label: 'Start Date', order: 'desc' },
  { value: 'created_at:desc', label: 'Newest', order: 'desc' },
  { value: 'created_at:asc', label: 'Oldest', order: 'asc' },
  { value: 'usage_percentage:desc', label: 'Highest Usage', order: 'desc' },
  { value: 'usage_percentage:asc', label: 'Lowest Usage', order: 'asc' },
  { value: 'remaining_gb:desc', label: 'Highest Remaining', order: 'desc' },
  { value: 'remaining_gb:asc', label: 'Lowest Remaining', order: 'asc' },
  { value: 'quota_gb:desc', label: 'Highest Quota', order: 'desc' },
  { value: 'quota_gb:asc', label: 'Lowest Quota', order: 'asc' },
];

export default function VoucherManagement() {
  const { addToast } = useToast();
  const [vouchers, setVouchers] = useState<Voucher[]>([]);
  const [stats, setStats] = useState<VoucherStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [updating, setUpdating] = useState(false);
  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');
  const [datePreset, setDatePreset] = useState('all');
  const [customFrom, setCustomFrom] = useState('');
  const [customTo, setCustomTo] = useState('');
  const [sortKey, setSortKey] = useState('client_name');
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(0);
  const [total, setTotal] = useState(0);

  const [modalOpen, setModalOpen] = useState(false);
  const [modalMode, setModalMode] = useState<'create' | 'edit'>('create');
  const [editDetail, setEditDetail] = useState<VoucherDetail | null>(null);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [selectedDetail, setSelectedDetail] = useState<VoucherDetail | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Voucher | null>(null);
  const [deleting, setDeleting] = useState(false);

  const { sortBy, sortOrder } = useMemo(() => {
    if (sortKey.includes(':')) {
      const [field, order] = sortKey.split(':');
      return { sortBy: field, sortOrder: order as 'asc' | 'desc' };
    }
    const opt = SORT_OPTIONS.find((o) => o.value === sortKey);
    return { sortBy: sortKey, sortOrder: opt?.order || 'asc' };
  }, [sortKey]);

  useEffect(() => {
    const t = setTimeout(() => {
      setSearch(searchInput);
      setPage(1);
    }, 300);
    return () => clearTimeout(t);
  }, [searchInput]);

  const fetchVouchers = useCallback(async () => {
    setLoading(true);
    try {
      const params: Record<string, string | number> = {
        page,
        page_size: 50,
        sort_by: sortBy,
        sort_order: sortOrder,
      };
      if (search) params.search = search;
      if (status) params.status = status;
      if (datePreset === 'custom') {
        if (customFrom) params.date_from = customFrom;
        if (customTo) params.date_to = customTo;
      } else if (datePreset !== 'all') {
        params.date_preset = datePreset;
      }

      const res = await api.get<PaginatedResponse<Voucher>>('/vouchers', { params });
      setVouchers(res.data.items);
      setTotalPages(res.data.total_pages);
      setTotal(res.data.total);
    } catch {
      addToast('error', 'Failed to fetch vouchers');
    } finally {
      setLoading(false);
    }
  }, [page, search, status, sortBy, sortOrder, datePreset, customFrom, customTo, addToast]);

  const fetchStats = useCallback(async () => {
    try {
      const res = await api.get<VoucherStats>('/vouchers/stats');
      setStats(res.data);
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    setPage(1);
  }, [status, sortKey, datePreset, customFrom, customTo]);

  useEffect(() => {
    fetchVouchers();
    fetchStats();
  }, [fetchVouchers, fetchStats]);

  const refreshAll = async () => {
    await Promise.all([fetchVouchers(), fetchStats()]);
  };

  const handleOpenDetails = async (voucher: Voucher) => {
    try {
      const res = await api.get<VoucherDetail>(`/vouchers/${voucher.id}`);
      setSelectedDetail(res.data);
      setDetailsOpen(true);
    } catch {
      addToast('error', 'Failed to load voucher details');
    }
  };

  const handleOpenEdit = async (voucher: Voucher) => {
    try {
      const res = await api.get<VoucherDetail>(`/vouchers/${voucher.id}`);
      setEditDetail(res.data);
      setModalMode('edit');
      setModalOpen(true);
    } catch {
      addToast('error', 'Failed to load voucher for editing');
    }
  };

  const handleSaveVoucher = async (data: VoucherCreate | VoucherUpdate) => {
    try {
      if (modalMode === 'create') {
        await api.post('/vouchers', data);
        addToast('success', 'Voucher added');
      } else {
        await api.put(`/vouchers/${editDetail?.id}`, data);
        addToast('success', 'Voucher updated');
      }
      await refreshAll();
    } catch (error: unknown) {
      const detail =
        (error as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        'Failed to save voucher';
      addToast('error', detail);
      throw error;
    }
  };

  const handleDeleteConfirm = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await api.delete(`/vouchers/${deleteTarget.id}`);
      addToast('success', 'Voucher deleted');
      setDeleteTarget(null);
      await refreshAll();
    } catch {
      addToast('error', 'Failed to delete voucher');
    } finally {
      setDeleting(false);
    }
  };

  const handleRecalculate = async () => {
    setUpdating(true);
    try {
      await api.post('/vouchers/recalculate-all');
      addToast('success', 'Voucher usage updated');
      await refreshAll();
    } catch {
      addToast('error', 'Failed to recalculate usage');
    } finally {
      setUpdating(false);
    }
  };

  const handleExport = async (format: 'csv' | 'xlsx') => {
    try {
      const params: Record<string, string> = { format };
      if (search) params.search = search;
      if (status) params.status = status;
      if (datePreset === 'custom') {
        if (customFrom) params.date_from = customFrom;
        if (customTo) params.date_to = customTo;
      } else if (datePreset !== 'all') {
        params.date_preset = datePreset;
      }

      const res = await api.get('/vouchers/export', {
        params,
        responseType: 'blob',
      });
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const a = document.createElement('a');
      a.href = url;
      a.download = `vouchers.${format === 'xlsx' ? 'csv' : format}`;
      a.click();
      window.URL.revokeObjectURL(url);
      addToast('success', `Exported as ${format.toUpperCase()}`);
    } catch {
      addToast('error', 'Export failed');
    }
  };

  if (loading && vouchers.length === 0) {
    return (
      <div className="page animate-fade-in">
        <div className="skeleton" style={{ height: 40, width: 280 }} />
        <div className="stat-grid">
          {[...Array(7)].map((_, i) => (
            <div key={i} className="skeleton" style={{ height: 96, borderRadius: 16 }} />
          ))}
        </div>
        <div className="skeleton" style={{ height: 64, borderRadius: 16 }} />
        <div className="voucher-grid">
          {[...Array(4)].map((_, i) => (
            <div key={i} className="skeleton" style={{ height: 260, borderRadius: 16 }} />
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="page animate-fade-in">
      <div className="page-header">
        <div>
          <h1 className="page-title">Voucher Management</h1>
          <p className="page-subtitle">Manage customer vouchers and monitor data usage.</p>
        </div>
        <div className="page-actions">
          <button
            onClick={handleRecalculate}
            disabled={updating}
            className="btn btn-secondary"
          >
            <RefreshCw size={16} className={updating ? 'animate-spin' : ''} />
            Recalculate
          </button>
          <div style={{ position: 'relative' }}>
            <details>
              <summary className="btn btn-secondary" style={{ listStyle: 'none' }}>
                <Download size={16} />
                Export
              </summary>
              <div
                style={{
                  position: 'absolute',
                  right: 0,
                  marginTop: 6,
                  width: 140,
                  background: '#fff',
                  border: '1px solid var(--color-surface-200)',
                  borderRadius: 12,
                  boxShadow: '0 8px 24px rgba(15,23,42,0.12)',
                  overflow: 'hidden',
                  zIndex: 20,
                }}
              >
                <button
                  onClick={() => handleExport('csv')}
                  className="btn"
                  style={{ width: '100%', justifyContent: 'flex-start', borderRadius: 0 }}
                >
                  CSV
                </button>
                <button
                  onClick={() => handleExport('xlsx')}
                  className="btn"
                  style={{ width: '100%', justifyContent: 'flex-start', borderRadius: 0 }}
                >
                  Excel
                </button>
              </div>
            </details>
          </div>
          <button
            onClick={() => {
              setModalMode('create');
              setEditDetail(null);
              setModalOpen(true);
            }}
            className="btn btn-primary"
          >
            <Plus size={16} />
            Add Voucher
          </button>
        </div>
      </div>

      {updating && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            padding: '12px 16px',
            borderRadius: 12,
            border: '1px solid var(--color-primary-200)',
            background: 'var(--color-primary-50)',
            color: 'var(--color-primary-800)',
            fontSize: 14,
          }}
        >
          <Loader2 size={16} className="animate-spin" />
          Updating voucher usage...
        </div>
      )}

      {stats && (
        <div className="stat-grid">
          <StatCard label="Total Vouchers" value={stats.total_vouchers} accent="bg-primary-500" />
          <StatCard label="Active" value={stats.active_vouchers} accent="bg-emerald-500" />
          <StatCard label="Nearly Full" value={stats.nearly_full_vouchers} accent="bg-yellow-500" />
          <StatCard label="Quota Exceeded" value={stats.exceeded_vouchers} accent="bg-red-500" />
          <StatCard
            label="Total Data Used"
            value={`${stats.total_used_gb.toFixed(1)} GB`}
            accent="bg-orange-500"
          />
          <StatCard
            label="Total Remaining"
            value={`${stats.total_remaining_gb.toFixed(1)} GB`}
            accent="bg-sky-500"
          />
          <StatCard
            label="Total Revenue"
            value={`$${stats.total_revenue.toFixed(2)}`}
            accent="bg-violet-500"
          />
        </div>
      )}

      <div className="filter-bar">
        <div className="filter-row">
          <div className="search-wrap">
            <Search size={16} className="search-icon" />
            <input
              type="text"
              className="field"
              placeholder="Search by voucher code, client name, or MAC..."
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
            />
          </div>

          <select className="field" style={{ width: 'auto', minWidth: 140 }} value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All Status</option>
            <option value="active">Active</option>
            <option value="nearly_full">Nearly Full</option>
            <option value="full">Full</option>
            <option value="exceeded">Exceeded</option>
          </select>

          <select className="field" style={{ width: 'auto', minWidth: 140 }} value={datePreset} onChange={(e) => setDatePreset(e.target.value)}>
            <option value="all">All Dates</option>
            <option value="today">Today</option>
            <option value="7d">Last 7 Days</option>
            <option value="30d">Last 30 Days</option>
            <option value="custom">Custom</option>
          </select>

          <select className="field" style={{ width: 'auto', minWidth: 160 }} value={sortKey} onChange={(e) => setSortKey(e.target.value)}>
            {SORT_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        {datePreset === 'custom' && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12 }}>
            <input type="date" className="field" style={{ width: 'auto' }} value={customFrom} onChange={(e) => setCustomFrom(e.target.value)} />
            <input type="date" className="field" style={{ width: 'auto' }} value={customTo} onChange={(e) => setCustomTo(e.target.value)} />
          </div>
        )}
      </div>

      {vouchers.length === 0 ? (
        <div className="empty-state">
          <div
            style={{
              width: 64,
              height: 64,
              margin: '0 auto 16px',
              borderRadius: 16,
              background: 'var(--color-primary-50)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <Ticket size={32} color="var(--color-primary-500)" />
          </div>
          {search || status || datePreset !== 'all' ? (
            <>
              <p style={{ fontSize: 16, fontWeight: 600, color: 'var(--color-surface-800)' }}>
                No matching vouchers
              </p>
              <p style={{ marginTop: 6, fontSize: 14, color: 'var(--color-surface-500)' }}>
                Try adjusting your search or filters.
              </p>
            </>
          ) : (
            <>
              <p style={{ fontSize: 16, fontWeight: 600, color: 'var(--color-surface-800)' }}>
                No vouchers have been created yet.
              </p>
              <p style={{ marginTop: 6, fontSize: 14, color: 'var(--color-surface-500)' }}>
                Create your first voucher to start tracking client data usage.
              </p>
              <button
                onClick={() => {
                  setModalMode('create');
                  setEditDetail(null);
                  setModalOpen(true);
                }}
                className="btn btn-primary"
                style={{ marginTop: 24 }}
              >
                <Plus size={16} />
                Create Voucher
              </button>
            </>
          )}
        </div>
      ) : (
        <div className="voucher-grid">
          {vouchers.map((voucher) => {
            const colors = statusColors[voucher.status] || statusColors.active;
            return (
              <div key={voucher.id} className="voucher-card">
                <div className="voucher-card-top">
                  <div style={{ minWidth: 0 }}>
                    <div
                      style={{
                        fontSize: 16,
                        fontWeight: 700,
                        color: 'var(--color-surface-900)',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {voucher.client_name}
                    </div>
                    <div
                      style={{
                        marginTop: 4,
                        fontSize: 12,
                        fontFamily: 'ui-monospace, monospace',
                        color: 'var(--color-surface-500)',
                      }}
                    >
                      Voucher: {voucher.voucher_code}
                    </div>
                  </div>
                  <span className={`badge ${colors.badge}`}>
                    <span className={`badge-dot ${statusDot[voucher.status]}`} />
                    {statusLabels[voucher.status] || voucher.status}
                  </span>
                </div>

                <div className="voucher-metrics">
                  <div>
                    <div className="metric-label">Amount</div>
                    <div className="metric-value">${voucher.amount.toFixed(2)}</div>
                  </div>
                  <div>
                    <div className="metric-label">Quota</div>
                    <div className="metric-value">{voucher.quota_gb} GB</div>
                  </div>
                  <div>
                    <div className="metric-label">Used</div>
                    <div className="metric-value">{voucher.used_gb} GB</div>
                  </div>
                  <div>
                    <div className="metric-label">Remaining</div>
                    <div className="metric-value">{voucher.remaining_gb} GB</div>
                  </div>
                </div>

                <ProgressBar percentage={voucher.usage_percentage} />

                <div className="voucher-meta">
                  <span>
                    Start Date:{' '}
                    <strong style={{ color: 'var(--color-surface-700)' }}>
                      {formatDate(voucher.start_date)}
                    </strong>
                  </span>
                  <span>
                    MAC Addresses:{' '}
                    <strong style={{ color: 'var(--color-surface-700)' }}>
                      {voucher.mac_count}
                    </strong>
                  </span>
                  <span>
                    Last Updated:{' '}
                    <strong style={{ color: 'var(--color-surface-700)' }}>
                      {formatDateTime(voucher.updated_at)}
                    </strong>
                  </span>
                </div>

                <div className="voucher-actions">
                  <button onClick={() => handleOpenDetails(voucher)} className="btn btn-ghost">
                    <Eye size={14} />
                    Details
                  </button>
                  <button onClick={() => handleOpenEdit(voucher)} className="btn btn-amber">
                    <Pencil size={14} />
                    Edit
                  </button>
                  <button onClick={() => setDeleteTarget(voucher)} className="btn btn-danger">
                    <Trash2 size={14} />
                    Delete
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {totalPages > 1 && (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 12 }}>
          <button
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            disabled={page === 1}
            className="btn btn-secondary"
            style={{ opacity: page === 1 ? 0.4 : 1 }}
          >
            Previous
          </button>
          <span style={{ fontSize: 14, color: 'var(--color-surface-600)' }}>
            Page {page} of {totalPages} ({total} vouchers)
          </span>
          <button
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            disabled={page === totalPages}
            className="btn btn-secondary"
            style={{ opacity: page === totalPages ? 0.4 : 1 }}
          >
            Next
          </button>
        </div>
      )}

      <VoucherModal
        isOpen={modalOpen}
        mode={modalMode}
        initial={editDetail}
        onClose={() => setModalOpen(false)}
        onSave={handleSaveVoucher}
      />
      <DetailsModal
        isOpen={detailsOpen}
        voucher={selectedDetail}
        onClose={() => setDetailsOpen(false)}
      />
      <DeleteModal
        isOpen={!!deleteTarget}
        voucher={deleteTarget}
        onClose={() => setDeleteTarget(null)}
        onConfirm={handleDeleteConfirm}
        deleting={deleting}
      />
    </div>
  );
}
