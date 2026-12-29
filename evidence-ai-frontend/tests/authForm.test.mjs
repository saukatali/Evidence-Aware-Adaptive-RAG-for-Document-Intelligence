import test from 'node:test';
import assert from 'node:assert/strict';
import { describeAuthError, validateLogin, validateRegistration } from '../src/utils/authForm.js';

const valid = {
  name: 'Ada Lovelace',
  email: 'ada@example.com',
  password: 'secret-1',
  confirmPassword: 'secret-1',
  agreeTerms: true,
};

test('validateLogin asks for a well-formed email and a password', () => {
  assert.deepEqual(Object.keys(validateLogin({ email: '', password: '' })), ['email', 'password']);
  assert.deepEqual(Object.keys(validateLogin({ email: 'ada@', password: 'x' })), ['email']);
  assert.deepEqual(validateLogin({ email: 'ada@example.com', password: 'x' }), {});
});

test('validateRegistration keeps the original rules and the backend limits', () => {
  assert.deepEqual(validateRegistration(valid), {});
  assert.ok(validateRegistration({ ...valid, name: 'A' }).name);
  assert.ok(validateRegistration({ ...valid, password: '12345', confirmPassword: '12345' }).password);
  assert.ok(validateRegistration({ ...valid, confirmPassword: 'other' }).confirmPassword);
  assert.ok(validateRegistration({ ...valid, agreeTerms: false }).agreeTerms);
});

test('describeAuthError explains transport failures and passes backend messages through', () => {
  assert.match(describeAuthError(new Error('Network Error'), 'x'), /backend is running/);
  assert.equal(describeAuthError(new Error('Invalid email or password'), 'x'), 'Invalid email or password');
});
