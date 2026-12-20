import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  ApiError,
  getMe,
  login as loginRequest,
  logout as logoutRequest,
  register as registerRequest,
  switchTenant as switchTenantRequest,
} from '../api/client';
import type { AuthPayload } from '../types';
import { AuthContext } from './AuthContext';
import type { AuthContextValue, AuthStatus } from './types';

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<AuthStatus>('loading');
  const [auth, setAuth] = useState<AuthPayload | null>(null);

  const refresh = useCallback(async () => {
    try {
      const payload = await getMe();
      setAuth(payload);
      setStatus('authenticated');
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        setAuth(null);
        setStatus('anonymous');
        return;
      }
      setStatus('error');
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void refresh();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [refresh]);

  const login = useCallback(async (email: string, password: string) => {
    const payload = await loginRequest(email, password);
    queryClient.clear();
    setAuth(payload);
    setStatus('authenticated');
  }, [queryClient]);

  const register = useCallback(
    async (
      email: string,
      password: string,
      displayName: string,
      tenantName?: string,
    ) => {
      // Registration returns a generic accepted response and does not create a
      // session, so account existence is not revealed by the sign-up call.
      await registerRequest(email, password, displayName, tenantName);
    },
    [],
  );

  const switchTenant = useCallback(
    async (tenantId: string) => {
      const payload = await switchTenantRequest(tenantId);
      queryClient.clear();
      setAuth(payload);
      setStatus('authenticated');
    },
    [queryClient],
  );

  const logout = useCallback(async () => {
    await logoutRequest();
    queryClient.clear();
    setAuth(null);
    setStatus('anonymous');
  }, [queryClient]);

  const value = useMemo<AuthContextValue>(
    () => ({ status, auth, refresh, login, register, switchTenant, logout }),
    [status, auth, refresh, login, register, switchTenant, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
