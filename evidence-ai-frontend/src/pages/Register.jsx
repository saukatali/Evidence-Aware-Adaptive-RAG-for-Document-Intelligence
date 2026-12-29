import { useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import toast from 'react-hot-toast';
import { useAuth } from '../context/AuthContext';
import { AuthAlert, AuthCheckbox, AuthField, AuthSubmit } from '../components/auth/AuthFields';
import { describeAuthError, validateRegistration } from '../utils/authForm';

const EMPTY_FORM = { name: '', email: '', password: '', confirmPassword: '', agreeTerms: false };

export default function Register() {
  const { register, loading } = useAuth();
  const navigate = useNavigate();
  const formRef = useRef(null);

  const [form, setForm] = useState(EMPTY_FORM);
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');

  const bind = (field) => ({
    value: form[field],
    error: errors[field],
    onChange: (value) => {
      setForm((prev) => ({ ...prev, [field]: value }));
      if (errors[field]) setErrors((prev) => ({ ...prev, [field]: undefined }));
    },
  });

  const handleSubmit = async (e) => {
    e.preventDefault();
    const found = validateRegistration(form);
    setErrors(found);
    setFormError('');
    const first = Object.keys(found)[0];
    if (first) {
      formRef.current?.elements[first]?.focus();
      return;
    }

    try {
      const emailClean = form.email.trim().toLowerCase();
      const res = await register(form.name.trim(), emailClean, form.password);
      toast.success("Verification code sent to your email.");
      navigate('/verify-email', {
        state: {
          email: res.email || emailClean,
          maskedEmail: res.masked_email || emailClean,
          expiresInSeconds: res.expires_in_seconds ?? 300,
          resendCooldownSeconds: res.resend_cooldown_seconds ?? 60,
        },
      });
    } catch (err) {
      setFormError(describeAuthError(err, 'Registration failed. Try again.'));
    }
  };

  const terms = bind('agreeTerms');

  return (
    <form ref={formRef} onSubmit={handleSubmit} noValidate>
      <AuthAlert message={formError} />
      <AuthField label="Full name" name="name" autoComplete="name" autoFocus {...bind('name')} />
      <AuthField label="Email address" type="email" name="email" autoComplete="email" {...bind('email')} />
      <div className="auth-pair">
        <AuthField
          label="Password"
          type="password"
          name="password"
          autoComplete="new-password"
          hint="At least 6 characters."
          {...bind('password')}
        />
        <AuthField
          label="Confirm password"
          type="password"
          name="confirmPassword"
          autoComplete="new-password"
          {...bind('confirmPassword')}
        />
      </div>
      <AuthCheckbox name="agreeTerms" checked={terms.value} onChange={terms.onChange} error={terms.error}>
        I agree to the workspace terms and private document isolation policy.
      </AuthCheckbox>
      <AuthSubmit loading={loading} loadingLabel="Creating account…">
        Create account
      </AuthSubmit>
    </form>
  );
}
