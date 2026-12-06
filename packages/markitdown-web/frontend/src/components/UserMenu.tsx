import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Building2, ChevronDown, LogOut } from 'lucide-react';
import toast from 'react-hot-toast';
import { useAuth } from '../auth/useAuth';

export function UserMenu() {
  const { t } = useTranslation();
  const { auth, switchTenant, logout } = useAuth();
  const [busy, setBusy] = useState(false);

  if (!auth) return null;

  const changeTenant = async (tenantId: string) => {
    setBusy(true);
    try {
      await switchTenant(tenantId);
      toast.success(t('auth.workspaceSwitched'));
    } catch {
      toast.error(t('common.error'));
    } finally {
      setBusy(false);
    }
  };

  const signOut = async () => {
    setBusy(true);
    try {
      await logout();
    } catch {
      toast.error(t('common.error'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <details className="group relative">
      <summary className="flex max-w-[180px] cursor-pointer list-none items-center gap-2 rounded-xl border border-gray-200/70 bg-white/70 px-2.5 py-1.5 text-xs font-medium text-gray-600 transition hover:bg-white dark:border-gray-700/70 dark:bg-gray-900/60 dark:text-gray-300 dark:hover:bg-gray-900">
        <Building2 size={14} className="shrink-0 text-primary" />
        <span className="truncate">{auth.active_tenant.name}</span>
        <ChevronDown size={13} className="shrink-0 transition group-open:rotate-180" />
      </summary>
      <div className="absolute right-0 z-50 mt-2 w-64 overflow-hidden rounded-2xl border border-gray-100 bg-white p-2 shadow-xl shadow-slate-900/10 dark:border-gray-700 dark:bg-gray-900">
        <div className="border-b border-gray-100 px-3 py-2 dark:border-gray-800">
          <p className="truncate text-sm font-semibold text-gray-900 dark:text-gray-100">
            {auth.user.display_name}
          </p>
          <p className="truncate text-xs text-gray-400">{auth.user.email}</p>
        </div>
        {auth.memberships.length > 1 && (
          <label className="block px-2 pt-3">
            <span className="mb-1 block text-[11px] font-medium uppercase tracking-wide text-gray-400">
              {t('auth.selectWorkspace')}
            </span>
            <select
              value={auth.active_tenant.id}
              disabled={busy}
              onChange={(event) => void changeTenant(event.target.value)}
              className="w-full rounded-lg border border-gray-200 bg-white px-2 py-1.5 text-xs text-gray-700 outline-none focus:border-primary dark:border-gray-700 dark:bg-gray-800 dark:text-gray-200"
            >
              {auth.memberships.map((membership) => (
                <option key={membership.tenant_id} value={membership.tenant_id}>
                  {membership.tenant_name} · {membership.role}
                </option>
              ))}
            </select>
          </label>
        )}
        <button
          type="button"
          disabled={busy}
          onClick={() => void signOut()}
          className="mt-2 flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-sm font-medium text-danger transition hover:bg-danger/10 disabled:opacity-50"
        >
          <LogOut size={15} />
          {t('auth.logout')}
        </button>
      </div>
    </details>
  );
}
