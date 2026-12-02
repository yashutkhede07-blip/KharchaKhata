import { describe, it, expect, beforeEach, vi } from 'vitest';
import { authApi, saveAuthSession, clearAuthSession } from './auth';

describe('auth session and logout helpers', () => {
  let store: Record<string, string> = {};

  beforeEach(() => {
    store = {};
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => store[key] ?? null,
      setItem: (key: string, val: string) => {
        store[key] = String(val);
      },
      removeItem: (key: string) => {
        delete store[key];
      },
      clear: () => {
        store = {};
      },
    });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ message: 'ok' }), { status: 200 })));
  });

  it('saveAuthSession and clearAuthSession manage auth keys', () => {
    const setShopId = vi.fn();
    saveAuthSession(
      {
        tokens: { access: 'acc-1', refresh: 'ref-1' },
        shop_id: 'shop-123',
        role: 'owner',
      },
      setShopId
    );
    expect(store.sk_access).toBe('acc-1');
    expect(store.sk_refresh).toBe('ref-1');
    expect(store.sk_role).toBe('owner');
    expect(setShopId).toHaveBeenCalledWith('shop-123');

    clearAuthSession(setShopId);
    expect(store.sk_access).toBeUndefined();
    expect(store.sk_refresh).toBeUndefined();
    expect(store.sk_shop_id).toBeUndefined();
    expect(store.sk_role).toBeUndefined();
    expect(setShopId).toHaveBeenLastCalledWith('');
  });

  it('logout clears client tokens even if server call fails', async () => {
    store.sk_access = 'acc-1';
    store.sk_refresh = 'ref-1';
    store.sk_shop_id = 'shop-123';
    store.sk_role = 'owner';
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')));

    const setShopId = vi.fn();
    await authApi.logout(setShopId);

    expect(store.sk_access).toBeUndefined();
    expect(store.sk_refresh).toBeUndefined();
    expect(store.sk_shop_id).toBeUndefined();
    expect(store.sk_role).toBeUndefined();
    expect(setShopId).toHaveBeenCalledWith('');
  });
});
