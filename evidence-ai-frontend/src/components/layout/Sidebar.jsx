import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'motion/react';
import {
  LayoutDashboard,
  Search,
  FileText,
  Sparkles,
  History,
  ShieldCheck,
  Download,
  BarChart3,
  Settings,
  ChevronLeft,
  ChevronRight,
  LogOut,
  X,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import Logo from '../common/Logo';

const NAV_GROUPS = [
  {
    label: 'Workspace',
    items: [
      { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { to: '/search', label: 'Global Search', icon: Search },
      { to: '/documents', label: 'Documents', icon: FileText },
    ],
  },
  {
    label: 'Research',
    items: [
      { to: '/assistant', label: 'AI Assistant', icon: Sparkles },
      { to: '/evidence', label: 'Evidence Verification', icon: ShieldCheck },
      { to: '/history', label: 'Chat History', icon: History },
    ],
  },
  {
    label: 'Reports',
    items: [
      { to: '/analytics', label: 'Analytics', icon: BarChart3 },
      { to: '/exports', label: 'Export Center', icon: Download },
    ],
  },
  {
    label: 'Account',
    items: [{ to: '/settings', label: 'Settings', icon: Settings }],
  },
];

export default function Sidebar({
  collapsed = false,
  onToggleCollapse,
  mobileOpen = false,
  onCloseMobile,
}) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  const initials = (user?.name || 'R')
    .split(' ')
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();

  const renderNavContent = (isDrawer = false) => {
    const isMini = collapsed && !isDrawer;
    return (
      <div className="flex flex-col h-full text-ink select-none">
        {/* Brand Header */}
        <div
          className={`h-16 flex items-center border-b border-borderSubtle px-4 ${
            isMini ? 'justify-center' : 'justify-between'
          }`}
        >
          <button
            type="button"
            onClick={() => {
              navigate('/dashboard');
              if (isDrawer) onCloseMobile?.();
            }}
            aria-label="Go to dashboard"
            className="text-left rounded-md"
          >
            <Logo collapsed={isMini} />
          </button>

          {isDrawer && (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close navigation menu"
              className="p-1.5 rounded-lg text-inkMuted hover:text-ink hover:bg-mutedSurface transition-colors"
            >
              <X size={18} />
            </button>
          )}
        </div>

        {/* Grouped Navigation */}
        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
          {NAV_GROUPS.map((group) => (
            <div key={group.label} className="space-y-1">
              {!isMini && (
                <div className="px-2.5 pb-1.5 text-[12px] font-semibold tracking-wide text-inkMuted">
                  {group.label}
                </div>
              )}

              {group.items.map((item) => {
                const Icon = item.icon;
                const isAssistant = item.to === '/assistant';
                const isActive =
                  location.pathname === item.to ||
                  (item.to === '/documents' && location.pathname.startsWith('/documents/'));

                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    onClick={() => {
                      if (isDrawer) onCloseMobile?.();
                    }}
                    title={isMini ? item.label : undefined}
                    className={`relative group flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-sm transition-colors ${
                      isMini ? 'justify-center' : ''
                    } ${
                      isActive
                        ? 'text-ink font-medium'
                        : 'text-inkMuted hover:text-ink hover:bg-mutedSurface/65'
                    } ${
                      isAssistant
                        ? `nav-ai-assistant${isActive ? ' nav-ai-assistant--active' : ''}`
                        : ''
                    }`}
                  >
                    {isActive && (
                      <motion.div
                        layoutId={isDrawer ? 'mobileNavActive' : 'desktopNavActive'}
                        transition={{ type: 'spring', stiffness: 380, damping: 32 }}
                        className={`absolute inset-0 rounded-lg bg-mutedSurface ${
                          isAssistant ? 'nav-ai-active-bg' : ''
                        }`}
                      >
                        <span
                          className={`absolute left-0 top-2 bottom-2 w-[3px] rounded-full bg-brandSolid ${
                            isAssistant ? 'nav-ai-indicator' : ''
                          }`}
                        />
                      </motion.div>
                    )}

                    {isAssistant && (
                      <span aria-hidden="true" className="nav-ai-fx-layer">
                        <span className="nav-ai-sheen" />
                        {!isMini && <span className="nav-ai-micro-sparkle" />}
                      </span>
                    )}

                    <span
                      className={`relative z-10 flex-shrink-0 ${
                        isAssistant
                          ? 'nav-ai-icon-wrap'
                          : isActive
                            ? 'text-brand'
                            : 'text-inkMuted group-hover:text-ink'
                      }`}
                    >
                      <Icon
                        size={17}
                        strokeWidth={isActive ? 2.2 : 1.85}
                        className={isAssistant ? 'nav-ai-sparkle-icon' : undefined}
                      />
                    </span>

                    {!isMini && <span className="relative z-10 truncate">{item.label}</span>}
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>

        {/* Bottom Researcher Bar */}
        <div className="p-3 border-t border-borderSubtle space-y-2">
          <button
            type="button"
            onClick={() => {
              navigate('/settings');
              if (isDrawer) onCloseMobile?.();
            }}
            className={`w-full flex items-center gap-2.5 p-2 rounded-lg hover:bg-mutedSurface transition-colors text-left ${
              isMini ? 'justify-center' : ''
            }`}
          >
            <div className="w-8 h-8 rounded-full bg-brandSolid flex items-center justify-center text-white text-xs font-bold flex-shrink-0">
              {initials}
            </div>
            {!isMini && (
              <div className="flex-1 min-w-0">
                <p className="text-[13px] font-semibold text-ink truncate">
                  {user?.name || 'Researcher'}
                </p>
                <p className="text-[12px] text-inkMuted truncate">
                  {user?.email || 'workspace@evidence.ai'}
                </p>
              </div>
            )}
          </button>

          <div className={`flex items-center gap-1.5 ${isMini ? 'flex-col' : 'justify-between'}`}>
            <button
              type="button"
              onClick={handleLogout}
              title="Sign out"
              className={`flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-[13px] font-medium text-inkMuted hover:text-ink hover:bg-mutedSurface transition-colors ${
                isMini ? 'w-full justify-center' : 'flex-1'
              }`}
            >
              <LogOut size={15} />
              {!isMini && <span>Sign out</span>}
            </button>

            {!isDrawer && (
              <button
                type="button"
                onClick={onToggleCollapse}
                title={isMini ? 'Expand sidebar' : 'Collapse sidebar'}
                aria-label={isMini ? 'Expand sidebar' : 'Collapse sidebar'}
                className="p-1.5 rounded-lg text-inkMuted hover:text-ink hover:bg-mutedSurface border border-borderSubtle transition-colors"
              >
                {isMini ? <ChevronRight size={15} /> : <ChevronLeft size={15} />}
              </button>
            )}
          </div>
        </div>
      </div>
    );
  };

  return (
    <>
      <aside
        className={`hidden lg:flex flex-col flex-shrink-0 h-screen sticky top-0 bg-secondaryBg border border-borderSubtle border-y-0 border-l-0 transition-all duration-200 z-30 ${
          collapsed ? 'w-[76px]' : 'w-[252px]'
        }`}
      >
        {renderNavContent(false)}
      </aside>

      <AnimatePresence>
        {mobileOpen && (
          <div className="fixed inset-0 z-50 lg:hidden flex">
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={onCloseMobile}
              className="fixed inset-0 bg-black/50 backdrop-blur-xs"
            />
            <motion.div
              initial={{ x: '-100%' }}
              animate={{ x: 0 }}
              exit={{ x: '-100%' }}
              transition={{ type: 'spring', stiffness: 320, damping: 32 }}
              className="relative w-72 max-w-[85vw] h-full surface-elevated z-50"
            >
              {renderNavContent(true)}
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </>
  );
}
