import { useCallback, useEffect, useState } from 'react';
import { useDropzone } from 'react-dropzone';
import { FileText, CheckCircle, AlertCircle, Clock, Loader2, Users, Activity } from 'lucide-react';
import api from '../api/client';
import { useToast } from '../context/ToastContext';
import type { UploadHistory, UploadTask } from '../types';
import { formatDateTime } from '../utils/formatters';

export default function Uploads() {
  const [history, setHistory] = useState<UploadHistory[]>([]);
  const [activeTask, setActiveTask] = useState<UploadTask | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadType, setUploadType] = useState<'clients' | 'traffic'>('clients');
  const { addToast } = useToast();

  const fetchHistory = async () => {
    try { const res = await api.get('/uploads/history'); setHistory(res.data.items); } catch { }
  };

  useEffect(() => { fetchHistory(); }, []);

  const doUpload = useCallback(async (acceptedFiles: File[], fileType: 'clients' | 'traffic') => {
    if (acceptedFiles.length === 0) return;
    const file = acceptedFiles[0];
    setUploading(true);
    setUploadType(fileType);
    try {
      const formData = new FormData();
      formData.append('file', file);
      const res = await api.post(`/uploads?file_type=${fileType}`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      const taskId = res.data.task_id;
      addToast('info', `Uploading ${fileType} file...`);

      const poll = setInterval(async () => {
        try {
          const statusRes = await api.get(`/uploads/status/${taskId}`);
          setActiveTask(statusRes.data);
          if (statusRes.data.status === 'completed' || statusRes.data.status === 'failed') {
            clearInterval(poll);
            setUploading(false);
            if (statusRes.data.status === 'completed') {
              addToast('success', statusRes.data.message);
              if (fileType === 'traffic') {
                addToast('info', 'Voucher usage updated');
              }
            } else {
              addToast('error', statusRes.data.message || 'Import failed');
            }
            fetchHistory();
            setTimeout(() => setActiveTask(null), 5000);
          }
        } catch { clearInterval(poll); setUploading(false); }
      }, 1000);
    } catch (err: any) {
      addToast('error', err.response?.data?.error || 'Upload failed');
      setUploading(false);
    }
  }, []);

  const clientDropzone = useDropzone({
    onDrop: (files) => doUpload(files, 'clients'),
    accept: { 'text/csv': ['.csv'], 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': ['.xlsx'] },
    maxFiles: 1,
    disabled: uploading,
  });

  const trafficDropzone = useDropzone({
    onDrop: (files) => doUpload(files, 'traffic'),
    accept: { 'text/csv': ['.csv'], 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': ['.xlsx'] },
    maxFiles: 1,
    disabled: uploading,
  });

  return (
    <div className="page animate-fade-in">
      <div>
        <h1 className="page-title">File Uploads</h1>
        <p className="page-subtitle">
          Import client lists and traffic logs. Voucher usage updates automatically after traffic
          imports.
        </p>
      </div>

      {/* Two Upload Zones */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 24 }}>
        {/* Client Upload Zone */}
        <div className="space-y-3">
          <div className="flex items-center gap-2">
            <Users className="w-5 h-5 text-primary-600" />
            <h2 className="text-base font-semibold text-surface-800">Upload Client List</h2>
          </div>
          <div {...clientDropzone.getRootProps()}
            className={`glass-card cursor-pointer transition-all duration-300 border-2 border-dashed
              ${clientDropzone.isDragActive ? 'border-primary-500 bg-primary-50/50' : 'border-surface-300 hover:border-primary-400'}
              ${uploading ? 'opacity-50 cursor-not-allowed' : ''}`}
            style={{ padding: '40px 24px' }}>
            <input {...clientDropzone.getInputProps()} />
            <div className="flex flex-col items-center text-center">
              {uploading && uploadType === 'clients' ? <Loader2 className="w-10 h-10 text-primary-500 animate-spin mb-3" /> :
                <Users className="w-10 h-10 text-surface-400 mb-3" />}
              <h3 className="text-base font-semibold text-surface-800 mb-1">
                {clientDropzone.isDragActive ? 'Drop client file here' : uploading && uploadType === 'clients' ? 'Processing...' : 'Drop client list here'}
              </h3>
              <p className="text-sm text-surface-500">Accepts XLSX and CSV files</p>
              <p className="text-xs text-surface-400 mt-2">Expected columns: Status, Accounts, IP, MAC, Auth Method</p>
            </div>
          </div>
        </div>

        {/* Traffic Upload Zone */}
        <div className="space-y-3">
          <div className="flex items-center gap-2">
            <Activity className="w-5 h-5 text-emerald-600" />
            <h2 className="text-base font-semibold text-surface-800">Upload Traffic Log</h2>
          </div>
          <div {...trafficDropzone.getRootProps()}
            className={`glass-card cursor-pointer transition-all duration-300 border-2 border-dashed
              ${trafficDropzone.isDragActive ? 'border-emerald-500 bg-emerald-50/50' : 'border-surface-300 hover:border-emerald-400'}
              ${uploading ? 'opacity-50 cursor-not-allowed' : ''}`}
            style={{ padding: '40px 24px' }}>
            <input {...trafficDropzone.getInputProps()} />
            <div className="flex flex-col items-center text-center">
              {uploading && uploadType === 'traffic' ? <Loader2 className="w-10 h-10 text-emerald-500 animate-spin mb-3" /> :
                <Activity className="w-10 h-10 text-surface-400 mb-3" />}
              <h3 className="text-base font-semibold text-surface-800 mb-1">
                {trafficDropzone.isDragActive ? 'Drop traffic file here' : uploading && uploadType === 'traffic' ? 'Processing...' : 'Drop traffic log here'}
              </h3>
              <p className="text-sm text-surface-500">Accepts XLSX and CSV files</p>
              <p className="text-xs text-surface-400 mt-2">Expected columns: IP, Client MAC, Total(MB), Online Time</p>
            </div>
          </div>
        </div>
      </div>

      {/* Active Task Progress */}
      {activeTask && (
        <div className="glass-card" style={{ padding: '20px 24px' }}>
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold text-surface-800">Import Progress</h3>
            <span className={`text-xs font-semibold px-2.5 py-1 rounded-full ${activeTask.status === 'completed' ? 'bg-emerald-100 text-emerald-700' : activeTask.status === 'failed' ? 'bg-red-100 text-red-700' : 'bg-blue-100 text-blue-700'}`}>
              {activeTask.status}
            </span>
          </div>
          <div className="w-full h-3 bg-surface-200 rounded-full overflow-hidden mb-2">
            <div className="h-full bg-gradient-to-r from-primary-500 to-primary-600 rounded-full transition-all duration-500" style={{ width: `${activeTask.progress}%` }} />
          </div>
          <p className="text-sm text-surface-500">{activeTask.message}</p>
        </div>
      )}

      {/* Upload History */}
      <div className="glass-card overflow-hidden">
        <div style={{ padding: '16px 24px' }} className="border-b border-surface-200">
          <h3 className="text-base font-semibold text-surface-800">Upload History</h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-surface-200">
                {['File', 'Type', 'Date', 'Total', 'Imported', 'Duplicates', 'Unmatched', 'Status'].map(h =>
                  <th key={h} style={{ padding: '12px 16px', fontSize: '13px' }} className="text-left font-semibold text-surface-500 uppercase tracking-wider">{h}</th>
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-surface-100">
              {history.length === 0 ? (
                <tr><td colSpan={8} style={{ padding: '48px 16px' }} className="text-center text-sm text-surface-400">No uploads yet — drop a file above to get started</td></tr>
              ) : history.map(u => (
                <tr key={u.id} className="hover:bg-surface-50 transition-colors">
                  <td style={{ padding: '12px 16px', fontSize: '13px' }} className="font-medium text-surface-900"><div className="flex items-center gap-2"><FileText className="w-4 h-4 text-surface-400 flex-shrink-0" />{u.filename}</div></td>
                  <td style={{ padding: '12px 16px' }}><span className={`text-xs font-medium px-2.5 py-1 rounded-full ${u.file_type === 'traffic' ? 'bg-emerald-100 text-emerald-700' : 'bg-primary-100 text-primary-700'}`}>{u.file_type}</span></td>
                  <td style={{ padding: '12px 16px', fontSize: '13px' }} className="text-surface-500">{formatDateTime(u.upload_date)}</td>
                  <td style={{ padding: '12px 16px', fontSize: '13px' }} className="text-surface-600">{u.total_rows}</td>
                  <td style={{ padding: '12px 16px', fontSize: '13px' }} className="font-medium text-emerald-600">{u.imported_rows}</td>
                  <td style={{ padding: '12px 16px', fontSize: '13px' }} className="text-amber-600">{u.duplicate_rows}</td>
                  <td style={{ padding: '12px 16px', fontSize: '13px' }} className="text-red-500">{u.unmatched_rows}</td>
                  <td style={{ padding: '12px 16px' }}>
                    {u.status === 'completed' ? <CheckCircle className="w-5 h-5 text-emerald-500" /> :
                      u.status === 'failed' ? <AlertCircle className="w-5 h-5 text-red-500" /> :
                        <Clock className="w-5 h-5 text-blue-500" />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
