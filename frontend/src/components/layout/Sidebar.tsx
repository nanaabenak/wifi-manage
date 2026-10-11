import { NavLink } from 'react-router-dom';
import {
  Activity,
  Upload,
  ChevronLeft,
  ChevronRight,
  Wifi,
  Ticket,
  Banknote,
  LayoutDashboard,
  Users,
  CreditCard,
  Wallet,
  Cog,
  ScrollText,
  Layers,
} from 'lucide-react';
import { useSidebar } from './Layout';

const navItems = [
  { path: '/dashboard', label: 'Overview', icon: LayoutDashboard },
  { path: '/customers', label: 'Customers', icon: Users },
  { path: '/subscriptions', label: 'Subscriptions', icon: CreditCard },
  { path: '/payments', label: 'Payments', icon: Banknote },
  { path: '/plans', label: 'Plans', icon: Layers },
  { path: '/accounting', label: 'Accounting', icon: Wallet },
  { path: '/jobs', label: 'Jobs', icon: Cog },
  { path: '/audit', label: 'Audit', icon: ScrollText },
  { path: '/uploads', label: 'Uploads', icon: Upload },
  { path: '/traffic', label: 'Traffic Logs', icon: Activity },
  { path: '/vouchers', label: 'Vouchers', icon: Ticket },
];

export default function Sidebar() {
  const { collapsed, toggle } = useSidebar();
  const width = collapsed ? 72 : 260;

  return (
    <aside className="app-sidebar" style={{ width }}>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 12,
          height: 64,
          padding: '0 16px',
          borderBottom: '1px solid var(--color-surface-200)',
        }}
      >
        <div
          style={{
            width: 36,
            height: 36,
            borderRadius: 12,
            flexShrink: 0,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            background: 'linear-gradient(135deg, var(--color-primary-500), var(--color-primary-700))',
            boxShadow: '0 8px 16px -8px rgba(99, 102, 241, 0.5)',
          }}
        >
          <Wifi size={18} color="#fff" />
        </div>
        {!collapsed && (
          <div style={{ overflow: 'hidden' }}>
            <div style={{ fontSize: 14, fontWeight: 700, color: 'var(--color-surface-900)' }}>
              NetManager
            </div>
            <div style={{ fontSize: 10, color: 'var(--color-surface-500)' }}>
              Admin console
            </div>
          </div>
        )}
      </div>

      <nav style={{ flex: 1, overflowY: 'auto', padding: '12px 8px' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          {navItems.map(({ path, label, icon: Icon }) => (
            <NavLink
              key={path}
              to={path}
              style={({ isActive }) => ({
                display: 'flex',
                alignItems: 'center',
                gap: 12,
                padding: '10px 12px',
                borderRadius: 12,
                fontSize: 14,
                fontWeight: 500,
                textDecoration: 'none',
                color: isActive ? 'var(--color-primary-700)' : 'var(--color-surface-600)',
                background: isActive ? 'var(--color-primary-50)' : 'transparent',
              })}
            >
              <Icon size={18} style={{ flexShrink: 0 }} />
              {!collapsed && <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{label}</span>}
            </NavLink>
          ))}
        </div>
      </nav>

      <div style={{ padding: 8, borderTop: '1px solid var(--color-surface-200)' }}>
        <button
          onClick={toggle}
          className="btn btn-secondary"
          style={{ width: '100%', padding: '8px 12px' }}
        >
          {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
          {!collapsed && <span>Collapse</span>}
        </button>
      </div>
    </aside>
  );
}
