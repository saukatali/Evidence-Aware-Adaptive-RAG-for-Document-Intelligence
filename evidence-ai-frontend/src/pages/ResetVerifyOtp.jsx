import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Clock, MailCheck, RefreshCw } from 'lucide-react';
import toast from 'react-hot-toast';
import { authService } from '../services/authService';
import { AuthAlert, AuthSubmit } from '../components/auth/AuthFields';
import { describeAuthError } from '../utils/authForm';

const OTP_LENGTH = 6;

function formatTimer(seconds) {
  const safe = Math.max(0, Math.floor(seconds));
  return `${Math.floor(safe / 60)}:${String(safe % 60).padStart(2, '0')}`;
}

function localMaskEmail(email) {
  const clean = (email || '').trim().toLowerCase();
  if (!clean.includes('@')) return clean;
  const [local, domain] = clean.split('@');
  if (local.length <= 2) return `${local[0] || '*'}*@${domain}`;
  return `${local[0]}${'*'.repeat(Math.min(Math.max(local.length - 2, 2), 6))}${local[local.length - 1]}@${domain}`;
}

export default function ResetVerifyOtp() {
  const location = useLocation();
  const navigate = useNavigate();
  const state = location.state || {};
  const email = (state.email || '').trim().toLowerCase();

  const [maskedEmail, setMaskedEmail] = useState(state.maskedEmail || localMaskEmail(email));
  const [digits, setDigits] = useState(() => Array(OTP_LENGTH).fill(''));
  const [expiresIn, setExpiresIn] = useState(state.expiresInSeconds ?? 300);
  const [resendIn, setResendIn] = useState(state.resendCooldownSeconds ?? 60);
  const [loading, setLoading] = useState(false);
  const [resending, setResending] = useState(false);
  const [formError, setFormError] = useState('');
  const [infoMessage, setInfoMessage] = useState(
    state.infoMessage || "If an account exists with this email, we've sent a 6-digit reset code."
  );

  const inputsRef = useRef([]);
  const lastAutoSubmittedRef = useRef('');

  useEffect(() => {
    const id = window.setInterval(() => {
      setExpiresIn((prev) => (prev > 0 ? prev - 1 : 0));
      setResendIn((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    if (email) {
      const t = window.setTimeout(() => inputsRef.current[0]?.focus(), 120);
      return () => window.clearTimeout(t);
    }
    return undefined;
  }, [email]);

  const submitCode = useCallback(
    async (codeToVerify) => {
      if (!email || loading) return;
      if (codeToVerify.length !== OTP_LENGTH || !/^\d{6}$/.test(codeToVerify)) {
        setFormError('Enter all 6 digits of your verification code.');
        return;
      }

      setLoading(true);
      setFormError('');
      try {
        const res = await authService.verifyResetOtp(email, codeToVerify);
        toast.success('OTP verified. Create your new password.');
        navigate('/forgot-password/reset', {
          replace: true,
          state: {
            email,
            maskedEmail,
            resetToken: res.reset_token,
          },
        });
      } catch (err) {
        setFormError(describeAuthError(err, 'Invalid or expired verification code.'));
        if (err?.data?.code === 'OTP_EXPIRED' || err?.data?.code === 'OTP_MAX_ATTEMPTS') {
          setExpiresIn(0);
        }
        inputsRef.current[OTP_LENGTH - 1]?.focus();
      } finally {
        setLoading(false);
      }
    },
    [email, loading, maskedEmail, navigate]
  );

  const fullCode = digits.join('');
  useEffect(() => {
    if (
      fullCode.length === OTP_LENGTH &&
      /^\d{6}$/.test(fullCode) &&
      lastAutoSubmittedRef.current !== fullCode &&
      !loading
    ) {
      lastAutoSubmittedRef.current = fullCode;
      submitCode(fullCode);
    }
  }, [fullCode, loading, submitCode]);

  const updateDigit = (index, rawValue) => {
    const onlyDigits = rawValue.replace(/\D/g, '');
    if (!onlyDigits) {
      setDigits((prev) => {
        const next = [...prev];
        next[index] = '';
        return next;
      });
      lastAutoSubmittedRef.current = '';
      if (formError) setFormError('');
      return;
    }

    const chars = onlyDigits.slice(0, OTP_LENGTH).split('');
    setDigits((prev) => {
      const next = [...prev];
      chars.forEach((ch, offset) => {
        const target = index + offset;
        if (target < OTP_LENGTH) next[target] = ch;
      });
      return next;
    });
    if (formError) setFormError('');
    lastAutoSubmittedRef.current = '';
    inputsRef.current[Math.min(index + chars.length, OTP_LENGTH - 1)]?.focus();
  };

  const handleKeyDown = (index, e) => {
    if (e.key === 'Backspace' && !digits[index] && index > 0) {
      e.preventDefault();
      setDigits((prev) => {
        const next = [...prev];
        next[index - 1] = '';
        return next;
      });
      lastAutoSubmittedRef.current = '';
      inputsRef.current[index - 1]?.focus();
    } else if (e.key === 'ArrowLeft' && index > 0) {
      e.preventDefault();
      inputsRef.current[index - 1]?.focus();
    } else if (e.key === 'ArrowRight' && index < OTP_LENGTH - 1) {
      e.preventDefault();
      inputsRef.current[index + 1]?.focus();
    }
  };

  const handlePaste = (e) => {
    e.preventDefault();
    const pasted = (e.clipboardData?.getData('text') || '').replace(/\D/g, '').slice(0, OTP_LENGTH);
    if (!pasted) return;
    const next = Array(OTP_LENGTH).fill('');
    pasted.split('').forEach((ch, idx) => {
      next[idx] = ch;
    });
    setDigits(next);
    setFormError('');
    lastAutoSubmittedRef.current = '';
    inputsRef.current[Math.max(0, Math.min(pasted.length, OTP_LENGTH) - 1)]?.focus();
  };

  const handleResend = async () => {
    if (!email || resendIn > 0 || resending) return;
    setResending(true);
    setFormError('');
    try {
      const res = await authService.resendResetOtp(email);
      setDigits(Array(OTP_LENGTH).fill(''));
      lastAutoSubmittedRef.current = '';
      setExpiresIn(res.expires_in_seconds ?? 300);
      setResendIn(res.resend_cooldown_seconds ?? 60);
      if (res.masked_email) setMaskedEmail(res.masked_email);
      setInfoMessage('A new 6-digit password reset code has been sent if the account exists.');
      toast.success('Reset code resent');
      inputsRef.current[0]?.focus();
    } catch (err) {
      setFormError(describeAuthError(err, 'Could not resend reset code.'));
      if (err?.data?.retry_after_seconds) {
        setResendIn(Math.min(err.data.retry_after_seconds, 60));
      }
    } finally {
      setResending(false);
    }
  };

  if (!email) {
    return (
      <div className="otp-empty">
        <p className="auth-note">
          Enter your registered email address first to receive a password reset code.
        </p>
        <Link to="/forgot-password" className="auth-submit otp-link-btn">
          Go to Forgot Password
        </Link>
      </div>
    );
  }

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        submitCode(digits.join(''));
      }}
      noValidate
    >
      <div className="otp-email-pill" aria-label="Password reset code destination">
        <MailCheck size={16} aria-hidden="true" />
        <span>{maskedEmail || email}</span>
      </div>

      <AuthAlert message={formError} />

      {infoMessage && !formError && (
        <div className="auth-success" role="status">
          {infoMessage}
        </div>
      )}

      <div className="otp-group" role="group" aria-label="Six-digit reset code" onPaste={handlePaste}>
        {digits.map((digit, index) => (
          <input
            key={index}
            ref={(el) => {
              inputsRef.current[index] = el;
            }}
            type="text"
            inputMode="numeric"
            pattern="[0-9]*"
            autoComplete={index === 0 ? 'one-time-code' : 'off'}
            maxLength={1}
            value={digit}
            onChange={(e) => updateDigit(index, e.target.value)}
            onKeyDown={(e) => handleKeyDown(index, e)}
            onFocus={(e) => e.target.select()}
            disabled={loading}
            aria-label={`Digit ${index + 1} of ${OTP_LENGTH}`}
            aria-invalid={Boolean(formError)}
            className={`otp-box ${digit ? 'has-value' : ''} ${formError ? 'is-error' : ''}`}
          />
        ))}
      </div>

      <div className="otp-meta-row">
        <span className={`otp-timer ${expiresIn === 0 ? 'is-expired' : ''}`}>
          <Clock size={14} aria-hidden="true" />
          {expiresIn > 0 ? `Code expires in ${formatTimer(expiresIn)}` : 'Code expired — resend a new one'}
        </span>
      </div>

      <AuthSubmit loading={loading} loadingLabel="Verifying…">
        Verify OTP
      </AuthSubmit>

      <div className="otp-resend-row">
        <span className="otp-resend-label">Didn’t receive the code?</span>
        <button
          type="button"
          className="otp-resend-btn"
          onClick={handleResend}
          disabled={resendIn > 0 || resending || loading}
        >
          <RefreshCw size={13} className={resending ? 'otp-spin' : ''} aria-hidden="true" />
          {resending
            ? 'Sending…'
            : resendIn > 0
              ? `Resend OTP in ${resendIn}s`
              : 'Resend OTP'}
        </button>
      </div>
    </form>
  );
}

