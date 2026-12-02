import { apiRequest } from './apiClient';

export interface VerifyOtpResponse {
  tokens?: { access: string; refresh: string };
  shop_id?: string | null;
  role?: string;
  user?: { id: string; phone: string; email?: string | null; full_name?: string };
}

export interface ConflictDevice {
  id: string;
  device_id: string;
  device_name: string;
  user_agent?: string;
  last_seen_at: string;
  masked_ip: string;
}

export interface DeviceConflictData {
  error: string;
  code: 'DEVICE_LIMIT_REACHED';
  conflict_token: string;
  active_devices: ConflictDevice[];
}

export interface SignupPayload {
  shop_name: string;
  owner_name: string;
  phone: string;
  email: string;
  owner_pin: string;
}

export function getClientDeviceName(): string {
  if (typeof navigator === 'undefined') return 'Web Browser';
  const ua = navigator.userAgent || '';
  const browser = ua.includes('Edg')
    ? 'Edge'
    : ua.includes('Chrome')
      ? 'Chrome'
      : ua.includes('Firefox')
        ? 'Firefox'
        : ua.includes('Safari')
          ? 'Safari'
          : 'Browser';
  const os = ua.includes('Android')
    ? 'Android'
    : ua.includes('iPhone') || ua.includes('iPad')
      ? 'iOS'
      : ua.includes('Windows')
        ? 'Windows'
        : ua.includes('Mac')
          ? 'Mac'
          : ua.includes('Linux')
            ? 'Linux'
            : 'Device';
  return `${browser} on ${os}`;
}

export function saveAuthSession(data: VerifyOtpResponse, setShopId?: (id: string) => void): void {
  if (typeof localStorage === 'undefined') return;
  if (data.tokens?.access) localStorage.setItem('sk_access', data.tokens.access);
  if (data.tokens?.refresh) localStorage.setItem('sk_refresh', data.tokens.refresh);
  if (data.shop_id) {
    if (setShopId) {
      setShopId(data.shop_id);
    } else {
      localStorage.setItem('sk_shop_id', data.shop_id);
    }
  }
  if (data.role) localStorage.setItem('sk_role', data.role);
}

export function clearAuthSession(setShopId?: (id: string) => void): void {
  if (typeof localStorage !== 'undefined') {
    localStorage.removeItem('sk_access');
    localStorage.removeItem('sk_refresh');
    localStorage.removeItem('sk_shop_id');
    localStorage.removeItem('sk_role');
  }
  if (setShopId) setShopId('');
}

export const authApi = {
  sendOtp(
    phone: string,
    options?: { email?: string; require_account?: boolean }
  ): Promise<{ message: string; phone: string; email_masked?: string; expires_in_seconds: number }> {
    return apiRequest('/api/auth/otp/send/', {
      method: 'POST',
      body: JSON.stringify({
        phone,
        ...(options?.email ? { email: options.email } : {}),
        ...(options?.require_account !== undefined ? { require_account: options.require_account } : {}),
      }),
    });
  },

  verifyOtp(
    phone: string,
    code: string,
    options?: { email?: string; device_name?: string }
  ): Promise<VerifyOtpResponse> {
    return apiRequest<VerifyOtpResponse>('/api/auth/otp/verify/', {
      method: 'POST',
      body: JSON.stringify({
        phone,
        code,
        device_name: options?.device_name || getClientDeviceName(),
        ...(options?.email ? { email: options.email } : {}),
      }),
    });
  },

  signupSendOtp(
    payload: SignupPayload
  ): Promise<{ message: string; phone: string; email_masked?: string; expires_in_seconds: number }> {
    return apiRequest('/api/auth/signup/otp/send/', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  signupVerify(payload: SignupPayload & { code: string; device_name?: string }): Promise<VerifyOtpResponse> {
    return apiRequest<VerifyOtpResponse>('/api/auth/signup/verify/', {
      method: 'POST',
      body: JSON.stringify({
        ...payload,
        device_name: payload.device_name || getClientDeviceName(),
      }),
    });
  },

  resolveDeviceConflict(conflictToken: string, deviceSessionId: string): Promise<VerifyOtpResponse> {
    return apiRequest<VerifyOtpResponse>('/api/auth/devices/resolve-conflict/', {
      method: 'POST',
      body: JSON.stringify({
        conflict_token: conflictToken,
        device_session_id: deviceSessionId,
      }),
    });
  },

  async logout(setShopId?: (id: string) => void): Promise<void> {
    const access = typeof localStorage !== 'undefined' ? localStorage.getItem('sk_access') : null;
    const refresh = typeof localStorage !== 'undefined' ? localStorage.getItem('sk_refresh') : null;
    try {
      if (access) {
        await apiRequest('/api/auth/logout/', {
          method: 'POST',
          body: JSON.stringify({ refresh: refresh || '' }),
        });
      }
    } catch {
      // Clear local session even if token already expired or offline
    } finally {
      clearAuthSession(setShopId);
    }
  },
};
