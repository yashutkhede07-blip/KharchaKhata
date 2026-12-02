import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Smartphone, LogOut } from 'lucide-react';
import { ApiError } from '../services/apiClient';
import {
  authApi,
  saveAuthSession,
  type ConflictDevice,
  type DeviceConflictData,
} from '../services/auth';
import { env } from '../config/env';
import { useAppStore } from '../store/AppStoreContext';

const INDIAN_MOBILE_RE = /^[6-9]\d{9}$/;
const OWNER_PIN_RE = /^\d{4,6}$/;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

interface LoginProps {
  initialMode?: 'LOGIN' | 'SIGNUP';
}

export const Login: React.FC<LoginProps> = ({ initialMode = 'LOGIN' }) => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { setShopId } = useAppStore();

  const [mode, setMode] = useState<'LOGIN' | 'SIGNUP'>(initialMode);
  const [step, setStep] = useState<'FORM' | 'OTP' | 'DEVICE_CONFLICT'>('FORM');

  // Shared / Login state
  const [phone, setPhone] = useState('');
  const [otp, setOtp] = useState('');
  const [maskedEmail, setMaskedEmail] = useState('');

  // Signup-only fields (strictly the 5 required fields)
  const [shopName, setShopName] = useState('');
  const [ownerName, setOwnerName] = useState('');
  const [email, setEmail] = useState('');
  const [ownerPin, setOwnerPin] = useState('');

  // 409 Device conflict resolution state
  const [conflictToken, setConflictToken] = useState('');
  const [conflictDevices, setConflictDevices] = useState<ConflictDevice[]>([]);
  const [resolvingId, setResolvingId] = useState<string | null>(null);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const switchMode = (nextMode: 'LOGIN' | 'SIGNUP') => {
    setMode(nextMode);
    setStep('FORM');
    setOtp('');
    setError('');
    setMaskedEmail('');
    setConflictToken('');
    setConflictDevices([]);
  };

  const handleLoginSendOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!INDIAN_MOBILE_RE.test(phone)) {
      setError('Phone must be 10 digits starting with 6-9');
      return;
    }
    setLoading(true);
    setError('');
    try {
      const resp = await authApi.sendOtp(`${env.defaultCountryCode}${phone}`, {
        require_account: true,
      });
      setMaskedEmail(resp.email_masked || '');
      setStep('OTP');
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError(t('networkError'));
      }
    } finally {
      setLoading(false);
    }
  };

  const handleSignupSendOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!shopName.trim()) {
      setError('Shop name is required');
      return;
    }
    if (!ownerName.trim()) {
      setError('Owner name is required');
      return;
    }
    if (!INDIAN_MOBILE_RE.test(phone)) {
      setError('Phone must be 10 digits starting with 6-9');
      return;
    }
    if (!EMAIL_RE.test(email.trim())) {
      setError('Enter a valid email address');
      return;
    }
    if (!OWNER_PIN_RE.test(ownerPin)) {
      setError('Owner PIN must be 4 to 6 digits');
      return;
    }

    setLoading(true);
    setError('');
    try {
      const resp = await authApi.signupSendOtp({
        shop_name: shopName.trim(),
        owner_name: ownerName.trim(),
        phone: `${env.defaultCountryCode}${phone}`,
        email: email.trim().toLowerCase(),
        owner_pin: ownerPin,
      });
      setMaskedEmail(resp.email_masked || email.trim().toLowerCase());
      setStep('OTP');
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError(t('networkError'));
      }
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (otp.length !== 6) {
      setError('Enter the 6-digit OTP sent to your email');
      return;
    }
    setLoading(true);
    setError('');
    try {
      const e164Phone = `${env.defaultCountryCode}${phone}`;
      const data =
        mode === 'SIGNUP'
          ? await authApi.signupVerify({
              shop_name: shopName.trim(),
              owner_name: ownerName.trim(),
              phone: e164Phone,
              email: email.trim().toLowerCase(),
              owner_pin: ownerPin,
              code: otp,
            })
          : await authApi.verifyOtp(e164Phone, otp);

      saveAuthSession(data, setShopId);
      navigate(mode === 'SIGNUP' ? '/setup' : '/');
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 409) {
          const conflict = err.data as DeviceConflictData | undefined;
          if (conflict?.conflict_token && Array.isArray(conflict.active_devices)) {
            setConflictToken(conflict.conflict_token);
            setConflictDevices(conflict.active_devices);
            setStep('DEVICE_CONFLICT');
            setError('');
            return;
          }
        }
        const remaining = (err.data as { remaining_attempts?: number } | undefined)?.remaining_attempts;
        setError(
          remaining != null
            ? t('otpAttemptsRemaining', { remaining })
            : err.message
        );
      } else {
        setError(t('networkError'));
      }
    } finally {
      setLoading(false);
    }
  };

  const handleLogoutConflictDevice = async (deviceSessionId: string) => {
    if (!conflictToken) return;
    setResolvingId(deviceSessionId);
    setError('');
    try {
      const data = await authApi.resolveDeviceConflict(conflictToken, deviceSessionId);
      saveAuthSession(data, setShopId);
      navigate(mode === 'SIGNUP' ? '/setup' : '/');
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError(t('networkError'));
      }
    } finally {
      setResolvingId(null);
    }
  };

  const isDuplicatePhoneError = error.includes('already has a shop');

  return (
    <div className="min-h-screen bg-background flex items-center justify-center p-4">
      <div className="w-full max-w-[380px] border border-border bg-surface p-5 rounded-[4px] space-y-4">
        {/* App Name & Header */}
        <div className="border-b border-border pb-3 flex items-center space-x-3">
          <img src="/logo.svg" alt="Kharcha Khata" className="h-9 w-9 rounded-[6px]" />
          <div>
            <h1 className="text-base font-bold tracking-tight text-foreground">{t('appName')}</h1>
            <p className="text-xs text-muted">{t('loginSubtitle')}</p>
          </div>
        </div>

        {/* Mode Switch Tabs */}
        {step !== 'DEVICE_CONFLICT' && (
          <div className="grid grid-cols-2 gap-1 p-1 bg-background border border-border rounded-[6px]">
            <button
              type="button"
              onClick={() => switchMode('LOGIN')}
              className={`py-1.5 text-xs font-semibold rounded-[4px] transition-colors cursor-pointer ${
                mode === 'LOGIN'
                  ? 'bg-primary text-primaryForeground'
                  : 'text-muted hover:text-foreground'
              }`}
            >
              Log In
            </button>
            <button
              type="button"
              onClick={() => switchMode('SIGNUP')}
              className={`py-1.5 text-xs font-semibold rounded-[4px] transition-colors cursor-pointer ${
                mode === 'SIGNUP'
                  ? 'bg-primary text-primaryForeground'
                  : 'text-muted hover:text-foreground'
              }`}
            >
              Create Shop
            </button>
          </div>
        )}

        {error && (
          <div className="border border-red-300 dark:border-red-900 bg-red-50 dark:bg-red-950/40 px-3 py-2 rounded-[4px] space-y-1.5">
            <p className="text-xs text-red-700 dark:text-red-300 font-medium">{error}</p>
            {isDuplicatePhoneError && mode === 'SIGNUP' && (
              <button
                type="button"
                onClick={() => switchMode('LOGIN')}
                className="text-xs font-semibold text-foreground underline cursor-pointer"
              >
                Log in with +91 {phone}
              </button>
            )}
          </div>
        )}

        {step === 'DEVICE_CONFLICT' ? (
          <div className="space-y-3">
            <div className="border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/30 p-3 rounded-[4px]">
              <p className="text-xs font-semibold text-amber-900 dark:text-amber-200">
                This account is active on 2 devices. Log out from one to continue.
              </p>
            </div>

            <div className="space-y-2">
              {conflictDevices.map((dev) => (
                <div
                  key={dev.id}
                  className="p-3 border border-border rounded-[6px] bg-background flex items-center justify-between gap-2"
                >
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex items-center space-x-1.5">
                      <Smartphone className="w-3.5 h-3.5 text-muted shrink-0" />
                      <span className="text-xs font-bold text-foreground truncate">
                        {dev.device_name || `Device ${dev.device_id.slice(0, 8)}`}
                      </span>
                    </div>
                    <p className="text-[11px] text-muted font-mono">{dev.masked_ip}</p>
                    <p className="text-[11px] text-muted">
                      Last seen:{' '}
                      {new Date(dev.last_seen_at).toLocaleString('en-IN', {
                        timeZone: 'Asia/Kolkata',
                        dateStyle: 'short',
                        timeStyle: 'short',
                      })}
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={resolvingId !== null}
                    onClick={() => handleLogoutConflictDevice(dev.id)}
                    className="px-2.5 py-1.5 rounded-[4px] border border-red-300 dark:border-red-800 text-red-700 dark:text-red-300 hover:bg-red-50 dark:hover:bg-red-950/40 text-xs font-semibold flex items-center space-x-1 shrink-0 cursor-pointer disabled:opacity-50"
                  >
                    <LogOut className="w-3 h-3" />
                    <span>{resolvingId === dev.id ? 'Logging out...' : 'Log out device'}</span>
                  </button>
                </div>
              ))}
            </div>

            <button
              type="button"
              onClick={() => {
                setStep('FORM');
                setOtp('');
                setConflictToken('');
                setConflictDevices([]);
                setError('');
              }}
              className="w-full text-center text-xs text-muted hover:text-foreground cursor-pointer pt-1"
            >
              ← Back to login
            </button>
          </div>
        ) : step === 'FORM' && mode === 'LOGIN' ? (
          <form onSubmit={handleLoginSendOtp} className="space-y-3">
            <div>
              <label className="text-xs font-semibold text-muted block mb-1">Phone Number</label>
              <div className="flex border border-border rounded-[6px] bg-background focus-within:border-foreground">
                <span className="px-2.5 py-2 text-xs font-mono font-semibold text-muted border-r border-border flex items-center">+91</span>
                <input
                  type="tel"
                  value={phone}
                  onChange={(e) => {
                    setPhone(e.target.value.replace(/\D/g, '').slice(0, 10));
                    if (error) setError('');
                  }}
                  placeholder="10-digit mobile number"
                  className="w-full h-9 px-2.5 bg-transparent text-foreground font-mono text-sm outline-none"
                  autoFocus
                  required
                />
              </div>
              <p className="text-[11px] text-muted mt-1">OTP will be sent to the email on record.</p>
            </div>

            <button
              type="submit"
              disabled={loading || phone.length !== 10}
              className="w-full h-10 bg-primary text-primaryForeground font-semibold text-sm rounded-[6px] hover:opacity-90 disabled:opacity-40 transition-opacity cursor-pointer"
            >
              {loading ? t('sending') : t('sendOtp')}
            </button>
          </form>
        ) : step === 'FORM' && mode === 'SIGNUP' ? (
          <form onSubmit={handleSignupSendOtp} className="space-y-2.5">
            <div>
              <label className="text-xs font-semibold text-muted block mb-1">Shop Name</label>
              <input
                type="text"
                value={shopName}
                onChange={(e) => {
                  setShopName(e.target.value);
                  if (error) setError('');
                }}
                placeholder="e.g. Ramesh Kirana"
                className="w-full h-9 px-2.5 border border-border rounded-[6px] bg-background text-foreground text-sm outline-none focus:border-foreground"
                required
              />
            </div>

            <div>
              <label className="text-xs font-semibold text-muted block mb-1">Owner Name</label>
              <input
                type="text"
                value={ownerName}
                onChange={(e) => {
                  setOwnerName(e.target.value);
                  if (error) setError('');
                }}
                placeholder="e.g. Ramesh Sharma"
                className="w-full h-9 px-2.5 border border-border rounded-[6px] bg-background text-foreground text-sm outline-none focus:border-foreground"
                required
              />
            </div>

            <div>
              <label className="text-xs font-semibold text-muted block mb-1">Phone Number</label>
              <div className="flex border border-border rounded-[6px] bg-background focus-within:border-foreground">
                <span className="px-2.5 py-2 text-xs font-mono font-semibold text-muted border-r border-border flex items-center">+91</span>
                <input
                  type="tel"
                  value={phone}
                  onChange={(e) => {
                    setPhone(e.target.value.replace(/\D/g, '').slice(0, 10));
                    if (error) setError('');
                  }}
                  placeholder="10-digit mobile number"
                  className="w-full h-9 px-2.5 bg-transparent text-foreground font-mono text-sm outline-none"
                  required
                />
              </div>
            </div>

            <div>
              <label className="text-xs font-semibold text-muted block mb-1">Email Address</label>
              <input
                type="email"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  if (error) setError('');
                }}
                placeholder="owner@example.com"
                className="w-full h-9 px-2.5 border border-border rounded-[6px] bg-background text-foreground text-sm outline-none focus:border-foreground"
                required
              />
            </div>

            <div>
              <label className="text-xs font-semibold text-muted block mb-1">Owner PIN (4–6 digits)</label>
              <input
                type="password"
                inputMode="numeric"
                value={ownerPin}
                onChange={(e) => {
                  setOwnerPin(e.target.value.replace(/\D/g, '').slice(0, 6));
                  if (error) setError('');
                }}
                placeholder="4 to 6 digit PIN"
                className="w-full h-9 px-2.5 border border-border rounded-[6px] bg-background text-foreground font-mono text-sm outline-none focus:border-foreground"
                required
              />
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full h-10 bg-primary text-primaryForeground font-semibold text-sm rounded-[6px] hover:opacity-90 disabled:opacity-40 transition-opacity cursor-pointer mt-1"
            >
              {loading ? t('sending') : 'Verify Email & Create Shop'}
            </button>
          </form>
        ) : (
          <form onSubmit={handleVerifyOtp} className="space-y-3">
            <div className="text-xs text-muted bg-background border border-border rounded-[4px] p-2.5">
              {maskedEmail ? (
                <span>
                  Verification code sent to <strong className="text-foreground">{maskedEmail}</strong> for{' '}
                  <strong className="text-foreground font-mono">+91 {phone}</strong>.
                </span>
              ) : (
                <span>
                  Enter the 6-digit OTP sent to your registered email for{' '}
                  <strong className="text-foreground font-mono">+91 {phone}</strong>.
                </span>
              )}
            </div>

            <div>
              <label className="text-xs font-semibold text-muted block mb-1">6-Digit OTP</label>
              <input
                type="text"
                inputMode="numeric"
                value={otp}
                onChange={(e) => {
                  setOtp(e.target.value.replace(/\D/g, '').slice(0, 6));
                  if (error) setError('');
                }}
                placeholder="000000"
                className="w-full h-9 px-2.5 border border-border rounded-[6px] bg-background text-foreground text-center font-mono text-base font-bold tracking-widest outline-none focus:border-foreground"
                autoFocus
                required
              />
            </div>

            <button
              type="submit"
              disabled={loading || otp.length !== 6}
              className="w-full h-10 bg-primary text-primaryForeground font-semibold text-sm rounded-[6px] hover:opacity-90 disabled:opacity-40 transition-opacity cursor-pointer"
            >
              {loading ? t('verifying') : mode === 'SIGNUP' ? 'Verify & Create Shop' : t('login')}
            </button>

            <button
              type="button"
              onClick={() => {
                setStep('FORM');
                setOtp('');
                setError('');
              }}
              className="w-full text-center text-xs text-muted hover:text-foreground cursor-pointer pt-1"
            >
              {mode === 'SIGNUP' ? '← Edit details' : t('changeNumber')}
            </button>
          </form>
        )}

        <div className="pt-2 border-t border-border text-center">
          <button
            onClick={() => navigate('/')}
            className="text-xs text-muted hover:text-foreground cursor-pointer underline"
          >
            {t('demoMode')}
          </button>
        </div>
      </div>
    </div>
  );
};
