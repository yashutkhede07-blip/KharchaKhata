import React, { useState, useEffect } from 'react';
import { Outlet, Link, useLocation, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  LayoutDashboard, ShoppingCart, Users, Package, Layers,
  BookOpen, BarChart3, Settings, WifiOff, RefreshCw,
  Sun, Moon, Globe, LogOut
} from 'lucide-react';
import { useTheme } from '../context/ThemeContext';
import { db } from '../db';
import { authApi } from '../services/auth';
import { useAppStore } from '../store/AppStoreContext';

export const Layout: React.FC = () => {
  const { t, i18n } = useTranslation();
  const location = useLocation();
  const navigate = useNavigate();
  const { setShopId } = useAppStore();
  const { theme, setTheme } = useTheme();
  const [isOnline, setIsOnline] = useState(navigator.onLine);
  const [pendingCount, setPendingCount] = useState(0);

  const isDark =
    theme === 'dark' ||
    (theme === 'system' &&
      typeof window !== 'undefined' &&
      window.matchMedia('(prefers-color-scheme: dark)').matches);

  useEffect(() => {
    const handleOnline = () => setIsOnline(true);
    const handleOffline = () => setIsOnline(false);

    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);

    const checkOutbox = async () => {
      try {
        const count = await db.outbox.count();
        setPendingCount(count);
      } catch (e) {
        // DB not ready or Dexie error
      }
    };
    checkOutbox();
    const interval = setInterval(checkOutbox, 3000);

    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
      clearInterval(interval);
    };
  }, []);

  const toggleLanguage = () => {
    const next = i18n.language === 'en' ? 'hi' : 'en';
    i18n.changeLanguage(next);
    localStorage.setItem('sk_lang', next);
  };

  const toggleTheme = () => {
    setTheme(isDark ? 'light' : 'dark');
  };

  const handleLogout = async () => {
    await authApi.logout(setShopId);
    navigate('/login');
  };

  const navItems = [
    { path: '/', label: t('dashboard'), icon: LayoutDashboard },
    { path: '/pos', label: t('pos'), icon: ShoppingCart, badge: 'F2' },
    { path: '/customers', label: t('customers'), icon: Users },
    { path: '/items', label: t('items'), icon: Package },
    { path: '/stock', label: t('stock'), icon: Layers },
    { path: '/cashbook', label: t('cashbook'), icon: BookOpen },
    { path: '/reports', label: t('reports'), icon: BarChart3 },
    { path: '/settings', label: t('settings'), icon: Settings },
  ];

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col pb-14 md:pb-0 md:pl-56">
      {/* Top Header - Dense Shop Topbar */}
      <header className="h-12 border-b border-border bg-surface px-3 sm:px-4 flex items-center justify-between sticky top-0 z-30">
        <div className="flex items-center space-x-2">
          <Link to="/" className="flex items-center space-x-2">
            <img
              src={isDark ? '/logo-dark.svg' : '/logo.svg'}
              alt="Kharcha Khata"
              className="h-6 w-6 rounded-[5px]"
            />
            <span className="font-bold text-sm tracking-tight text-foreground">
              Kharcha Khata
            </span>
          </Link>
        </div>

        {/* Header Right Actions */}
        <div className="flex items-center space-x-2">
          {/* Quick Lang Switch */}
          <button
            onClick={toggleLanguage}
            className="flex items-center space-x-1 px-2 py-1 rounded-[4px] border border-border bg-surface hover:bg-surfaceHover text-xs font-medium text-foreground transition-colors cursor-pointer"
            title="Switch Language / भाषा बदलें"
          >
            <Globe className="w-3.5 h-3.5 text-muted" />
            <span>{i18n.language === 'en' ? 'हिन्दी' : 'EN'}</span>
          </button>

          {/* Theme Quick Toggle */}
          <button
            onClick={toggleTheme}
            className="p-1.5 rounded-[4px] border border-border bg-surface hover:bg-surfaceHover text-muted hover:text-foreground transition-colors cursor-pointer"
            title="Toggle Light/Dark Theme"
          >
            {isDark ? <Sun className="w-3.5 h-3.5 text-amber-400" /> : <Moon className="w-3.5 h-3.5 text-slate-700" />}
          </button>

          {/* Sync Status Indicator */}
          <div className="flex items-center space-x-1.5 text-xs font-medium px-2 py-1 rounded-[4px] border border-border bg-background">
            {!isOnline ? (
              <>
                <WifiOff className="w-3 h-3 text-amber-500" />
                <span className="text-amber-600 dark:text-amber-400">{t('offline')}</span>
              </>
            ) : pendingCount > 0 ? (
              <>
                <RefreshCw className="w-3 h-3 text-blue-500 animate-spin" />
                <span className="text-blue-600 dark:text-blue-400">{t('pendingSync', { count: pendingCount })}</span>
              </>
            ) : (
              <>
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500"></span>
                <span className="text-emerald-700 dark:text-emerald-400">{t('synced')}</span>
              </>
            )}
          </div>

          {/* Logout Button */}
          <button
            onClick={handleLogout}
            className="flex items-center space-x-1 px-2 py-1 rounded-[4px] border border-border bg-surface hover:bg-surfaceHover text-xs font-medium text-foreground transition-colors cursor-pointer"
            title="Log out"
            aria-label="Log out"
          >
            <LogOut className="w-3.5 h-3.5 text-muted" />
            <span className="hidden sm:inline">Log out</span>
          </button>
        </div>
      </header>

      {/* Desktop Sidebar - Dense Shop Tool Navigation */}
      <aside className="hidden md:flex flex-col w-56 border-r border-border bg-surface fixed top-0 bottom-0 left-0 pt-12 z-20">
        <div className="p-2 border-b border-border">
          <Link
            to="/pos"
            className="w-full h-9 bg-primary text-primaryForeground font-semibold text-xs rounded-[6px] flex items-center justify-center space-x-2 transition-opacity hover:opacity-90 cursor-pointer"
          >
            <ShoppingCart className="w-3.5 h-3.5" />
            <span>{t('newBill')}</span>
          </Link>
        </div>

        <nav className="flex-1 p-2 space-y-0.5 overflow-y-auto">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = location.pathname === item.path;
            return (
              <Link
                key={item.path}
                to={item.path}
                className={`flex items-center justify-between px-2.5 py-1.5 rounded-[4px] text-xs font-medium transition-colors ${
                  active
                    ? 'bg-foreground text-background font-semibold'
                    : 'text-muted hover:bg-surfaceHover hover:text-foreground'
                }`}
              >
                <div className="flex items-center space-x-2.5">
                  <Icon className="w-3.5 h-3.5" />
                  <span>{item.label}</span>
                </div>
                {item.badge && (
                  <span className={`text-[10px] px-1 py-0.2 rounded font-mono ${active ? 'bg-background/20 text-background' : 'border border-border text-muted'}`}>
                    {item.badge}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>

        {/* Sidebar Footer */}
        <div className="p-2.5 border-t border-border text-[11px] text-muted flex items-center justify-between">
          <span>Khata Safe</span>
          <span className="font-mono text-emerald-600 dark:text-emerald-400">v1.2</span>
        </div>
      </aside>

      {/* Main Content Viewport */}
      <main className="flex-1 p-3 sm:p-4 max-w-7xl w-full mx-auto">
        <Outlet />
      </main>

      {/* Mobile Bottom Navigation Bar - Dense, 48px height, 1px border */}
      <nav className="md:hidden fixed bottom-0 left-0 right-0 h-12 bg-surface border-t border-border flex items-center justify-around px-1 z-30">
        {navItems.slice(0, 5).map((item) => {
          const Icon = item.icon;
          const active = location.pathname === item.path;
          return (
            <Link
              key={item.path}
              to={item.path}
              className={`flex flex-col items-center justify-center flex-1 py-1 rounded-[4px] transition-colors ${
                active ? 'text-foreground font-bold' : 'text-muted'
              }`}
            >
              <Icon className="w-4 h-4" />
              <span className="text-[10px] tracking-tight mt-0.5">{item.label}</span>
            </Link>
          );
        })}
      </nav>
    </div>
  );
};
