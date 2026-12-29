import { useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import toast from 'react-hot-toast';
import { authService } from '../services/authService';
import { AuthAlert, AuthField, AuthSubmit } from '../components/auth/AuthFields';
import { describeAuthError, validateEmailOnly } from '../utils/authForm';

export default function ForgotPassword() {
  const location = useLocation();
  const navigate = useNavigate();
  const formRef = useRef(null);

  const [email, setEmail] = useState(location.state?.email || '');
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    const found = validateEmailOnly(email);
    setErrors(found);
    setFormError('');
    if (found.email) {
      formRef.current?.elements.email?.focus();
      return;
    }

    const emailClean = email.trim().toLowerCase();
    setLoading(true);
    try {
      const res = await authService.requestPasswordReset(emailClean);
      toast.success('If an account exists, a reset code has been sent.');
      navigate('/forgot-password/verify', {
        state: {
          email: emailClean,
          maskedEmail: res.masked_email || emailClean,
          expiresInSeconds: res.expires_in_seconds ?? 300,
          resendCooldownSeconds: res.resend_cooldown_seconds ?? 60,
          infoMessage: res.message,
        },
      });
    } catch (err) {
      setFormError(describeAuthError(err, 'Could not send reset code. Please try again.'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <form ref={formRef} onSubmit={handleSubmit} noValidate>
      <AuthAlert message={formError} />
      <AuthField
        label="Email address"
        type="email"
        name="email"
        autoComplete="email"
        autoFocus
        value={email}
        onChange={(value) => {
          setEmail(value);
          if (errors.email) setErrors({});
        }}
        error={errors.email}
      />
      <AuthSubmit loading={loading} loadingLabel="Sending code…">
        Send verification code
      </AuthSubmit>
    </form>
  );
}

