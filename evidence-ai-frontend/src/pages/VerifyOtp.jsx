import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { AnimatePresence, motion } from 'motion/react';
import { CheckCircle2, Clock, MailCheck, RefreshCw } from 'lucide-react';
import toast from 'react-hot-toast';
import { authService } from '../services/authService';
import { AuthAlert, AuthSubmit } from '../components/auth/AuthFields';
import { describeAuthError } from '../utils/authForm';

const OTP_LENGTH = 6;
const MICRO_EASE = [0.22, 1, 0.36, 1];

function formatTimer(seconds) {
  const safe = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${mins}:${String(secs).padStart(2, '0')}`;
}

function localMaskEmail(email) {
  const clean = (email || '').trim().toLowerCase();
  if (!clean.includes('@')) return clean;
  const [local, domain] = clean.split('@');
  if (local.length <= 2) return `${local[0] || '*'}*@${domain}`;
  return `${local[0]}${'*'.repeat(Math.min(Math.max(local.length - 2, 2), 6))}${local[local.length - 1]}@${domain}`;
}

export default function VerifyOtp() {
  const location = useLocation();
  const navigate = useNavigate();
  const state = location.state || {};

  const queryEmail = useMemo(() => {
    const params = new URLSearchParams(location.search);
    return (params.get('email') || '').trim().toLowerCase();
  }, [location.search]);

  const email = (state.email || queryEmail || '').trim().toLowerCase();

  const [maskedEmail, setMaskedEmail] = useState(state.maskedEmail || localMaskEmail(email));
  const [digits, setDigits] = useState(() => Array(OTP_LENGTH).fill(''));
  const [expiresIn, setExpiresIn] = useState(state.expiresInSeconds ?? 300);
  const [resendIn, setResendIn] = useState(state.resendCooldownSeconds ?? 60);
  const [loading, setLoading] = useState(false);
  const [resending, setResending] = useState(false);
  const [formError, setFormError] = useState('');
  const [infoMessage, setInfoMessage] = useState('');
  const [verified, setVerified] = useState(false);

  const inputsRef = useRef([]);
  const lastAutoSubmittedRef = useRef('');

  // Sync timers & masked email with server on mount
  useEffect(() => {
    if (!email) return;
    let active = true;
    authService
      .getVerificationStatus(email)
      .then((status) => {
        if (!active) return;
        if (status.masked_email) setMaskedEmail(status.masked_email);
        if (status.is_verified) {
          setVerified(true);
          return;
        }
        if (typeof status.expires_in_seconds === 'number') {
          setExpiresIn(status.expires_in_seconds);
        }
        if (typeof status.resend_cooldown_seconds === 'number') {
          setResendIn(status.resend_cooldown_seconds);
        }
      })
      .catch(() => {
        // Keep initial state timers if status check fails temporarily
      });
    return () => {
      active = false;
    };
  }, [email]);

  // Countdown tick for expiry & resend cooldown
  useEffect(() => {
    if (verified) return;
    const id = window.setInterval(() => {
      setExpiresIn((prev) => (prev > 0 ? prev - 1 : 0));
      setResendIn((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(id);
  }, [verified]);

  // Focus first OTP box on mount
  useEffect(() => {
    if (email && !verified) {
      const t = window.setTimeout(() => inputsRef.current[0]?.focus(), 120);
      return () => window.clearTimeout(t);
    }
    return undefined;
  }, [email, verified]);

  const submitCode = useCallback(
    async (codeToVerify) => {
      if (!email || loading || verified) return;
      if (codeToVerify.length !== OTP_LENGTH || !/^\d{6}$/.test(codeToVerify)) {
        setFormError('Enter all 6 digits of your verification code.');
        return;
      }

      setLoading(true);
      setFormError('');
      setInfoMessage('');

      try {
        const res = await authService.verifyOtp(email, codeToVerify);
        setVerified(true);
        const msg =
          res?.message || 'Your email has been successfully verified. Welcome to Evidence AI!';
        toast.success(msg);
        window.setTimeout(() => {
          navigate('/login', {
            replace: true,
            state: { justVerified: true, verifiedEmail: email },
          });
        }, 1600);
      } catch (err) {
        setFormError(describeAuthError(err, 'Invalid or expired verification code.'));
        if (err?.data?.code === 'OTP_EXPIRED' || err?.data?.code === 'OTP_MAX_ATTEMPTS') {
          setExpiresIn(0);
        }
        // Focus last filled box for quick correction
        inputsRef.current[OTP_LENGTH - 1]?.focus();
      } finally {
        setLoading(false);
      }
    },
    [email, loading, navigate, verified]
  );

  // Auto-submit once when all 6 digits are filled
  const fullCode = digits.join('');
  useEffect(() => {
    if (
      fullCode.length === OTP_LENGTH &&
      /^\d{6}$/.test(fullCode) &&
      lastAutoSubmittedRef.current !== fullCode &&
      !loading &&
      !verified
    ) {
      lastAutoSubmittedRef.current = fullCode;
      submitCode(fullCode);
    }
  }, [fullCode, loading, submitCode, verified]);

  const updateDigit = (index, rawValue) => {
    if (verified) return;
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

    // Handle multi-digit paste or fast typing into a single box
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

    const nextFocus = Math.min(index + chars.length, OTP_LENGTH - 1);
    inputsRef.current[nextFocus]?.focus();
  };

  const handleKeyDown = (index, e) => {
    if (e.key === 'Backspace') {
      if (!digits[index] && index > 0) {
        e.preventDefault();
        setDigits((prev) => {
          const next = [...prev];
          next[index - 1] = '';
          return next;
        });
        lastAutoSubmittedRef.current = '';
        inputsRef.current[index - 1]?.focus();
      }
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
    const focusIndex = Math.min(pasted.length, OTP_LENGTH) - 1;
    inputsRef.current[Math.max(0, focusIndex)]?.focus();
  };

  const handleResend = async () => {
    if (!email || resendIn > 0 || resending || verified) return;
    setResending(true);
    setFormError('');
    setInfoMessage('');
    try {
      const res = await authService.resendOtp(email);
      setDigits(Array(OTP_LENGTH).fill(''));
      lastAutoSubmittedRef.current = '';
      setExpiresIn(res.expires_in_seconds ?? 300);
      setResendIn(res.resend_cooldown_seconds ?? 60);
      if (res.masked_email) setMaskedEmail(res.masked_email);
      setInfoMessage('A new 6-digit verification code has been sent to your email.');
      toast.success('New verification code sent');
      inputsRef.current[0]?.focus();
    } catch (err) {
      setFormError(describeAuthError(err, 'Could not resend verification code.'));
      if (err?.data?.retry_after_seconds) {
        setResendIn(Math.min(err.data.retry_after_seconds, 60));
      }
    } finally {
      setResending(false);
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    submitCode(digits.join(''));
  };

  if (!email) {
    return (
      <div className="otp-empty">
        <p className="auth-note">
          Start by creating your account so we can send a 6-digit verification code to your email.
        </p>
        <Link to="/register" className="auth-submit otp-link-btn">
          Go to registration
        </Link>
      </div>
    );
  }

  return (
    <AnimatePresence mode="wait" initial={false}>
      {verified ? (
        <motion.div
          key="verified"
          className="otp-verified-card"
          initial={{ opacity: 0, scale: 0.96, y: 8 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          transition={{ duration: 0.35, ease: MICRO_EASE }}
          role="status"
          aria-live="polite"
        >
          <div className="otp-verified-icon" aria-hidden="true">
            <CheckCircle2 size={32} />
          </div>
          <h2 className="otp-verified-title">Email Verified</h2>
          <p className="otp-verified-text">
            Your email has been successfully verified. Welcome to Evidence AI!
          </p>
          <p className="auth-note">Redirecting you to sign in…</p>
          <Link
            to="/login"
            state={{ justVerified: true, verifiedEmail: email }}
            className="auth-submit otp-link-btn"
          >
            Continue to sign in
          </Link>
        </motion.div>
      ) : (
        <motion.form
          key="form"
          onSubmit={handleSubmit}
          noValidate
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -6 }}
          transition={{ duration: 0.22, ease: MICRO_EASE }}
        >
          <div className="otp-email-pill" aria-label="Verification code destination">
            <MailCheck size={16} aria-hidden="true" />
            <span>{maskedEmail || email}</span>
          </div>

          <AuthAlert message={formError} />

          {infoMessage && !formError && (
            <div className="auth-success" role="status">
              {infoMessage}
            </div>
          )}

          <div className="otp-group" role="group" aria-label="Six-digit verification code" onPaste={handlePaste}>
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
            Verify Email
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
        </motion.form>
      )}
    </AnimatePresence>
  );
}

