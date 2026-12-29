import { Suspense, useEffect, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import Sidebar from './Sidebar';
import Topbar from './Topbar';
import PageTransition from '../motion/PageTransition';
import LoadingSpinner from '../common/LoadingSpinner';

export default function AppLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();

  useEffect(() => {
    // Clears the black first-paint colour that index.html sets for the homepage and sign-in pages
    document.documentElement.style.backgroundColor = '';
  }, []);

  return (
    <div className="min-h-screen flex bg-canvas text-ink">
      <Sidebar
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((prev) => !prev)}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div className="flex-1 flex flex-col min-w-0 min-h-screen">
        <Topbar onOpenMobileMenu={() => setMobileOpen(true)} />

        <main className="flex-1 px-4 sm:px-6 lg:px-8 py-5 sm:py-6">
          <div className="max-w-[1440px] mx-auto h-full">
            <PageTransition key={location.pathname} className="h-full">
              <Suspense fallback={<LoadingSpinner />}>
                <Outlet />
              </Suspense>
            </PageTransition>
          </div>
        </main>
      </div>
    </div>
  );
}
