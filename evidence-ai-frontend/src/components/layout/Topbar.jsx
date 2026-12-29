import { useState, useRef, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'motion/react';
import {
  Search,
  Sun,
  Moon,
  Menu,
  Settings,
  LogOut,
  ShieldCheck,
  ChevronDown,
  Download,
  Sparkles,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useTheme } from '../../context/ThemeContext';

export default function Topbar({ onOpenMobileMenu }) {
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const navigate = useNavigate();

  const [searchQuery, setSearchQuery] = useState('');
  const [profileOpen, setProfileOpen] = useState(false);
  const profileRef = useRef(null);

  useEffect(() => {
    const handleOutsideClick = (e) => {
      if (profileRef.current && !profileRef.current.contains(e.target)) {
        setProfileOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutsideClick);
    return () => document.removeEventListener('mousedown', handleOutsideClick);
  }, []);

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    const q = searchQuery.trim();
    if (!q) {
      navigate('/search');
      return;
    }
    navigate(`/search?q=${encodeURIComponent(q)}`);
  };

  const initials = (user?.name || 'R')
    .split(' ')
    .map((n) => n[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();

  return (
    <header className="h-16 px-4 sm:px-6 border-b border-borderSubtle bg-secondaryBg/95 backdrop-blur-md sticky top-0 z-20 flex items-center justify-between gap-3">
      {/* Left: Mobile Drawer Trigger + Global Intelligent Search Bar */}
      <div className="flex items-center gap-3 flex-1 max-w-2xl">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="lg:hidden p-2 rounded-lg text-inkMuted hover:text-ink hover:bg-mutedSurface border border-borderSubtle transition-colors"
        >
          <Menu size={18} />
        </button>

        <form onSubmit={handleSearchSubmit} className="relative flex-1">
          <Search
            size={15}
            className="absolute left-3.5 top-1/2 -translate-y-1/2 text-inkMuted pointer-events-none"
          />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search documents, passages and evidence"
            aria-label="Search the workspace"
            className="w-full pl-9 pr-3 sm:pr-20 py-2 text-sm rounded-lg input-field"
          />
          <button
            type="submit"
            className="hidden sm:inline-flex items-center px-2.5 py-1 rounded-md text-[12px] font-semibold bg-surface border border-borderSubtle text-inkSecondary hover:text-ink absolute right-1.5 top-1/2 -translate-y-1/2"
          >
            Search
          </button>
        </form>
      </div>

      {/* Right: Assistant shortcut + Theme Switcher + User Dropdown */}
      <div className="flex items-center gap-2 sm:gap-2.5">
        <button
          type="button"
          onClick={() => navigate('/assistant')}
          className="hidden md:inline-flex items-center gap-1.5 px-3 py-2 rounded-lg btn-secondary text-[13px] font-medium"
        >
          <Sparkles size={15} className="text-brand" />
          <span>Ask the assistant</span>
        </button>

        {/* Theme Switcher */}
        <button
          type="button"
          onClick={toggleTheme}
          aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          className="p-2 rounded-lg btn-secondary flex items-center gap-1.5 text-[13px] font-medium"
        >
          {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
          <span className="hidden xl:inline">{theme === 'dark' ? 'Light' : 'Dark'}</span>
        </button>

        {/* User Profile Menu */}
        <div className="relative" ref={profileRef}>
          <button
            type="button"
            onClick={() => setProfileOpen((p) => !p)}
            aria-label="Account menu"
            aria-expanded={profileOpen}
            className="flex items-center gap-2 pl-1.5 pr-2.5 py-1.5 rounded-lg btn-secondary"
          >
            <div className="w-6 h-6 rounded-full bg-brandSolid flex items-center justify-center text-white text-[11px] font-bold">
              {initials}
            </div>
            <span className="hidden sm:inline text-[13px] font-semibold text-ink max-w-[110px] truncate">
              {user?.name || 'Researcher'}
            </span>
            <ChevronDown
              size={13}
              className={`text-inkMuted transition-transform ${profileOpen ? 'rotate-180' : ''}`}
            />
          </button>

          <AnimatePresence>
            {profileOpen && (
              <motion.div
                initial={{ opacity: 0, y: 6, scale: 0.98 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: 4, scale: 0.98 }}
                transition={{ duration: 0.14 }}
                className="absolute right-0 mt-2 w-56 surface-elevated rounded-xl py-1.5 z-50"
              >
                <div className="px-4 py-2.5 border-b border-borderSubtle">
                  <p className="text-[13px] font-semibold text-ink truncate">
                    {user?.name || 'Researcher'}
                  </p>
                  <p className="text-[12px] text-inkMuted truncate mt-0.5">
                    {user?.email || 'researcher@evidence.ai'}
                  </p>
                </div>

                <div className="py-1">
                  <button
                    type="button"
                    onClick={() => {
                      navigate('/evidence');
                      setProfileOpen(false);
                    }}
                    className="w-full flex items-center gap-2.5 px-4 py-2 text-[13px] font-medium text-inkSecondary hover:bg-mutedSurface hover:text-ink transition-colors"
                  >
                    <ShieldCheck size={14} className="text-inkMuted" />
                    <span>Evidence Verification</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      navigate('/exports');
                      setProfileOpen(false);
                    }}
                    className="w-full flex items-center gap-2.5 px-4 py-2 text-[13px] font-medium text-inkSecondary hover:bg-mutedSurface hover:text-ink transition-colors"
                  >
                    <Download size={14} className="text-inkMuted" />
                    <span>Export Center</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      navigate('/settings');
                      setProfileOpen(false);
                    }}
                    className="w-full flex items-center gap-2.5 px-4 py-2 text-[13px] font-medium text-inkSecondary hover:bg-mutedSurface hover:text-ink transition-colors"
                  >
                    <Settings size={14} className="text-inkMuted" />
                    <span>Settings</span>
                  </button>
                </div>

                <div className="border-t border-borderSubtle pt-1">
                  <button
                    type="button"
                    onClick={async () => {
                      await logout();
                      navigate('/login');
                    }}
                    className="w-full flex items-center gap-2.5 px-4 py-2 text-[13px] font-medium text-inkSecondary hover:bg-mutedSurface hover:text-ink transition-colors"
                  >
                    <LogOut size={14} />
                    <span>Sign out</span>
                  </button>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>
    </header>
  );
}
