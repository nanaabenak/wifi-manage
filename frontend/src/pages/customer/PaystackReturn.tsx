import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import type { CustomerPayment, CustomerSubscription } from '../../types';

/**
 * Paystack Hosted Checkout return URL.
 * Always server-verifies via POST /payments/paystack/verify — never trust the redirect alone.
 */
export default function CustomerPaystackReturn() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { addToast } = useToast();
  const [message, setMessage] = useState('Verifying your payment with Paystack…');
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const reference =
      params.get('reference') || params.get('trxref') || params.get('ref') || '';

    (async () => {
      if (!reference) {
        setMessage('Missing Paystack reference. Check payment history.');
        setFailed(true);
        return;
      }

      try {
        // Server-side verify (amount/currency/status). May 409 if still processing.
        await api.post<CustomerSubscription>('/payments/paystack/verify', { reference });
      } catch {
        // Webhook may still be in flight — fall through to status from payments/me
        if (!cancelled) {
          setMessage('Confirming status from our servers…');
        }
      }

      try {
        const res = await api.get<CustomerPayment[]>('/payments/me');
        if (cancelled) return;
        const payment =
          res.data.find((p) => p.transaction_reference === reference) ||
          res.data.find((p) => p.paystack_reference === reference);
        if (!payment) {
          setFailed(true);
          setMessage('Payment not found yet. It may still be processing.');
          return;
        }
        navigate(`/c/payments/status/${payment.id}`, { replace: true });
      } catch {
        if (!cancelled) {
          setFailed(true);
          setMessage('Could not load payment status.');
          addToast('error', 'Could not confirm payment status');
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [params, navigate, addToast]);

  return (
    <div className="customer-page animate-fade-in">
      <h1 className="customer-page-title">Returning from Paystack</h1>
      <div className="customer-panel" style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
        {!failed && <Loader2 size={18} className="animate-spin" />}
        <span>{message}</span>
      </div>
      {failed && (
        <Link to="/c/payments" className="customer-inline-link">
          Open payment history
        </Link>
      )}
    </div>
  );
}
