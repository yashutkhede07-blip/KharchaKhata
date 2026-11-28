import React, { createContext, useContext, useEffect, useReducer, useCallback } from 'react';
import { getOrCreateDeviceId } from '../db';

export interface ToastMessage {
  id: string;
  type: 'success' | 'error' | 'info';
  text: string;
}

interface AppState {
  deviceId: string;
  shopId: string;
  isOnline: boolean;
  toasts: ToastMessage[];
}

type AppAction =
  | { type: 'SET_DEVICE_ID'; payload: string }
  | { type: 'SET_SHOP_ID'; payload: string }
  | { type: 'SET_ONLINE'; payload: boolean }
  | { type: 'ADD_TOAST'; payload: ToastMessage }
  | { type: 'REMOVE_TOAST'; payload: string };

function appReducer(state: AppState, action: AppAction): AppState {
  switch (action.type) {
    case 'SET_DEVICE_ID':
      return { ...state, deviceId: action.payload };
    case 'SET_SHOP_ID':
      return { ...state, shopId: action.payload };
    case 'SET_ONLINE':
      return { ...state, isOnline: action.payload };
    case 'ADD_TOAST':
      return { ...state, toasts: [...state.toasts.slice(-3), action.payload] };
    case 'REMOVE_TOAST':
      return { ...state, toasts: state.toasts.filter((t) => t.id !== action.payload) };
    default:
      return state;
  }
}

interface AppStoreContextValue extends AppState {
  setShopId: (shopId: string) => void;
  notify: (text: string, type?: ToastMessage['type']) => void;
  dismissToast: (id: string) => void;
}

const AppStoreContext = createContext<AppStoreContextValue | undefined>(undefined);

/** Global application state store (device identity, shop session, connectivity, and toast notifications). */
export const AppStoreProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [state, dispatch] = useReducer(appReducer, {
    deviceId: '',
    shopId: typeof localStorage !== 'undefined' ? localStorage.getItem('sk_shop_id') || '' : '',
    isOnline: typeof navigator !== 'undefined' ? navigator.onLine : true,
    toasts: [],
  });

  useEffect(() => {
    getOrCreateDeviceId()
      .then((id) => dispatch({ type: 'SET_DEVICE_ID', payload: id }))
      .catch(() => {});

    const onOnline = () => dispatch({ type: 'SET_ONLINE', payload: true });
    const onOffline = () => dispatch({ type: 'SET_ONLINE', payload: false });
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, []);

  const setShopId = useCallback((shopId: string) => {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem('sk_shop_id', shopId);
    }
    dispatch({ type: 'SET_SHOP_ID', payload: shopId });
  }, []);

  const dismissToast = useCallback((id: string) => {
    dispatch({ type: 'REMOVE_TOAST', payload: id });
  }, []);

  const notify = useCallback((text: string, type: ToastMessage['type'] = 'info') => {
    const id = `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    dispatch({ type: 'ADD_TOAST', payload: { id, type, text } });
    setTimeout(() => dispatch({ type: 'REMOVE_TOAST', payload: id }), 4000);
  }, []);

  return (
    <AppStoreContext.Provider value={{ ...state, setShopId, notify, dismissToast }}>
      {children}
      {state.toasts.length > 0 && (
        <div className="fixed bottom-4 right-4 z-50 space-y-2 max-w-xs">
          {state.toasts.map((toast) => (
            <div
              key={toast.id}
              onClick={() => dismissToast(toast.id)}
              className={`px-4 py-2.5 rounded-xl border text-xs font-bold shadow-lg cursor-pointer ${
                toast.type === 'error'
                  ? 'bg-red-600 text-white border-red-700'
                  : toast.type === 'success'
                    ? 'bg-emerald-600 text-white border-emerald-700'
                    : 'bg-surface text-foreground border-border'
              }`}
            >
              {toast.text}
            </div>
          ))}
        </div>
      )}
    </AppStoreContext.Provider>
  );
};

export function useAppStore(): AppStoreContextValue {
  const ctx = useContext(AppStoreContext);
  if (!ctx) throw new Error('useAppStore must be used inside AppStoreProvider');
  return ctx;
}
