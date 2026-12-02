import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ShieldCheck, Lock, CheckCircle2, Smartphone, Users, Download } from 'lucide-react';
import { ApiError } from '../services/apiClient';
import {
  subscriptionsApi,
  loadRazorpayCheckoutScript,
  type SubscriptionPlan,
  type CurrentSubscription,
} from '../services/subscriptions';
import { useAppStore } from '../store/AppStoreContext';

declare global {
  interface Window {
    Razorpay?: new (options: Record<string, unknown>) => { open: () => void };
  }
}

export const Subscription: React.FC = () => {
  const { notify } = useAppStore();
  const [plans, setPlans] = useState<SubscriptionPlan[]>([]);
  const [current, setCurrent] = useState<CurrentSubscription | null>(null);
  const [loading, setLoading] = useState(true);
  const [payingPlanId, setPayingPlanId] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [statusMessage, setStatusMessage] = useState('');

  const loadData = async () => {
    setLoading(true);
    setError('');
    try {
      const [plansData, currentData] = await Promise.all([
        subscriptionsApi.listPlans(),
        subscriptionsApi.getCurrent().catch(() => null),
      ]);
      setPlans(plansData);
      setCurrent(currentData);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError('Unable to load subscription plans while offline.');
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleSelectPlan = async (plan: SubscriptionPlan) => {
    setPayingPlanId(plan.id);
    setError('');
    setStatusMessage('');
    try {
      const order = await subscriptionsApi.createCheckout(plan.id);
      const loaded = await loadRazorpayCheckoutScript();
      if (!loaded || !window.Razorpay) {
        setError('Unable to load Razorpay Checkout. Please check your internet connection.');
        return;
      }

      const rzp = new window.Razorpay({
        key: order.key_id,
        amount: order.amount_paise,
        currency: order.currency,
        name: 'Kharcha Khata',
        description: `${order.plan_name} (${plan.interval})`,
        order_id: order.order_id,
        handler: async () => {
          setStatusMessage('Payment submitted. Confirming activation...');
          notify('Payment received! Confirming subscription activation...', 'info');
          setTimeout(() => {
            loadData();
          }, 2000);
        },
        theme: { color: '#111111' },
      });
      rzp.open();
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError('Failed to start checkout.');
      }
    } finally {
      setPayingPlanId(null);
    }
  };

  const formatPrice = (paise: number) =>
    `₹${(paise / 100).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;

  const intervalLabel = (interval: SubscriptionPlan['interval']) => {
    if (interval === 'MONTHLY') return 'per month';
    if (interval === 'QUARTERLY') return 'per quarter';
    return 'per year';
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <div className="border-b border-border pb-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight">Subscription &amp; Plans</h1>
          <p className="text-xs sm:text-sm text-muted mt-1">
            7-day free trial with all features. Choose a plan to keep your shop unlocked.
          </p>
        </div>
        <Link
          to="/reports"
          className="px-3.5 py-2 border border-border rounded-xl text-xs font-bold flex items-center space-x-1.5 hover:bg-surfaceHover self-start sm:self-auto"
        >
          <Download className="w-3.5 h-3.5" />
          <span>Export Data</span>
        </Link>
      </div>

      {current?.is_locked && (
        <div className="p-4 border border-red-300 dark:border-red-900 bg-red-50 dark:bg-red-950/40 rounded-2xl flex items-start space-x-3">
          <Lock className="w-5 h-5 text-red-600 dark:text-red-400 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <h2 className="text-sm font-extrabold text-red-800 dark:text-red-200">
              Shop Locked — Subscription Required
            </h2>
            <p className="text-xs text-red-700 dark:text-red-300">
              Your 7-day free trial has ended. Your shop data is completely safe and you can still view or export your records,
              but creating bills, purchases, products, and ledger entries is paused until you activate a plan.
            </p>
          </div>
        </div>
      )}

      {current && !current.is_locked && (
        <div className="p-4 border border-border bg-surface rounded-2xl flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center space-x-3">
            <ShieldCheck className="w-5 h-5 text-emerald-600 dark:text-emerald-400 shrink-0" />
            <div>
              <div className="text-sm font-bold text-foreground">
                {current.status === 'TRIAL'
                  ? '7-Day Free Trial'
                  : current.plan?.name || 'Active Subscription'}
              </div>
              <p className="text-xs text-muted">
                {current.days_remaining} {current.days_remaining === 1 ? 'day' : 'days'} remaining
                {current.plan
                  ? ` • Up to ${current.plan.max_devices_per_login} devices, ${current.plan.max_employee_logins} staff`
                  : ''}
              </p>
            </div>
          </div>
          <span className="text-xs px-3 py-1 rounded-full font-bold bg-emerald-100 text-emerald-900 dark:bg-emerald-900/30 dark:text-emerald-300 self-start sm:self-auto">
            {current.status}
          </span>
        </div>
      )}

      {error && (
        <div className="p-3 border border-red-300 dark:border-red-900 bg-red-50 dark:bg-red-950/40 rounded-xl text-xs text-red-700 dark:text-red-300 font-medium">
          {error}
        </div>
      )}

      {statusMessage && (
        <div className="p-3 border border-emerald-300 dark:border-emerald-900 bg-emerald-50 dark:bg-emerald-950/40 rounded-xl text-xs text-emerald-800 dark:text-emerald-200 font-medium">
          {statusMessage}
        </div>
      )}

      {loading ? (
        <div className="p-6 border border-border bg-surface rounded-2xl text-xs text-muted">
          Loading plans...
        </div>
      ) : plans.length === 0 ? (
        <div className="p-6 border border-border bg-surface rounded-2xl text-xs text-muted">
          No active subscription plans configured yet. Contact support or configure plans in admin.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {plans.map((plan) => {
            const bestValue = plan.is_best_value || plan.interval === 'YEARLY';
            return (
              <div
                key={plan.id}
                className={`p-5 rounded-2xl border bg-surface flex flex-col justify-between space-y-4 ${
                  bestValue ? 'border-foreground ring-1 ring-foreground/20' : 'border-border'
                }`}
              >
                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-extrabold text-foreground">{plan.name}</span>
                    {bestValue && (
                      <span className="text-[10px] px-2 py-0.5 rounded-full font-bold bg-foreground text-background uppercase tracking-wide">
                        Best value
                      </span>
                    )}
                  </div>

                  <div>
                    <span className="text-2xl font-extrabold font-mono text-foreground">
                      {formatPrice(plan.price_paise)}
                    </span>
                    <span className="text-xs text-muted ml-1.5">{intervalLabel(plan.interval)}</span>
                  </div>

                  <ul className="space-y-2 text-xs text-muted pt-1">
                    <li className="flex items-center space-x-2">
                      <Smartphone className="w-3.5 h-3.5 text-foreground shrink-0" />
                      <span>Up to {plan.max_devices_per_login} active devices</span>
                    </li>
                    <li className="flex items-center space-x-2">
                      <Users className="w-3.5 h-3.5 text-foreground shrink-0" />
                      <span>Up to {plan.max_employee_logins} staff logins</span>
                    </li>
                    <li className="flex items-center space-x-2">
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                      <span>POS, Credit Ledger, Stock &amp; Offline Sync</span>
                    </li>
                  </ul>
                </div>

                <button
                  type="button"
                  disabled={payingPlanId !== null}
                  onClick={() => handleSelectPlan(plan)}
                  className="w-full h-10 bg-primary text-primaryForeground font-bold text-xs rounded-xl hover:opacity-90 disabled:opacity-50 transition-opacity cursor-pointer"
                >
                  {payingPlanId === plan.id ? 'Starting checkout...' : 'Choose Plan'}
                </button>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
