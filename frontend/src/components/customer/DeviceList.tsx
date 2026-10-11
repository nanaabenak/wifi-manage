import { Loader2 } from 'lucide-react';
import type { SubscriptionDevice } from '../../types';
import {
  countOnlineDevices,
  deviceSlotSummary,
} from '../../features/usage/usageView';
import { formatBytes, formatDateTime } from '../../utils/formatters';

type Props = {
  devices: SubscriptionDevice[];
  maxDevices: number;
  busyId?: number | null;
  onDisconnect: (deviceId: number) => void;
  /** When false, still show disconnect but explain honesty after action via toast */
  disconnectSupported?: boolean;
  disabled?: boolean;
};

export default function DeviceList({
  devices,
  maxDevices,
  busyId,
  onDisconnect,
  disconnectSupported = true,
  disabled = false,
}: Props) {
  const online = countOnlineDevices(devices);
  const slots = deviceSlotSummary(online, maxDevices);

  return (
    <div data-testid="device-list">
      <div
        className="customer-panel"
        data-testid="device-slots"
        data-at-limit={slots.atLimit ? 'true' : 'false'}
        style={{
          marginBottom: 12,
          borderColor: slots.atLimit ? '#fcd34d' : undefined,
          background: slots.atLimit ? '#fffbeb' : undefined,
        }}
      >
        <div className="customer-panel-label">Device limit</div>
        <div style={{ fontWeight: 700, marginTop: 6, fontSize: 16 }}>{slots.label}</div>
        {slots.atLimit && (
          <p
            data-testid="device-limit-reached"
            style={{ margin: '8px 0 0', fontSize: 13, color: '#92400e' }}
          >
            Both slots are taken. Disconnect a device below to free a slot for another phone or
            laptop.
          </p>
        )}
        {!disconnectSupported && (
          <p style={{ margin: '8px 0 0', fontSize: 12, color: 'var(--color-surface-500)' }}>
            Instant network kick may be unavailable; requesting disconnect still frees the
            NetManager slot when the session goes idle.
          </p>
        )}
      </div>

      {devices.length === 0 && (
        <div className="customer-panel">No devices seen on this subscription yet.</div>
      )}

      {devices.map((d) => {
        const canDisconnect =
          !disabled && (d.status === 'online' || d.status === 'disconnect_requested');
        return (
          <div
            key={d.id}
            className="customer-panel"
            data-testid={`device-row-${d.id}`}
            style={{ marginBottom: 10 }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10 }}>
              <div>
                <div style={{ fontWeight: 700 }}>
                  {d.device_name || d.mac_display || d.mac_normalized}
                </div>
                <div style={{ fontSize: 12, color: 'var(--color-surface-500)', marginTop: 4 }}>
                  {d.mac_display || d.mac_normalized}
                  {d.ip_address ? ` · ${d.ip_address}` : ''}
                </div>
              </div>
              <span
                style={{
                  fontSize: 11,
                  fontWeight: 700,
                  textTransform: 'uppercase',
                  color: d.status === 'online' ? '#065f46' : 'var(--color-surface-500)',
                }}
              >
                {d.status.replace(/_/g, ' ')}
              </span>
            </div>
            <p style={{ margin: '8px 0 0', fontSize: 12, color: 'var(--color-surface-500)' }}>
              Traffic {formatBytes(Number(d.total_traffic_mb) || 0)}
              {d.connected_at ? ` · connected ${formatDateTime(d.connected_at)}` : ''}
            </p>
            {canDisconnect && (
              <button
                type="button"
                className="btn btn-danger"
                data-testid={`disconnect-${d.id}`}
                style={{ marginTop: 12, flex: 'none', justifyContent: 'center', width: '100%' }}
                disabled={busyId === d.id}
                onClick={() => onDisconnect(d.id)}
              >
                {busyId === d.id ? <Loader2 size={16} className="animate-spin" /> : null}
                {busyId === d.id ? 'Disconnecting…' : 'Disconnect'}
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
}
