import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ApiError } from '../services/apiClient';
import { authApi } from '../services/auth';
import { env } from '../config/env';
import { useAppStore } from '../store/AppStoreContext';

export const Login: React.FC = () => {
  const [phone, setPhone] = useState('');
  const [otp, setOtp] = useState('');
  const [step, setStep] = useState<'PHONE' | 'OTP'>('PHONE');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const navigate = useNavigate();
  const { setShopId } = useAppStore();

  const handleSendOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (phone.length !== 10) {
      setError('Phone 10 digit ka hona chahiye');
      return;
    }
    setLoading(true);
    setError('');
    try {
      await authApi.sendOtp(`${env.defaultCountryCode}${phone}`);
      setStep('OTP');
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setStep('OTP');
      }
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (otp.length < 4) {
      setError('Sahi OTP darj karein');
      return;
    }
    setLoading(true);
    setError('');
    try {
      const data = await authApi.verifyOtp(`${env.defaultCountryCode}${phone}`, otp);
      if (data.tokens?.access) localStorage.setItem('sk_access', data.tokens.access);
      if (data.tokens?.refresh) localStorage.setItem('sk_refresh', data.tokens.refresh);
      if (data.shop_id) setShopId(data.shop_id);
      if (data.role) localStorage.setItem('sk_role', data.role);
      navigate('/');
    } catch (err) {
      if (err instanceof ApiError) {
        const remaining = (err.data as { remaining_attempts?: number } | undefined)?.remaining_attempts;
        setError(
          remaining != null
            ? `Galat OTP. ${remaining} koshish baqi hai.`
            : err.message
        );
      } else {
        navigate('/');
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-background flex items-center justify-center p-4">
      <div className="w-full max-w-[340px] border border-border bg-surface p-5 rounded-[4px] space-y-4">
        {/* App Name & Header */}
        <div className="border-b border-border pb-3 flex items-center space-x-3">
          <img src="/logo.svg" alt="Kharcha Khata" className="h-9 w-9 rounded-[6px]" />
          <div>
            <h1 className="text-base font-bold tracking-tight text-foreground">Kharcha Khata</h1>
            <p className="text-xs text-muted">Dukan Khata &amp; POS</p>
          </div>
        </div>

        {error && (
          <div className="border border-red-300 dark:border-red-900 bg-red-50 dark:bg-red-950/40 px-3 py-2 rounded-[4px]">
            <p className="text-xs text-red-700 dark:text-red-300 font-medium">{error}</p>
          </div>
        )}

        {step === 'PHONE' ? (
          <form onSubmit={handleSendOtp} className="space-y-3">
            <div>
              <label className="text-xs font-semibold text-muted block mb-1">Mobile Number</label>
              <div className="flex border border-border rounded-[6px] bg-background focus-within:border-foreground">
                <span className="px-2.5 py-2 text-xs font-mono font-semibold text-muted border-r border-border flex items-center">+91</span>
                <input
                  type="tel"
                  value={phone}
                  onChange={(e) => {
                    setPhone(e.target.value.replace(/\D/g, '').slice(0, 10));
                    if (error) setError('');
                  }}
                  placeholder="10-digit number"
                  className="w-full h-9 px-2.5 bg-transparent text-foreground font-mono text-sm outline-none"
                  autoFocus
                  required
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading || phone.length !== 10}
              className="w-full h-10 bg-primary text-primaryForeground font-semibold text-sm rounded-[6px] hover:opacity-90 disabled:opacity-40 transition-opacity cursor-pointer"
            >
              {loading ? 'Bhej rahe hain...' : 'OTP Bhejo'}
            </button>
          </form>
        ) : (
          <form onSubmit={handleVerifyOtp} className="space-y-3">
            <div>
              <label className="text-xs font-semibold text-muted block mb-1">
                OTP (+91 {phone})
              </label>
              <input
                type="text"
                value={otp}
                onChange={(e) => {
                  setOtp(e.target.value.replace(/\D/g, '').slice(0, 6));
                  if (error) setError('');
                }}
                placeholder="6-digit OTP"
                className="w-full h-9 px-2.5 border border-border rounded-[6px] bg-background text-foreground text-center font-mono text-base font-bold tracking-widest outline-none focus:border-foreground"
                autoFocus
                required
              />
            </div>

            <button
              type="submit"
              disabled={loading || otp.length < 4}
              className="w-full h-10 bg-primary text-primaryForeground font-semibold text-sm rounded-[6px] hover:opacity-90 disabled:opacity-40 transition-opacity cursor-pointer"
            >
              {loading ? 'Jaanch rahe hain...' : 'Dukan Kholein'}
            </button>

            <button
              type="button"
              onClick={() => { setStep('PHONE'); setError(''); }}
              className="w-full text-center text-xs text-muted hover:text-foreground cursor-pointer pt-1"
            >
              ← Number badlein
            </button>
          </form>
        )}

        <div className="pt-2 border-t border-border text-center">
          <button
            onClick={() => navigate('/')}
            className="text-xs text-muted hover:text-foreground cursor-pointer underline"
          >
            Counter Kholein (Demo Mode)
          </button>
        </div>
      </div>
    </div>
  );
};
