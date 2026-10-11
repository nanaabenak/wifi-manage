import axios from 'axios';

const envBase = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '');
const API_BASE = envBase ? `${envBase}/api/v1` : '/api/v1';

const api = axios.create({
  baseURL: API_BASE,
  headers: { 'Content-Type': 'application/json' },
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('auth_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      const path = window.location.pathname;
      const onAuthPage =
        path === '/login' ||
        path === '/c/login' ||
        path === '/c/register' ||
        path === '/c/voucher-lookup';
      localStorage.removeItem('auth_token');
      localStorage.removeItem('auth_user');
      if (!onAuthPage) {
        const customerArea = path.startsWith('/c');
        window.location.href = customerArea ? '/c/login' : '/login';
      }
    }
    return Promise.reject(error);
  }
);

export default api;
