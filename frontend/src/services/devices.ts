import { apiRequest } from './apiClient';

export interface ActiveDevice {
  id: string;
  device_id: string;
  device_name?: string;
  user_name?: string;
  user_phone: string;
  user_agent: string;
  ip_address: string;
  masked_ip?: string;
  last_seen_at: string;
}

export const devicesApi = {
  async list(): Promise<ActiveDevice[]> {
    const data = await apiRequest<ActiveDevice[] | { results?: ActiveDevice[] }>('/api/devices/');
    return Array.isArray(data) ? data : data.results || [];
  },

  revoke(id: string): Promise<{ message: string }> {
    return apiRequest<{ message: string }>(`/api/devices/${id}/revoke/`, {
      method: 'POST',
    });
  },
};
