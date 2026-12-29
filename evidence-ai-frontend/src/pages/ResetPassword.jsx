import { useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { motion } from 'motion/react';
import { CheckCircle2 } from 'lucide-react';
import toast from 'react-hot-toast';
import { authService } from '../services/authService';
import { AuthAlert, AuthField, AuthSubmit } from '../components/auth/AuthFields';
import { describeAuthError, getPasswordStrength, validatePasswordReset } from '../utils/authForm';

const MICRO_EASE = [0.22, 1, 0.36, 1];

export default function ResetPassword() {
  const location = useLocation();
  const state = location.state || {};
  const resetToken = state.resetToken || '';
  const email = state.email || '';

  const formRef = useRef(null);
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [loading, setLoading] = useState(false);
  const [done, setDone] = useState(false);

  const strength = getPasswordStrength(newPassword);

  if (!resetToken) {
    return (
      <div className="otp-empty">
        <p className="auth-note">
          Your password reset session is missing or expired. Please request a new verification code.
        </p>
        <Link to="/forgot-password" className="auth-submit otp-link-btn">
          Request reset code
        </Link>
      </div>
    );
  }

  if (done) {
    return (
      <motion.div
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
        <h2 className="otp-verified-title">Password Updated</h2>
        <p className="otp-verified-text">
          Your password has been successfully reset!
        </p>
        <p className="auth-note">All previous sessions have been signed out for your security.</p>
        <Link
          to="/login"
          state={{ verifiedEmail: email }}
          className="auth-submit otp-link-btn"
        >
          Return to Sign In
        </Link>
      </motion.div>
    );
  }

  const handleSubmit = async (e) => {
    e.preventDefault();
    const found = validatePasswordReset({ newPassword, confirmPassword });
    setErrors(found);
    setFormError('');
    const first = Object.keys(found)[0];
    if (first) {
      formRef.current?.elements[first]?.focus();
      return;
    }

    setLoading(true);
    try {
      await authService.resetPassword(resetToken, newPassword, confirmPassword);
      setDone(true);
      toast.success('Your password has been successfully reset!');
    } catch (err) {
      setFormError(describeAuthError(err, 'Could not reset password. Please try again.'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <form ref={formRef} onSubmit={handleSubmit} noValidate>
      <AuthAlert message={formError} />

      <AuthField
        label="New password"
        type="password"
        name="newPassword"
        autoComplete="new-password"
        autoFocus
        hint="Use at least 6 characters; mixing upper/lowercase letters, numbers & symbols is strongest."
        value={newPassword}
        onChange={(value) => {
          setNewPassword(value);
          if (errors.newPassword) setErrors((prev) => ({ ...prev, newPassword: undefined }));
        }}
        error={errors.newPassword}
      />

      {newPassword && (
        <div className="pw-strength" aria-live="polite">
          <div className="pw-strength-bars" aria-hidden="true">
            {[1, 2, 3, 4].map((level) => (
              <span
                key={level}
                className={`pw-strength-bar ${strength.score >= level ? `is-${strength.tone}` : ''}`}
              />
            ))}
          </div>
          <span className={`pw-strength-label is-${strength.tone}`}>
            Strength: {strength.label}
          </span>
        </div>
      )}

      <AuthField
        label="Confirm new password"
        type="password"
        name="confirmPassword"
        autoComplete="new-password"
        value={confirmPassword}
        onChange={(value) => {
          setConfirmPassword(value);
          if (errors.confirmPassword) setErrors((prev) => ({ ...prev, confirmPassword: undefined }));
        }}
        error={errors.confirmPassword}
      />

      <AuthSubmit loading={loading} loadingLabel="Resetting password…">
        Reset Password
      </AuthSubmit>
    </form>
  );
}

