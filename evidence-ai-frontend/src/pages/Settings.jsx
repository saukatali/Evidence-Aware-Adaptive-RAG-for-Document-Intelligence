import { useState, useEffect } from 'react';
import {
  User,
  Lock,
  Bell,
  Server,
  Save,
  CheckCircle2,
  Eye,
  EyeOff,
  Key,
  RefreshCw,
  Sun,
  Moon,
  Cpu,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';
import { API_BASE_URL } from '../services/apiBase';
import api from '../services/api';
import toast from 'react-hot-toast';

const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true';

export default function Settings() {
  const { user, updateProfile } = useAuth();
  const { theme, setTheme } = useTheme();
  const [activeTab, setActiveTab] = useState('profile'); // 'profile' | 'appearance' | 'models' | 'notifications'

  const [name, setName] = useState(user?.name || user?.full_name || 'Researcher');
  const [email, setEmail] = useState(user?.email || '');
  const [role, setRole] = useState(user?.role || 'Lead Researcher');

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showCurrentPassword, setShowCurrentPassword] = useState(false);
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [passwordError, setPasswordError] = useState('');
  const [passwordSuccess, setPasswordSuccess] = useState('');
  const [isUpdatingPassword, setIsUpdatingPassword] = useState(false);

  const [emailNotifs, setEmailNotifs] = useState(true);
  const [hallucinationAlerts, setHallucinationAlerts] = useState(true);
  const [indexCompleteAlerts, setIndexCompleteAlerts] = useState(true);

  const [apiBaseUrl, setApiBaseUrl] = useState(API_BASE_URL || window.location.origin);
  const [isTestingApi, setIsTestingApi] = useState(false);
  const [apiStatus, setApiStatus] = useState('checking');
  const [backendMeta, setBackendMeta] = useState(null);

  const checkHealth = async (runLiveProbe = false) => {
    try {
      const res = await api.get('/api/health', {
        params: runLiveProbe ? { live_gemini_probe: true } : {},
      });
      setApiStatus('connected');
      setBackendMeta(res.data?.data || null);
      return res.data?.data || null;
    } catch {
      setApiStatus('disconnected');
      return null;
    }
  };

  useEffect(() => {
    checkHealth(true);
  }, []);

  const handleSaveProfile = (e) => {
    e.preventDefault();
    updateProfile({ name, email, role });
    toast.success('Profile updated');
  };

  const handleChangePassword = async (e) => {
    e.preventDefault();
    setPasswordError('');
    setPasswordSuccess('');

    if (!currentPassword) {
      const msg = 'Please enter your current password.';
      setPasswordError(msg);
      toast.error(msg);
      return;
    }
    if (newPassword.length < 6) {
      const msg = 'New password must be at least 6 characters.';
      setPasswordError(msg);
      toast.error(msg);
      return;
    }
    if (newPassword.length > 128) {
      const msg = 'New password cannot exceed 128 characters.';
      setPasswordError(msg);
      toast.error(msg);
      return;
    }
    if (newPassword === currentPassword) {
      const msg = 'New password must be different from your current password.';
      setPasswordError(msg);
      toast.error(msg);
      return;
    }
    if (newPassword !== confirmPassword) {
      const msg = 'New password and confirm password do not match.';
      setPasswordError(msg);
      toast.error(msg);
      return;
    }

    setIsUpdatingPassword(true);
    try {
      if (!USE_MOCK) {
        const res = await api.post('/api/auth/change-password', {
          old_password: currentPassword,
          new_password: newPassword,
        });
        if (res.data && res.data.success === false) {
          throw new Error(res.data.message || 'Could not update password');
        }
      }
      const successMsg = 'Password updated successfully. Use your new password next time you sign in.';
      setPasswordSuccess(successMsg);
      toast.success('Password updated successfully');
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setShowCurrentPassword(false);
      setShowNewPassword(false);
      setShowConfirmPassword(false);
    } catch (err) {
      const msg =
        err.response?.data?.message ||
        err.response?.data?.detail ||
        err.message ||
        'Could not update password';
      setPasswordError(msg);
      toast.error(msg);
    } finally {
      setIsUpdatingPassword(false);
    }
  };

  const handleTestBackendConnection = async () => {
    setIsTestingApi(true);
    try {
      const data = await checkHealth(true);
      if (data) {
        const gStatus = data?.models?.gemini_api_status || 'Checked';
        toast.success(`FastAPI online • Gemini: ${gStatus}`);
      } else {
        toast.error(`Could not reach FastAPI at ${apiBaseUrl}`);
      }
    } catch {
      setApiStatus('disconnected');
      toast.error(`Could not reach FastAPI at ${apiBaseUrl}`);
    } finally {
      setIsTestingApi(false);
    }
  };

  const initials = (user?.name || name || 'R')
    .split(' ')
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();

  return (
    <div className="space-y-6 max-w-4xl pb-8">
      <div>
        <h1 className="page-title font-content">
          Settings
        </h1>
        <p className="page-intro">
          Your profile and password, the light or dark theme, and the state of the AI services.
        </p>
      </div>

      {/* Horizontal Settings Navigation Tabs */}
      <div className="flex flex-wrap items-center gap-1.5 p-1 surface-muted rounded-xl border border-borderSubtle w-fit">
        {[
          { id: 'profile', label: 'Profile & Security', icon: User },
          { id: 'appearance', label: 'Appearance & Theme', icon: Sun },
          { id: 'models', label: 'Models & Backend', icon: Cpu },
          { id: 'notifications', label: 'Notifications', icon: Bell },
        ].map((t) => {
          const Icon = t.icon;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setActiveTab(t.id)}
              className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold transition-colors ${
                activeTab === t.id ? 'btn-primary' : 'text-inkMuted hover:text-ink'
              }`}
            >
              <Icon size={14} />
              <span>{t.label}</span>
            </button>
          );
        })}
      </div>

      {activeTab === 'profile' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-7 surface-panel rounded-2xl p-6 space-y-5">
            <div className="flex items-center gap-2.5 pb-3 border-b border-borderSubtle">
              <User size={17} className="text-brand" />
              <h2 className="card-title font-content">Profile</h2>
            </div>

            <form onSubmit={handleSaveProfile} className="space-y-4 text-xs">
              <div className="flex items-center gap-4">
                <div className="w-14 h-14 rounded-xl bg-brandSolid flex items-center justify-center text-white text-lg font-sans font-bold flex-shrink-0">
                  {initials}
                </div>
                <div>
                  <p className="font-bold text-ink text-sm">{user?.name || name}</p>
                  <p className="text-inkMuted">{user?.role || role}</p>
                  <span className="inline-block mt-1 px-2.5 py-0.5 bg-emerald-500/12 text-emerald-500 rounded-full font-semibold text-xs">
                    Authenticated Workspace
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="font-semibold text-inkSecondary block mb-1.5">Full Name</label>
                  <input
                    type="text"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    className="w-full px-3.5 py-2 rounded-lg input-field text-xs"
                  />
                </div>
                <div>
                  <label className="font-semibold text-inkSecondary block mb-1.5">
                    Email Address
                  </label>
                  <input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="w-full px-3.5 py-2 rounded-lg input-field text-xs"
                  />
                </div>
                <div className="sm:col-span-2">
                  <label className="font-semibold text-inkSecondary block mb-1.5">
                    Research Role / Lab
                  </label>
                  <input
                    type="text"
                    value={role}
                    onChange={(e) => setRole(e.target.value)}
                    className="w-full px-3.5 py-2 rounded-lg input-field text-xs"
                  />
                </div>
              </div>

              <div className="pt-1 flex justify-end">
                <button
                  type="submit"
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg btn-primary text-xs font-semibold"
                >
                  <Save size={14} />
                  <span>Save Profile</span>
                </button>
              </div>
            </form>
          </div>

          <div className="lg:col-span-5 surface-panel rounded-2xl p-6 space-y-5">
            <div className="flex items-center gap-2.5 pb-3 border-b border-borderSubtle">
              <Lock size={17} className="text-brand" />
              <h2 className="card-title font-content">Update Password</h2>
            </div>

            <form onSubmit={handleChangePassword} noValidate className="space-y-4 text-xs">
              {passwordError && (
                <div
                  role="alert"
                  className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-500 text-xs font-medium"
                >
                  {passwordError}
                </div>
              )}

              {passwordSuccess && (
                <div
                  role="status"
                  className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-600 dark:text-emerald-400 text-xs font-medium flex items-start gap-2"
                >
                  <CheckCircle2 size={14} className="flex-shrink-0 mt-0.5" />
                  <span>{passwordSuccess}</span>
                </div>
              )}

              <div>
                <label className="font-semibold text-inkSecondary block mb-1.5">
                  Current Password
                </label>
                <div className="relative">
                  <input
                    type={showCurrentPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    value={currentPassword}
                    onChange={(e) => {
                      setCurrentPassword(e.target.value);
                      if (passwordError) setPasswordError('');
                      if (passwordSuccess) setPasswordSuccess('');
                    }}
                    placeholder="••••••••"
                    className="w-full pl-3.5 pr-10 py-2 rounded-lg input-field text-xs"
                  />
                  <button
                    type="button"
                    aria-label={showCurrentPassword ? 'Hide current password' : 'Show current password'}
                    onClick={() => setShowCurrentPassword((prev) => !prev)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-inkMuted hover:text-ink"
                  >
                    {showCurrentPassword ? <EyeOff size={14} /> : <Eye size={14} />}
                  </button>
                </div>
              </div>

              <div>
                <label className="font-semibold text-inkSecondary block mb-1.5">New Password</label>
                <div className="relative">
                  <input
                    type={showNewPassword ? 'text' : 'password'}
                    autoComplete="new-password"
                    value={newPassword}
                    onChange={(e) => {
                      setNewPassword(e.target.value);
                      if (passwordError) setPasswordError('');
                      if (passwordSuccess) setPasswordSuccess('');
                    }}
                    placeholder="At least 6 characters"
                    className="w-full pl-3.5 pr-10 py-2 rounded-lg input-field text-xs"
                  />
                  <button
                    type="button"
                    aria-label={showNewPassword ? 'Hide new password' : 'Show new password'}
                    onClick={() => setShowNewPassword((prev) => !prev)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-inkMuted hover:text-ink"
                  >
                    {showNewPassword ? <EyeOff size={14} /> : <Eye size={14} />}
                  </button>
                </div>
              </div>

              <div>
                <label className="font-semibold text-inkSecondary block mb-1.5">
                  Confirm New Password
                </label>
                <div className="relative">
                  <input
                    type={showConfirmPassword ? 'text' : 'password'}
                    autoComplete="new-password"
                    value={confirmPassword}
                    onChange={(e) => {
                      setConfirmPassword(e.target.value);
                      if (passwordError) setPasswordError('');
                      if (passwordSuccess) setPasswordSuccess('');
                    }}
                    placeholder="Repeat password"
                    className="w-full pl-3.5 pr-10 py-2 rounded-lg input-field text-xs"
                  />
                  <button
                    type="button"
                    aria-label={showConfirmPassword ? 'Hide confirm password' : 'Show confirm password'}
                    onClick={() => setShowConfirmPassword((prev) => !prev)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-inkMuted hover:text-ink"
                  >
                    {showConfirmPassword ? <EyeOff size={14} /> : <Eye size={14} />}
                  </button>
                </div>
                {confirmPassword && newPassword !== confirmPassword && (
                  <p className="mt-1 text-[11.5px] text-rose-500">
                    Passwords do not match.
                  </p>
                )}
              </div>

              <button
                type="submit"
                disabled={isUpdatingPassword}
                className="w-full py-2 px-4 rounded-lg btn-secondary text-xs font-semibold flex items-center justify-center gap-1.5 disabled:opacity-50"
              >
                <Key size={13} className="text-brand" />
                <span>{isUpdatingPassword ? 'Updating...' : 'Update Password'}</span>
              </button>
            </form>
          </div>
        </div>
      )}

      {activeTab === 'appearance' && (
        <div className="surface-panel rounded-2xl p-6 space-y-5">
          <div>
            <h2 className="card-title">Theme</h2>
            <p className="text-sm text-inkMuted mt-0.5">
              Applies to the workspace on this device. The homepage and sign-in pages are always dark.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <button
              type="button"
              onClick={() => setTheme('dark')}
              className={`p-5 rounded-xl border text-left transition-colors space-y-2 ${
                theme === 'dark'
                  ? 'border-brand bg-brand/10'
                  : 'surface-muted border-borderSubtle hover:border-borderStrong'
              }`}
            >
              <div className="flex items-center justify-between">
                <Moon size={18} className="text-brand" />
                {theme === 'dark' && (
                  <span className="text-[12px] font-semibold text-brand">Active</span>
                )}
              </div>
              <h3 className="text-sm font-bold text-ink">Dark</h3>
              <p className="text-xs text-inkMuted">
                Charcoal surfaces with ivory text and orange accents.
              </p>
            </button>

            <button
              type="button"
              onClick={() => setTheme('light')}
              className={`p-5 rounded-xl border text-left transition-colors space-y-2 ${
                theme === 'light'
                  ? 'border-brand bg-brand/10'
                  : 'surface-muted border-borderSubtle hover:border-borderStrong'
              }`}
            >
              <div className="flex items-center justify-between">
                <Sun size={18} className="text-brand" />
                {theme === 'light' && (
                  <span className="text-[12px] font-semibold text-brand">Active</span>
                )}
              </div>
              <h3 className="text-sm font-bold text-ink">Light</h3>
              <p className="text-xs text-inkMuted">
                White panels on warm paper, suited to long reading.
              </p>
            </button>
          </div>
        </div>
      )}

      {activeTab === 'models' && (
        <div className="surface-panel rounded-2xl p-6 space-y-5">
          <div className="flex items-center justify-between border-b border-borderSubtle pb-3">
            <div className="flex items-center gap-2.5">
              <Server size={17} className="text-brand" />
              <div>
                <h2 className="card-title">
                  Backend & AI Model Diagnostics
                </h2>
                <p className="text-xs sm:text-sm text-inkMuted mt-0.5">
                  Inspect storage, retrieval engine, and AI model readiness
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={handleTestBackendConnection}
              disabled={isTestingApi}
              className="px-3 py-1.5 rounded-lg btn-secondary text-xs font-semibold flex items-center gap-1.5"
            >
              <RefreshCw size={13} className={isTestingApi ? 'animate-spin' : ''} />
              <span>Test Ping</span>
            </button>
          </div>

          <div className="space-y-3 text-xs">
            <div>
              <label className="font-semibold text-inkSecondary block mb-1">API Base URL</label>
              <input
                type="text"
                value={apiBaseUrl}
                onChange={(e) => setApiBaseUrl(e.target.value)}
                className="w-full px-3.5 py-2 rounded-lg input-field font-mono"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
              <div className="p-3.5 rounded-xl surface-muted space-y-1">
                <span className="text-[12px] text-inkMuted font-semibold block">
                  {backendMeta?.database?.database || 'Database Store'}
                </span>
                <span className="font-semibold text-ink flex items-center gap-1.5">
                  <CheckCircle2
                    size={13}
                    className={apiStatus === 'connected' ? 'text-emerald-500' : 'text-rose-500'}
                  />
                  {apiStatus === 'connected'
                    ? `Connected (${backendMeta?.database?.status || 'online'})`
                    : 'Disconnected'}
                </span>
              </div>

              <div className="p-3.5 rounded-xl surface-muted space-y-1">
                <span className="text-[12px] text-inkMuted font-semibold block">
                  Embedding Contract
                </span>
                <span className="font-mono font-semibold text-brand">
                  {backendMeta?.models?.embedding_model || 'gemini-embedding-001'} (
                  {backendMeta?.models?.embedding_dimension || 768}-d)
                </span>
              </div>

              <div className="sm:col-span-2 p-3.5 rounded-xl surface-muted space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-[12px] text-inkMuted font-semibold block">
                    Platform Capability Status
                  </span>
                  <span className="text-[12px] font-mono text-inkMuted">
                    Active Model: {backendMeta?.models?.gemini_model || 'N/A'}
                  </span>
                </div>

                {Array.isArray(backendMeta?.capabilities) && backendMeta.capabilities.length > 0 ? (
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 text-[12px]">
                    {backendMeta.capabilities.map((cap) => {
                      const statusCls =
                        cap.status === 'Available'
                          ? 'text-emerald-500 border-emerald-500/30 bg-emerald-500/10'
                          : cap.status === 'Error'
                            ? 'text-rose-500 border-rose-500/30 bg-rose-500/10'
                            : 'text-amber-500 border-amber-500/30 bg-amber-500/10';
                      return (
                        <div
                          key={cap.key}
                          className="p-2.5 rounded-lg bg-surface border border-borderSubtle space-y-1"
                        >
                          <div className="flex items-center justify-between gap-1.5">
                            <span className="font-semibold text-ink truncate">{cap.label}</span>
                            <span
                              className={`px-2 py-0.5 rounded border font-mono text-xs font-semibold whitespace-nowrap ${statusCls}`}
                            >
                              {cap.status}
                            </span>
                          </div>
                          {cap.detail && (
                            <p className="text-xs text-inkMuted truncate" title={cap.detail}>
                              {cap.detail}
                            </p>
                          )}
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <p className="text-[12px] text-inkMuted">
                    {apiStatus === 'checking'
                      ? 'Probing backend services and Gemini API permissions...'
                      : 'Backend health metadata unavailable.'}
                  </p>
                )}

                {backendMeta?.ppt_capabilities?.status_note && (
                  <p className="text-[12px] text-inkMuted leading-relaxed pt-1">
                    {backendMeta.ppt_capabilities.status_note}
                  </p>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {activeTab === 'notifications' && (
        <div className="surface-panel rounded-2xl p-6 space-y-4">
          <div className="flex items-center gap-2.5 pb-3 border-b border-borderSubtle">
            <Bell size={17} className="text-brand" />
            <h2 className="card-title">Notification Preferences</h2>
          </div>

          <div className="space-y-3 text-xs">
            {[
              {
                title: 'Contradiction & Unsupported Claim Alerts',
                desc: 'Highlight claims flagged as Conflicting or Unsupported after verification.',
                checked: hallucinationAlerts,
                onChange: setHallucinationAlerts,
              },
              {
                title: 'Automated Ingestion Completion',
                desc: 'Notify when uploaded documents finish classification and passage indexing.',
                checked: indexCompleteAlerts,
                onChange: setIndexCompleteAlerts,
              },
              {
                title: 'Weekly Research Benchmark Digest',
                desc: 'Summary of query coverage, precision, and verification statistics.',
                checked: emailNotifs,
                onChange: setEmailNotifs,
              },
            ].map((pref) => (
              <label
                key={pref.title}
                className="flex items-center justify-between p-3.5 rounded-xl surface-muted cursor-pointer"
              >
                <div>
                  <p className="font-semibold text-ink">{pref.title}</p>
                  <p className="text-[12px] text-inkMuted mt-0.5">{pref.desc}</p>
                </div>
                <input
                  type="checkbox"
                  checked={pref.checked}
                  onChange={(e) => pref.onChange(e.target.checked)}
                  className="w-4 h-4 rounded cursor-pointer"
                />
              </label>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
