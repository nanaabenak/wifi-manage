import { createContext, useContext, useState } from 'react';
import type { ReactNode } from 'react';
import api from '../api/client';
import type { AuthUser, LoginRequest, LoginResponse } from '../types';

interface AuthContextType {
  user: AuthUser | null;
  token: string | null;
  isAuthenticated: boolean;
  login: (data: LoginRequest) => Promise<LoginResponse>;
  logout: () => void;
  updateUser: (user: AuthUser) => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(() => {
    const stored = localStorage.getItem('auth_user');
    return stored ? JSON.parse(stored) : null;
  });
  const [token, setToken] = useState<string | null>(() =>
    localStorage.getItem('auth_token')
  );

  const isAuthenticated = !!token && !!user;

  const login = async (data: LoginRequest): Promise<LoginResponse> => {
    const res = await api.post<LoginResponse>('/auth/login', data);
    const { access_token, username, role, must_change_password } = res.data;
    localStorage.setItem('auth_token', access_token);
    const authUser: AuthUser = { username, role, must_change_password };
    localStorage.setItem('auth_user', JSON.stringify(authUser));
    setToken(access_token);
    setUser(authUser);
    return res.data;
  };

  const logout = () => {
    // Best-effort server-side revocation; local state is cleared either way.
    api.post('/auth/logout', {}).catch(() => undefined);
    localStorage.removeItem('auth_token');
    localStorage.removeItem('auth_user');
    setToken(null);
    setUser(null);
  };

  const updateUser = (u: AuthUser) => {
    localStorage.setItem('auth_user', JSON.stringify(u));
    setUser(u);
  };

  return (
    <AuthContext.Provider value={{ user, token, isAuthenticated, login, logout, updateUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
