import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  Home,
  CreditCard,
  User,
  LayoutGrid,
  LogOut,
  Activity,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

const navItems = [
  { to: '/c/home', label: 'Home', icon: Home },
  { to: '/c/plans', label: 'Plans', icon: LayoutGrid },
  { to: '/c/usage', label: 'Usage', icon: Activity },
  { to: '/c/payments', label: 'Payments', icon: CreditCard },
  { to: '/c/profile', label: 'Profile', icon: User },
];

export default function CustomerLayout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const display =
    user?.full_name?.trim() || user?.email || user?.username || 'Account';

  const handleLogout = () => {
    logout();
    navigate('/c/login', { replace: true });
  };

  return (
    <div className="customer-shell">
      <header className="customer-topbar">
        <div>
          <div className="customer-brand">NetManager</div>
          <div className="customer-topbar-sub">{display}</div>
        </div>
        <button
          type="button"
          className="btn btn-ghost"
          onClick={handleLogout}
          aria-label="Sign out"
          style={{ flex: 'none', padding: '8px 10px' }}
        >
          <LogOut size={18} />
        </button>
      </header>

      <main className="customer-main">
        <Outlet />
      </main>

      <nav className="customer-nav" aria-label="Customer">
        {navItems.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              `customer-nav-link${isActive ? ' is-active' : ''}`
            }
          >
            <Icon size={20} strokeWidth={2} />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
