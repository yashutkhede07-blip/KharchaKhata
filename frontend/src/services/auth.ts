import { apiRequest } from './apiClient';

export interface VerifyOtpResponse {
  tokens?: { access: string; refresh: string };
  shop_id?: string | null;
  role?: string;
  user?: { id: string; phone: string; full_name?: string };
}

export const authApi = {
  sendOtp(phone: string): Promise<{ message: string; expires_in_seconds: number }> {
    return apiRequest('/api/auth/otp/send/', {
      method: 'POST',
      body: JSON.stringify({ phone }),
    });
  },

  verifyOtp(phone: string, code: string): Promise<VerifyOtpResponse> {
    return apiRequest<VerifyOtpResponse>('/api/auth/otp/verify/', {
      method: 'POST',
      body: JSON.stringify({ phone, code }),
    });
  },
};
