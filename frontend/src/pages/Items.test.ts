import { describe, it, expect, beforeEach, vi } from 'vitest';
import { isCashier, getUserRole } from '../pages/Items';

describe('Items Add Product visibility based on role', () => {
  let store: Record<string, string> = {};

  beforeEach(() => {
    store = {};
    const mockLocalStorage = {
      getItem: (key: string) => store[key] || null,
      setItem: (key: string, value: string) => {
        store[key] = value.toString();
      },
      removeItem: (key: string) => {
        delete store[key];
      },
      clear: () => {
        store = {};
      },
    };
    vi.stubGlobal('localStorage', mockLocalStorage);
  });

  it('defaults to owner role when nothing stored, allowing product creation', () => {
    expect(getUserRole()).toBe('owner');
    expect(isCashier()).toBe(false);
  });

  it('recognizes cashier role to hide the Naya product button', () => {
    localStorage.setItem('sk_role', 'cashier');
    expect(getUserRole()).toBe('cashier');
    expect(isCashier()).toBe(true);
  });

  it('recognizes manager role as authorized to see Naya product button', () => {
    localStorage.setItem('sk_role', 'manager');
    expect(getUserRole()).toBe('manager');
    expect(isCashier()).toBe(false);
  });

  it('recognizes owner role as authorized to see Naya product button', () => {
    localStorage.setItem('sk_role', 'owner');
    expect(getUserRole()).toBe('owner');
    expect(isCashier()).toBe(false);
  });
});
