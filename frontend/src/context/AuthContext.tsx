import { createContext, useContext, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import api from '../api/client';
import type {
  AuthUser,
  CustomerLoginRequest,
  CustomerRegisterRequest,
  CustomerTokenResponse,
  LoginRequest,
  LoginResponse,
} from '../types';

const TOKEN_KEY = 'auth_token';
const USER_KEY = 'auth_user';

interface AuthContextType {
  user: AuthUser | null;
  token: string | null;
  isAuthenticated: boolean;
  isAdmin: boolean;
  isCustomer: boolean;
  /** Admin login → POST /auth/login */
  login: (data: LoginRequest) => Promise<LoginResponse>;
  /** Customer login → POST /customers/login */
  loginCustomer: (data: CustomerLoginRequest) => Promise<CustomerTokenResponse>;
  /** Customer register → POST /customers/register */
  registerCustomer: (data: CustomerRegisterRequest) => Promise<CustomerTokenResponse>;
  logout: () => void;
  updateUser: (user: AuthUser) => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

function persistSession(token: string, user: AuthUser) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

function readStoredUser(): AuthUser | null {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as AuthUser;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(() => readStoredUser());
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(TOKEN_KEY));

  const isAuthenticated = !!token && !!user;
  const isAdmin = isAuthenticated && user?.role === 'admin';
  const isCustomer = isAuthenticated && user?.role === 'customer';

  const login = async (data: LoginRequest): Promise<LoginResponse> => {
    const res = await api.post<LoginResponse>('/auth/login', data);
    const { access_token, username, role, must_change_password } = res.data;
    const authUser: AuthUser = {
      username,
      role,
      must_change_password,
    };
    persistSession(access_token, authUser);
    setToken(access_token);
    setUser(authUser);
    return res.data;
  };

  const applyCustomerSession = (data: CustomerTokenResponse) => {
    const authUser: AuthUser = {
      role: data.role || 'customer',
      username: data.email,
      email: data.email,
      full_name: data.full_name,
      customer_id: data.customer_id,
    };
    persistSession(data.access_token, authUser);
    setToken(data.access_token);
    setUser(authUser);
  };

  const loginCustomer = async (
    data: CustomerLoginRequest
  ): Promise<CustomerTokenResponse> => {
    const res = await api.post<CustomerTokenResponse>('/customers/login', data);
    applyCustomerSession(res.data);
    return res.data;
  };

  const registerCustomer = async (
    data: CustomerRegisterRequest
  ): Promise<CustomerTokenResponse> => {
    const res = await api.post<CustomerTokenResponse>('/customers/register', data);
    applyCustomerSession(res.data);
    return res.data;
  };

  const logout = () => {
    const role = user?.role;
    const path = role === 'customer' ? '/customers/logout' : '/auth/logout';
    api.post(path, {}).catch(() => undefined);
    clearSession();
    setToken(null);
    setUser(null);
  };

  const updateUser = (u: AuthUser) => {
    localStorage.setItem(USER_KEY, JSON.stringify(u));
    setUser(u);
  };

  const value = useMemo(
    () => ({
      user,
      token,
      isAuthenticated,
      isAdmin,
      isCustomer,
      login,
      loginCustomer,
      registerCustomer,
      logout,
      updateUser,
    }),
    [user, token, isAuthenticated, isAdmin, isCustomer]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
