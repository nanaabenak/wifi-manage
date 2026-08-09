import { useNavigate } from 'react-router-dom';
import { LogOut } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

export default function Header() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  return (
    <header className="app-header">
      <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
        <div
          style={{
            width: 36,
            height: 36,
            borderRadius: '999px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            background: 'linear-gradient(135deg, var(--color-primary-400), var(--color-primary-600))',
            color: '#fff',
            fontSize: 12,
            fontWeight: 700,
            textTransform: 'uppercase',
          }}
        >
          {user?.username?.[0] || 'A'}
        </div>
        <div className="hidden sm:block">
          <div style={{ fontSize: 14, fontWeight: 600, color: 'var(--color-surface-800)' }}>
            {user?.username}
          </div>
          <div style={{ fontSize: 11, color: 'var(--color-surface-500)', textTransform: 'capitalize' }}>
            {user?.role}
          </div>
        </div>
        <button
          onClick={() => {
            logout();
            navigate('/login');
          }}
          title="Logout"
          style={{
            padding: 8,
            borderRadius: 8,
            border: 'none',
            background: 'transparent',
            color: 'var(--color-surface-400)',
            cursor: 'pointer',
          }}
        >
          <LogOut size={16} />
        </button>
      </div>
    </header>
  );
}
