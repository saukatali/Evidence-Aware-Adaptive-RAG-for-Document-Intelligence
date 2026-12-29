const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function emailError(email) {
  if (!email.trim()) return 'Enter your email address.';
  if (!EMAIL_PATTERN.test(email.trim())) return 'Enter a full email address, like name@example.com.';
  return null;
}

const withoutEmpty = (errors) =>
  Object.fromEntries(Object.entries(errors).filter(([, message]) => message));

export function validateLogin({ email, password }) {
  return withoutEmpty({
    email: emailError(email),
    password: password.trim() ? null : 'Enter your password.',
  });
}

/** Mirrors the backend's rules: name of 2 to 100 characters, password of 6 to 128. */
export function validateRegistration({ name, email, password, confirmPassword, agreeTerms }) {
  const cleanName = name.trim();
  return withoutEmpty({
    name:
      cleanName.length < 2
        ? 'Enter your full name.'
        : cleanName.length > 100
          ? 'Use 100 characters or fewer.'
          : null,
    email: emailError(email),
    password: !password.trim()
      ? 'Choose a password.'
      : password.length < 6
        ? 'Use at least 6 characters.'
        : password.length > 128
          ? 'Use 128 characters or fewer.'
          : null,
    confirmPassword: confirmPassword !== password ? 'The passwords don’t match.' : null,
    agreeTerms: agreeTerms ? null : 'Accept the terms to create an account.',
  });
}

export function validateEmailOnly(email) {
  return withoutEmpty({ email: emailError(email || '') });
}

export function getPasswordStrength(password) {
  const value = password || '';
  if (!value) return { score: 0, label: '', tone: 'none' };
  let score = 0;
  if (value.length >= 6) score += 1;
  if (value.length >= 10) score += 1;
  if (/[A-Z]/.test(value) && /[a-z]/.test(value)) score += 1;
  if (/\d/.test(value)) score += 1;
  if (/[^A-Za-z0-9]/.test(value)) score += 1;

  if (score <= 1) return { score: 1, label: 'Weak', tone: 'weak' };
  if (score === 2) return { score: 2, label: 'Fair', tone: 'fair' };
  if (score === 3 || score === 4) return { score: 3, label: 'Good', tone: 'good' };
  return { score: 4, label: 'Strong', tone: 'strong' };
}

export function validatePasswordReset({ newPassword, confirmPassword }) {
  const strength = getPasswordStrength(newPassword);
  return withoutEmpty({
    newPassword: !newPassword.trim()
      ? 'Enter a new password.'
      : newPassword.length < 6
        ? 'Use at least 6 characters.'
        : newPassword.length > 128
          ? 'Use 128 characters or fewer.'
          : strength.score <= 1 && newPassword.length < 8
            ? 'Choose a stronger password (mix letters and numbers).'
            : null,
    confirmPassword: confirmPassword !== newPassword ? 'The passwords don’t match.' : null,
  });
}

/** Turns a transport failure into something the person can act on; backend messages pass through. */
export function describeAuthError(err, fallback) {
  const message = err?.message || '';
  if (/network error|timeout|status code 5\d\d|status code 404/i.test(message)) {
    return 'Can’t reach the EvidenceAI server. Check that the backend is running, then try again.';
  }
  return message || fallback;
}
