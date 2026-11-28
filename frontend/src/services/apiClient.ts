import { env } from '../config/env';
import { getOrCreateDeviceId } from '../db';

/** Normalized API error thrown by `apiRequest` on non-2xx responses. */
export class ApiError extends Error {
  readonly status: number;
  readonly code?: string;
  readonly data?: unknown;

  constructor(message: string, status: number, code?: string, data?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.data = data;
  }
}

function resolveUrl(input: RequestInfo | URL): RequestInfo | URL {
  if (typeof input === 'string' && input.startsWith('/') && env.apiBaseUrl) {
    return `${env.apiBaseUrl}${input}`;
  }
  return input;
}

/**
 * Low-level fetch wrapper that injects `X-Device-ID` (from IndexedDB `meta`)
 * and `Authorization` bearer token (from `localStorage`) on every request.
 */
export async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const deviceId = await getOrCreateDeviceId();
  const headers = new Headers(init.headers);
  headers.set('X-Device-ID', deviceId);

  const token = typeof localStorage !== 'undefined' ? localStorage.getItem('sk_access') : null;
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  return fetch(resolveUrl(input), { ...init, headers });
}

/**
 * Typed JSON API helper with consistent error normalization.
 */
export async function apiRequest<T = unknown>(input: RequestInfo | URL, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && typeof init.body === 'string' && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const resp = await apiFetch(input, { ...init, headers });
  const text = await resp.text();
  let parsed: Record<string, unknown> | null = null;
  if (text) {
    try {
      parsed = JSON.parse(text) as Record<string, unknown>;
    } catch {
      parsed = null;
    }
  }

  if (!resp.ok) {
    const message =
      (parsed && typeof parsed.error === 'string' && parsed.error) ||
      (parsed && typeof parsed.detail === 'string' && parsed.detail) ||
      `Request failed (${resp.status})`;
    const code = parsed && typeof parsed.code === 'string' ? parsed.code : undefined;
    throw new ApiError(message, resp.status, code, parsed);
  }

  return (parsed as T) ?? (undefined as T);
}

export function getSessionShopId(): string {
  return (typeof localStorage !== 'undefined' ? localStorage.getItem('sk_shop_id') : null) || '';
}
