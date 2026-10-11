import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import type { ReactNode } from 'react';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ThemeProvider } from './context/ThemeContext';
import { ToastProvider } from './context/ToastContext';
import Layout from './components/layout/Layout';
import CustomerLayout from './components/customer/CustomerLayout';
import Login from './pages/Login';
import TrafficLogs from './pages/TrafficLogs';
import Uploads from './pages/Uploads';
import VoucherManagement from './pages/VoucherManagement';
import ManualPayments from './pages/ManualPayments';
import AdminOverview from './pages/admin/Overview';
import AdminSubscriptions from './pages/admin/Subscriptions';
import AdminAccounting from './pages/admin/Accounting';
import AdminJobs from './pages/admin/Jobs';
import AdminPlans from './pages/admin/Plans';
import AdminCustomers from './pages/admin/Customers';
import AdminAudit from './pages/admin/Audit';
import CustomerLogin from './pages/customer/Login';
import CustomerRegister from './pages/customer/Register';
import CustomerHome from './pages/customer/Home';
import CustomerPlans from './pages/customer/Plans';
import CustomerPlanDetail from './pages/customer/PlanDetail';
import CustomerCheckout from './pages/customer/Checkout';
import CustomerPaymentStatus from './pages/customer/PaymentStatus';
import CustomerPaystackReturn from './pages/customer/PaystackReturn';
import CustomerSubscription from './pages/customer/Subscription';
import CustomerPayments from './pages/customer/Payments';
import CustomerProfile from './pages/customer/Profile';
import CustomerDevices from './pages/customer/Devices';
import CustomerUsage from './pages/customer/Usage';
import CustomerNotifications from './pages/customer/Notifications';
import CustomerVoucherLookup from './pages/customer/VoucherLookup';

function AdminRoute({ children }: { children: ReactNode }) {
  const { isAuthenticated, isAdmin } = useAuth();
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  if (!isAdmin) return <Navigate to="/c/home" replace />;
  return <>{children}</>;
}

function CustomerRoute({ children }: { children: ReactNode }) {
  const { isAuthenticated, isCustomer } = useAuth();
  if (!isAuthenticated) return <Navigate to="/c/login" replace />;
  if (!isCustomer) return <Navigate to="/dashboard" replace />;
  return <>{children}</>;
}

function AppRoutes() {
  const { isAuthenticated, isAdmin, isCustomer } = useAuth();

  return (
    <Routes>
      <Route
        path="/login"
        element={
          isAuthenticated ? (
            <Navigate to={isAdmin ? '/dashboard' : '/c/home'} replace />
          ) : (
            <Login />
          )
        }
      />

      <Route
        path="/c/login"
        element={
          isAuthenticated ? (
            <Navigate to={isCustomer ? '/c/home' : '/dashboard'} replace />
          ) : (
            <CustomerLogin />
          )
        }
      />
      <Route
        path="/c/register"
        element={
          isAuthenticated ? (
            <Navigate to={isCustomer ? '/c/home' : '/dashboard'} replace />
          ) : (
            <CustomerRegister />
          )
        }
      />
      <Route path="/c/voucher-lookup" element={<CustomerVoucherLookup />} />

      <Route
        path="/"
        element={
          <AdminRoute>
            <Layout />
          </AdminRoute>
        }
      >
        <Route index element={<Navigate to="/dashboard" replace />} />
        <Route path="dashboard" element={<AdminOverview />} />
        <Route path="customers" element={<AdminCustomers />} />
        <Route path="subscriptions" element={<AdminSubscriptions />} />
        <Route path="payments" element={<ManualPayments />} />
        <Route path="plans" element={<AdminPlans />} />
        <Route path="accounting" element={<AdminAccounting />} />
        <Route path="jobs" element={<AdminJobs />} />
        <Route path="audit" element={<AdminAudit />} />
        <Route path="uploads" element={<Uploads />} />
        <Route path="traffic" element={<TrafficLogs />} />
        <Route path="vouchers" element={<VoucherManagement />} />
      </Route>

      <Route
        path="/c"
        element={
          <CustomerRoute>
            <CustomerLayout />
          </CustomerRoute>
        }
      >
        <Route index element={<Navigate to="/c/home" replace />} />
        <Route path="home" element={<CustomerHome />} />
        <Route path="plans" element={<CustomerPlans />} />
        <Route path="plans/:planId" element={<CustomerPlanDetail />} />
        <Route path="checkout/:planId" element={<CustomerCheckout />} />
        <Route path="payments/return" element={<CustomerPaystackReturn />} />
        <Route path="payments/status/:paymentId" element={<CustomerPaymentStatus />} />
        <Route path="subscription" element={<CustomerSubscription />} />
        <Route path="payments" element={<CustomerPayments />} />
        <Route path="profile" element={<CustomerProfile />} />
        <Route path="devices" element={<CustomerDevices />} />
        <Route path="usage" element={<CustomerUsage />} />
        <Route path="notifications" element={<CustomerNotifications />} />
      </Route>

      <Route
        path="*"
        element={
          <Navigate
            to={isCustomer ? '/c/home' : isAdmin ? '/dashboard' : '/c/login'}
            replace
          />
        }
      />
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider>
            <AppRoutes />
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    </BrowserRouter>
  );
}
