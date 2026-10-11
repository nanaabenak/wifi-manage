import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Wifi, Eye, EyeOff, Loader2 } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';

function errMessage(err: unknown, fallback: string): string {
  const detail = (err as { response?: { data?: { detail?: unknown; error?: string } } })
    ?.response?.data;
  if (typeof detail?.detail === 'string') return detail.detail;
  if (typeof detail?.error === 'string') return detail.error;
  return fallback;
}

export default function CustomerLogin() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPass, setShowPass] = useState(false);
  const [loading, setLoading] = useState(false);
  const { loginCustomer } = useAuth();
  const { addToast } = useToast();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email || !password) return;
    setLoading(true);
    try {
      await loginCustomer({ email: email.trim(), password });
      addToast('success', 'Welcome back');
      navigate('/c/home', { replace: true });
    } catch (err) {
      addToast('error', errMessage(err, 'Login failed'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="customer-auth-screen">
      <div className="customer-auth-card animate-fade-in">
        <div className="customer-auth-logo">
          <div className="customer-auth-icon">
            <Wifi size={28} color="#fff" />
          </div>
          <h1>NetManager</h1>
          <p>Sign in to manage your Wi‑Fi access</p>
        </div>

        <form onSubmit={handleSubmit} className="customer-auth-form">
          <label>
            Email
            <input
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="field"
              placeholder="you@example.com"
              required
              autoFocus
            />
          </label>

          <label>
            Password
            <div className="customer-pass-wrap">
              <input
                type={showPass ? 'text' : 'password'}
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="field"
                placeholder="Your password"
                required
              />
              <button
                type="button"
                className="customer-pass-toggle"
                onClick={() => setShowPass((v) => !v)}
                aria-label={showPass ? 'Hide password' : 'Show password'}
              >
                {showPass ? <EyeOff size={18} /> : <Eye size={18} />}
              </button>
            </div>
          </label>

          <button type="submit" className="btn btn-primary" disabled={loading} style={{ width: '100%', justifyContent: 'center' }}>
            {loading ? <Loader2 size={18} className="animate-spin" /> : null}
            {loading ? 'Signing in…' : 'Sign in'}
          </button>
        </form>

        <p className="customer-auth-footer">
          New here? <Link to="/c/register">Create an account</Link>
        </p>
        <p className="customer-auth-footer" style={{ marginTop: 8 }}>
          Already have a voucher?{' '}
          <Link to="/c/voucher-lookup">Enter your code to see usage</Link>
        </p>
        <p className="customer-auth-admin-link">
          <Link to="/login">Admin sign-in</Link>
        </p>
      </div>
    </div>
  );
}
