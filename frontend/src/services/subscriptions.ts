import { apiRequest, getSessionShopId } from './apiClient';

export interface PlanFeatureFlag {
  id: string;
  name: string;
  is_enabled: boolean;
}

export interface SubscriptionPlan {
  id: string;
  name: string;
  interval: 'MONTHLY' | 'QUARTERLY' | 'YEARLY';
  price_paise: number;
  limits?: Record<string, unknown>;
  max_employee_logins: number;
  max_devices_per_login: number;
  is_best_value: boolean;
  is_active: boolean;
  feature_flags?: PlanFeatureFlag[];
}

export interface CurrentSubscription {
  id: string;
  shop: string;
  plan: SubscriptionPlan | null;
  status: 'TRIAL' | 'ACTIVE' | 'GRACE' | 'EXPIRED' | 'CANCELLED' | 'SUSPENDED';
  trial_start: string;
  trial_end: string;
  current_period_start: string | null;
  current_period_end: string | null;
  grace_end: string | null;
  is_write_allowed: boolean;
  is_locked: boolean;
  days_remaining: number;
}

export interface CheckoutOrderResponse {
  order_id: string;
  amount_paise: number;
  currency: string;
  key_id: string;
  plan_id: string;
  plan_name: string;
  shop_id: string;
  shop_name: string;
}

function withShopQuery(path: string, shopId?: string): string {
  const sid = shopId || getSessionShopId();
  return sid ? `${path}?shop_id=${encodeURIComponent(sid)}` : path;
}

export function loadRazorpayCheckoutScript(): Promise<boolean> {
  if (typeof window === 'undefined') return Promise.resolve(false);
  if ((window as unknown as { Razorpay?: unknown }).Razorpay) {
    return Promise.resolve(true);
  }
  return new Promise((resolve) => {
    const script = document.createElement('script');
    script.src = 'https://checkout.razorpay.com/v1/checkout.js';
    script.async = true;
    script.onload = () => resolve(true);
    script.onerror = () => resolve(false);
    document.body.appendChild(script);
  });
}

export const subscriptionsApi = {
  listPlans(): Promise<SubscriptionPlan[]> {
    return apiRequest<SubscriptionPlan[]>('/api/subscriptions/plans/');
  },

  getCurrent(shopId?: string): Promise<CurrentSubscription> {
    return apiRequest<CurrentSubscription>(withShopQuery('/api/subscriptions/current/', shopId));
  },

  createCheckout(planId: string, shopId?: string): Promise<CheckoutOrderResponse> {
    return apiRequest<CheckoutOrderResponse>(withShopQuery('/api/subscriptions/checkout/', shopId), {
      method: 'POST',
      body: JSON.stringify({ plan_id: planId }),
    });
  },
};
