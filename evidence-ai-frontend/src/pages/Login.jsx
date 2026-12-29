import { useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import toast from 'react-hot-toast';
import { useAuth } from '../context/AuthContext';
import { AuthAlert, AuthCheckbox, AuthField, AuthSubmit } from '../components/auth/AuthFields';
import { describeAuthError, validateLogin } from '../utils/authForm';

export default function Login() {
  const { login, loading } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const formRef = useRef(null);

  const [email, setEmail] = useState(location.state?.verifiedEmail || '');
  const [password, setPassword] = useState('');
  const [rememberMe, setRememberMe] = useState(true);
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [unverifiedEmail, setUnverifiedEmail] = useState('');

  const edit = (setter, field) => (value) => {
    setter(value);
    if (errors[field]) setErrors((prev) => ({ ...prev, [field]: undefined }));
    if (field === 'email' && unverifiedEmail) setUnverifiedEmail('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    const found = validateLogin({ email, password });
    setErrors(found);
    setFormError('');
    setUnverifiedEmail('');
    const first = Object.keys(found)[0];
    if (first) {
      formRef.current?.elements[first]?.focus();
      return;
    }

    try {
      await login(email.trim(), password, { remember: rememberMe });
      toast.success('Signed in');
      navigate('/dashboard');
    } catch (err) {
      if (err?.code === 'EMAIL_NOT_VERIFIED') {
        const targetEmail = err.data?.email || email.trim().toLowerCase();
        setUnverifiedEmail(targetEmail);
        setFormError(err.message || 'Please verify your email address before signing in.');
      } else {
        setFormError(describeAuthError(err, 'Sign in failed. Try again.'));
      }
    }
  };

  return (
    <form ref={formRef} onSubmit={handleSubmit} noValidate>
      {location.state?.justVerified && !formError && (
        <div className="auth-success" role="status">
          Your email has been successfully verified. Welcome to Evidence AI! Sign in to continue.
        </div>
      )}
      <AuthAlert message={formError} />
      {unverifiedEmail && (
        <button
          type="button"
          className="auth-inline-action"
          onClick={() => navigate('/verify-email', { state: { email: unverifiedEmail } })}
        >
          Verify my email address →
        </button>
      )}
      <AuthField
        label="Email address"
        type="email"
        name="email"
        autoComplete="email"
        autoFocus
        value={email}
        onChange={edit(setEmail, 'email')}
        error={errors.email}
      />
      <AuthField
        label="Password"
        type="password"
        name="password"
        autoComplete="current-password"
        value={password}
        onChange={edit(setPassword, 'password')}
        error={errors.password}
      />
      <div className="auth-row-between">
        <AuthCheckbox name="remember" checked={rememberMe} onChange={setRememberMe}>
          Keep me signed in
        </AuthCheckbox>
        <Link to="/forgot-password" className="auth-forgot-link" state={{ email: email.trim() }}>
          Forgot Password?
        </Link>
      </div>
      <AuthSubmit loading={loading} loadingLabel="Signing in…">
        Sign in
      </AuthSubmit>
    </form>
  );
}
