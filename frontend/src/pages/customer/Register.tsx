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

export default function CustomerRegister() {
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [showPass, setShowPass] = useState(false);
  const [loading, setLoading] = useState(false);
  const { registerCustomer } = useAuth();
  const { addToast } = useToast();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email || !password) return;
    setLoading(true);
    try {
      await registerCustomer({
        email: email.trim(),
        password,
        full_name: fullName.trim(),
        phone: phone.trim() || undefined,
      });
      addToast('success', 'Account created');
      navigate('/c/home', { replace: true });
    } catch (err) {
      addToast('error', errMessage(err, 'Registration failed'));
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
          <h1>Create account</h1>
          <p>Register to buy plans and manage access</p>
        </div>

        <form onSubmit={handleSubmit} className="customer-auth-form">
          <label>
            Full name
            <input
              type="text"
              autoComplete="name"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="field"
              placeholder="Optional"
            />
          </label>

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
            />
          </label>

          <label>
            Phone
            <input
              type="tel"
              autoComplete="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              className="field"
              placeholder="Optional"
            />
          </label>

          <label>
            Password
            <div className="customer-pass-wrap">
              <input
                type={showPass ? 'text' : 'password'}
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="field"
                placeholder="At least 8 characters"
                minLength={8}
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
            {loading ? 'Creating…' : 'Create account'}
          </button>
        </form>

        <p className="customer-auth-footer">
          Already have an account? <Link to="/c/login">Sign in</Link>
          {' · '}
          <Link to="/c/voucher-lookup">Check voucher usage</Link>
        </p>
      </div>
    </div>
  );
}
