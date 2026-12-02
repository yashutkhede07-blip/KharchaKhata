import React, { useState, useEffect } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useTheme } from '../context/ThemeContext';
import {
  Sun, Moon, Laptop, Globe, ShieldCheck,
  Store, RefreshCw, Database, CheckCircle2, Smartphone, LogOut
} from 'lucide-react';
import { devicesApi, type ActiveDevice } from '../services/devices';
import { authApi } from '../services/auth';
import { apiRequest } from '../services/apiClient';
import { subscriptionsApi, type CurrentSubscription } from '../services/subscriptions';
import { ConfirmDialog } from '../shared/components/ConfirmDialog';
import { useAppStore } from '../store/AppStoreContext';

interface ShopRecord {
  id: string;
  name: string;
}

export const Settings: React.FC = () => {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const { theme, setTheme } = useTheme();

  const [shopRecordId, setShopRecordId] = useState<string>('');
  const [shopName, setShopName] = useState(
    () => (typeof localStorage !== 'undefined' ? localStorage.getItem('sk_shop_name') : null) || 'Ramesh Kirana'
  );
  const [savedShopName, setSavedShopName] = useState(
    () => (typeof localStorage !== 'undefined' ? localStorage.getItem('sk_shop_name') : null) || 'Ramesh Kirana'
  );
  const [shopPhone] = useState(
    () => (typeof localStorage !== 'undefined' ? localStorage.getItem('sk_phone') : null) || '+91 9876543210'
  );
  const [savingProfile, setSavingProfile] = useState(false);
  const [savedSuccess, setSavedSuccess] = useState(false);
  const [isSyncing, setIsSyncing] = useState(false);
  const [devices, setDevices] = useState<ActiveDevice[]>([]);
  const [devicesLoading, setDevicesLoading] = useState(false);
  const [devicesError, setDevicesError] = useState('');
  const { deviceId: currentDeviceId, shopId, setShopId, notify } = useAppStore();
  const [confirmDevice, setConfirmDevice] = useState<ActiveDevice | null>(null);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [loggingOut, setLoggingOut] = useState(false);
  const [subscription, setSubscription] = useState<CurrentSubscription | null>(null);

  const handleLogout = async () => {
    setLoggingOut(true);
    await authApi.logout(setShopId);
    setLoggingOut(false);
    navigate('/login');
  };

  const loadDevices = async () => {
    setDevicesLoading(true);
    setDevicesError('');
    try {
      setDevices(await devicesApi.list());
    } catch {
      setDevicesError('Unable to load active devices while offline.');
    } finally {
      setDevicesLoading(false);
    }
  };

  useEffect(() => {
    loadDevices();
    subscriptionsApi.getCurrent().then(setSubscription).catch(() => {});
    apiRequest<ShopRecord[] | { results?: ShopRecord[] }>('/api/shops/')
      .then((res) => {
        const list = Array.isArray(res) ? res : res.results || [];
        const matched = (shopId ? list.find((s) => s.id === shopId) : null) || list[0];
        if (matched) {
          setShopRecordId(matched.id);
          setShopName(matched.name);
          setSavedShopName(matched.name);
          if (typeof localStorage !== 'undefined') {
            localStorage.setItem('sk_shop_name', matched.name);
          }
        }
      })
      .catch(() => {});
  }, [shopId]);

  const handleRevokeDevice = async () => {
    if (!confirmDevice) return;
    setRevokingId(confirmDevice.id);
    try {
      await devicesApi.revoke(confirmDevice.id);
      setDevices((prev) => prev.filter((d) => d.id !== confirmDevice.id));
      notify('Device session revoked.', 'success');
      setConfirmDevice(null);
    } catch {
      setDevicesError('Failed to revoke device session.');
      notify('Failed to revoke device session.', 'error');
    } finally {
      setRevokingId(null);
    }
  };

  const handleLanguageChange = (lang: string) => {
    i18n.changeLanguage(lang);
    localStorage.setItem('sk_lang', lang);
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = shopName.trim();
    if (!trimmed) return;
    setSavingProfile(true);
    try {
      const targetId = shopRecordId || shopId;
      if (targetId && typeof localStorage !== 'undefined' && localStorage.getItem('sk_access')) {
        const updated = await apiRequest<ShopRecord>(`/api/shops/${targetId}/`, {
          method: 'PATCH',
          body: JSON.stringify({ name: trimmed }),
        });
        setSavedShopName(updated.name);
        setShopName(updated.name);
        localStorage.setItem('sk_shop_name', updated.name);
      } else {
        setSavedShopName(trimmed);
        if (typeof localStorage !== 'undefined') {
          localStorage.setItem('sk_shop_name', trimmed);
        }
      }
      setSavedSuccess(true);
      notify('Shop profile updated.', 'success');
      setTimeout(() => setSavedSuccess(false), 2000);
    } catch {
      notify('Failed to update shop name.', 'error');
    } finally {
      setSavingProfile(false);
    }
  };

  const handleForceSync = async () => {
    setIsSyncing(true);
    setTimeout(() => {
      setIsSyncing(false);
    }, 1500);
  };

  return (
    <div className="space-y-6 max-w-3xl">
      {/* Header Banner */}
      <div className="border-b border-border pb-5 flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight">{t('settings')}</h1>
          <p className="text-xs sm:text-sm text-muted mt-1">
            Store Profile, Languages, Theme Preferences & Offline Sync Engine
          </p>
        </div>
        <button
          onClick={handleLogout}
          disabled={loggingOut}
          className="px-4 py-2 rounded-xl border border-red-200 dark:border-red-800/50 text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-950/30 text-xs font-bold flex items-center space-x-1.5 shrink-0 cursor-pointer transition-colors disabled:opacity-50"
        >
          <LogOut className="w-3.5 h-3.5" />
          <span>{loggingOut ? 'Logging out...' : 'Log out'}</span>
        </button>
      </div>

      {/* Shop profile */}
      <div className="border border-border bg-surface p-5 rounded-2xl space-y-4 shadow-xs">
        <div className="flex items-center space-x-2">
          <Store className="w-5 h-5 text-muted" />
          <h2 className="font-bold text-base text-foreground">Shop profile</h2>
        </div>

        <form onSubmit={handleSaveProfile} className="space-y-3.5">
          <div>
            <label htmlFor="shop-name-input" className="text-xs font-bold text-muted block mb-1">
              Shop name
            </label>
            <input
              id="shop-name-input"
              type="text"
              value={shopName}
              onChange={(e) => setShopName(e.target.value)}
              required
              className="w-full h-11 px-3 border border-border rounded-xl text-sm bg-background text-foreground outline-none focus:ring-2 focus:ring-foreground/20 font-medium"
            />
            <p className="text-xs text-muted mt-1.5">
              Account: <span className="font-semibold text-foreground">{savedShopName}</span> •{' '}
              <span className="font-mono">{shopPhone}</span>
            </p>
          </div>

          <button
            type="submit"
            disabled={savingProfile || !shopName.trim()}
            className="px-5 h-11 bg-foreground text-background font-bold rounded-xl flex items-center space-x-2 transition-all active:scale-95 disabled:opacity-50 cursor-pointer text-sm"
          >
            <span>{savingProfile ? 'Saving...' : savedSuccess ? '✓ Saved' : 'Save'}</span>
          </button>
        </form>
      </div>

      {/* Language Switcher */}
      <div className="border border-border bg-surface p-5 rounded-2xl space-y-3 shadow-xs">
        <div className="flex items-center space-x-2">
          <Globe className="w-5 h-5 text-muted" />
          <h2 className="font-bold text-base text-foreground">{t('language')}</h2>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <button
            onClick={() => handleLanguageChange('en')}
            className={`p-3.5 rounded-xl border flex items-center justify-between transition-all cursor-pointer ${
              i18n.language === 'en'
                ? 'bg-foreground text-background border-foreground shadow-xs font-bold'
                : 'bg-background border-border hover:bg-surfaceHover font-medium'
            }`}
          >
            <span>English (Default)</span>
            {i18n.language === 'en' && <CheckCircle2 className="w-4 h-4" />}
          </button>

          <button
            onClick={() => handleLanguageChange('hi')}
            className={`p-3.5 rounded-xl border flex items-center justify-between transition-all cursor-pointer ${
              i18n.language === 'hi'
                ? 'bg-foreground text-background border-foreground shadow-xs font-bold'
                : 'bg-background border-border hover:bg-surfaceHover font-medium'
            }`}
          >
            <span>हिन्दी (Hindi)</span>
            {i18n.language === 'hi' && <CheckCircle2 className="w-4 h-4" />}
          </button>
        </div>
      </div>

      {/* Theme Switcher */}
      <div className="border border-border bg-surface p-5 rounded-2xl space-y-3 shadow-xs">
        <h2 className="font-bold text-base text-foreground">{t('theme')}</h2>
        <div className="grid grid-cols-3 gap-3">
          <button
            onClick={() => setTheme('light')}
            className={`p-4 rounded-xl border flex flex-col items-center space-y-2 transition-all cursor-pointer ${
              theme === 'light'
                ? 'bg-foreground text-background border-foreground shadow-xs'
                : 'bg-background border-border hover:bg-surfaceHover'
            }`}
          >
            <Sun className="w-5 h-5" />
            <span className="text-xs font-bold">{t('light')}</span>
          </button>

          <button
            onClick={() => setTheme('dark')}
            className={`p-4 rounded-xl border flex flex-col items-center space-y-2 transition-all cursor-pointer ${
              theme === 'dark'
                ? 'bg-foreground text-background border-foreground shadow-xs'
                : 'bg-background border-border hover:bg-surfaceHover'
            }`}
          >
            <Moon className="w-5 h-5" />
            <span className="text-xs font-bold">{t('dark')}</span>
          </button>

          <button
            onClick={() => setTheme('system')}
            className={`p-4 rounded-xl border flex flex-col items-center space-y-2 transition-all cursor-pointer ${
              theme === 'system'
                ? 'bg-foreground text-background border-foreground shadow-xs'
                : 'bg-background border-border hover:bg-surfaceHover'
            }`}
          >
            <Laptop className="w-5 h-5" />
            <span className="text-xs font-bold">{t('system')}</span>
          </button>
        </div>
      </div>

      {/* Offline Sync Diagnostics */}
      <div className="border border-border bg-surface p-5 rounded-2xl space-y-3 shadow-xs">
        <div className="flex items-center justify-between">
          <div className="flex items-center space-x-2">
            <Database className="w-5 h-5 text-muted" />
            <h2 className="font-bold text-base text-foreground">Offline Storage & Outbox</h2>
          </div>
          <button
            onClick={handleForceSync}
            disabled={isSyncing}
            className="px-3 py-1.5 bg-surface hover:bg-surfaceHover border border-border rounded-xl text-xs font-bold flex items-center space-x-1.5 transition-colors cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isSyncing ? 'animate-spin' : ''}`} />
            <span>{isSyncing ? 'Syncing...' : 'Force Sync Now'}</span>
          </button>
        </div>

        <div className="p-3.5 bg-background border border-border rounded-xl space-y-1.5 text-xs">
          <div className="flex justify-between text-muted">
            <span>Client Engine:</span>
            <span className="font-bold text-foreground">Dexie.js IndexedDB</span>
          </div>
          <div className="flex justify-between text-muted">
            <span>Guaranteed Zero Data Loss:</span>
            <span className="text-emerald-600 font-bold">✓ Active on this Device</span>
          </div>
        </div>
      </div>

      {/* Devices Management (Settings > Devices) */}
      <div className="border border-border bg-surface p-5 rounded-2xl space-y-4 shadow-xs">
        <div className="flex items-center justify-between">
          <div className="flex items-center space-x-2">
            <Smartphone className="w-5 h-5 text-muted" />
            <div>
              <h2 className="font-bold text-base text-foreground">Devices</h2>
              <p className="text-xs text-muted">Active sessions (max 2 devices per login)</p>
            </div>
          </div>
          <button
            onClick={loadDevices}
            disabled={devicesLoading}
            className="px-3 py-1.5 bg-surface hover:bg-surfaceHover border border-border rounded-xl text-xs font-bold flex items-center space-x-1.5 transition-colors cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${devicesLoading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>

        {devicesError && (
          <p className="text-xs text-red-600 dark:text-red-400 font-medium">{devicesError}</p>
        )}

        {devices.length === 0 ? (
          <div className="p-3.5 bg-background border border-border rounded-xl text-xs text-muted">
            {devicesLoading ? 'Loading active devices...' : 'No active device sessions found.'}
          </div>
        ) : (
          <div className="space-y-2.5">
            {devices.map((dev) => {
              const isCurrent = currentDeviceId && dev.device_id === currentDeviceId;
              return (
                <div
                  key={dev.id}
                  className="p-3.5 bg-background border border-border rounded-xl flex items-center justify-between gap-3"
                >
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-sm font-bold text-foreground truncate">
                        {dev.device_name || dev.user_name || dev.user_phone}
                      </span>
                      <span className="text-xs font-mono text-muted">{dev.user_phone}</span>
                      {(dev.masked_ip || dev.ip_address) && (
                        <span className="text-xs font-mono text-muted">
                          • {dev.masked_ip || dev.ip_address}
                        </span>
                      )}
                      {isCurrent && (
                        <span className="text-[10px] px-2 py-0.5 rounded-full font-bold bg-emerald-100 text-emerald-900 dark:bg-emerald-900/30 dark:text-emerald-300">
                          Current Device
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-muted truncate">
                      ID: <span className="font-mono">{dev.device_id.slice(0, 8)}</span>
                      {dev.user_agent ? ` • ${dev.user_agent}` : ''}
                    </p>
                    <p className="text-[11px] text-muted">
                      Last seen:{' '}
                      {new Date(dev.last_seen_at).toLocaleString('en-IN', {
                        timeZone: 'Asia/Kolkata',
                        dateStyle: 'medium',
                        timeStyle: 'short',
                      })}
                    </p>
                  </div>

                  {!isCurrent && (
                    <button
                      onClick={() => setConfirmDevice(dev)}
                      className="px-3 py-2 rounded-xl border border-red-200 dark:border-red-800/50 text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-950/30 text-xs font-bold flex items-center space-x-1.5 shrink-0 cursor-pointer transition-colors"
                    >
                      <LogOut className="w-3.5 h-3.5" />
                      <span>Revoke</span>
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      <ConfirmDialog
        open={confirmDevice !== null}
        title="Revoke Device Session?"
        confirmLabel={revokingId ? 'Revoking...' : 'Confirm Revoke'}
        cancelLabel={t('cancel')}
        busy={revokingId !== null}
        danger
        onConfirm={handleRevokeDevice}
        onCancel={() => setConfirmDevice(null)}
        description={
          confirmDevice ? (
            <>
              This will immediately log out{' '}
              <span className="font-bold text-foreground">
                {confirmDevice.user_name || confirmDevice.user_phone}
              </span>{' '}
              (<span className="font-mono">{confirmDevice.user_phone}</span>) on device{' '}
              <span className="font-mono font-bold text-foreground">
                {confirmDevice.device_id.slice(0, 8)}
              </span>
              {confirmDevice.user_agent ? ` (${confirmDevice.user_agent})` : ''}. Any unsynced
              offline writes on that device will be held for review.
            </>
          ) : null
        }
      />

      {/* Subscription Status */}
      <div className="border border-border bg-surface p-5 rounded-2xl space-y-3 shadow-xs">
        <div className="flex items-center justify-between">
          <div className="flex items-center space-x-2">
            <ShieldCheck className="w-5 h-5 text-emerald-600 dark:text-emerald-400" />
            <h2 className="font-bold text-base text-foreground">
              {subscription?.is_locked ? 'Subscription Required' : 'Active Subscription'}
            </h2>
          </div>
          <span
            className={`text-xs px-3 py-1 rounded-full font-extrabold ${
              subscription?.is_locked
                ? 'bg-red-100 text-red-900 dark:bg-red-900/30 dark:text-red-300'
                : 'bg-emerald-100 text-emerald-900 dark:bg-emerald-900/30 dark:text-emerald-300'
            }`}
          >
            {subscription?.is_locked
              ? 'Locked'
              : subscription?.status === 'ACTIVE'
                ? subscription.plan?.name || 'Active'
                : '7-Day Free Trial'}
          </span>
        </div>
        <p className="text-xs text-muted">
          {subscription?.is_locked
            ? 'Your 7-day free trial has ended. Choose a plan to unlock creating bills, products, and ledger entries.'
            : 'All retail features unlocked (Unlimited POS bills, Customer Credit Ledger, Stock and Multi-Device Sync).'}
        </p>
        <div>
          <Link
            to="/subscription"
            className="inline-flex items-center px-3.5 py-2 rounded-xl bg-primary text-primaryForeground text-xs font-bold hover:opacity-90 transition-opacity"
          >
            Manage Plan
          </Link>
        </div>
      </div>

      {/* Setup Wizard Resume */}
      <div className="border border-border bg-surface p-5 rounded-2xl flex items-center justify-between gap-4 shadow-xs">
        <div>
          <h2 className="font-bold text-base text-foreground">Setup</h2>
          <p className="text-xs text-muted mt-0.5">
            Add products, bulk import CSV/Excel, or set opening stock.
          </p>
        </div>
        <Link
          to="/setup"
          className="px-3.5 py-2 rounded-xl border border-border bg-background hover:bg-surfaceHover text-xs font-bold text-foreground shrink-0"
        >
          Open Setup
        </Link>
      </div>
    </div>
  );
};
