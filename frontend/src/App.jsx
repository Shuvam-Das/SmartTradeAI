import React, { useState, useEffect } from 'react';
import { HashRouter, Routes, Route, NavLink, Navigate } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Toaster } from 'react-hot-toast';
import {
  LayoutDashboard, TrendingUp, Briefcase, Bot, BarChart2,
  Settings, LogOut, Activity, BookOpen, Shield, ShieldCheck,
  Search, Target, LineChart, Menu, X, BookMarked, CheckSquare,
  Sparkles, Wallet, ClipboardCheck,
} from 'lucide-react';

import { useStore } from './store';
import Dashboard from './pages/Dashboard';
import Login from './pages/Login';
import CookieBanner from './components/CookieBanner';
import Footer from './components/Footer';

// Lazy-loaded core trading & AI pages (from AlgoTradingWithZerodha)
const Trading = React.lazy(() => import('./pages/Trading'));
const Portfolio = React.lazy(() => import('./pages/Portfolio'));
const AIAgent = React.lazy(() => import('./pages/AIAgent'));
const Strategies = React.lazy(() => import('./pages/Strategies'));
const Backtest = React.lazy(() => import('./pages/Backtest'));
const Reports = React.lazy(() => import('./pages/Reports'));
const SettingsPage = React.lazy(() => import('./pages/SettingsPage'));
const Screener = React.lazy(() => import('./pages/Screener'));
const Options = React.lazy(() => import('./pages/Options'));
const Analytics = React.lazy(() => import('./pages/Analytics'));
const Journal = React.lazy(() => import('./pages/Journal'));
const ApprovalQueue = React.lazy(() => import('./pages/ApprovalQueue'));

// Lazy-loaded unified QuantPulse & Hybrid Safety pages
const QuantLab = React.lazy(() => import('./pages/QuantLab'));
const CapitalAllocator = React.lazy(() => import('./pages/CapitalAllocator'));
const TradeTicket = React.lazy(() => import('./pages/TradeTicket'));
const SecurityVault = React.lazy(() => import('./pages/SecurityVault'));

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 10000 } },
});

const navSections = [
  {
    title: 'Core Trading',
    items: [
      { to: '/',            icon: LayoutDashboard, label: 'Dashboard' },
      { to: '/trading',     icon: TrendingUp,      label: 'Trading' },
      { to: '/trade-ticket',icon: ClipboardCheck,  label: 'Trade Ticket' },
      { to: '/portfolio',   icon: Briefcase,       label: 'Portfolio' },
      { to: '/allocator',   icon: Wallet,          label: 'Capital Allocator' },
      { to: '/approvals',   icon: CheckSquare,     label: 'Review Queue' },
    ],
  },
  {
    title: 'AI & Quant Research',
    items: [
      { to: '/quant-lab',   icon: Sparkles,        label: 'QuantPulse Lab' },
      { to: '/ai',          icon: Bot,             label: 'AI RAG Agent' },
      { to: '/screener',    icon: Search,          label: 'Screener' },
      { to: '/options',     icon: Target,          label: 'Options & Greeks' },
      { to: '/strategies',  icon: Activity,        label: 'Strategies' },
      { to: '/backtest',    icon: BarChart2,       label: 'Backtest' },
    ],
  },
  {
    title: 'Risk & System',
    items: [
      { to: '/analytics',   icon: LineChart,       label: 'Analytics' },
      { to: '/journal',     icon: BookMarked,      label: 'Journal' },
      { to: '/reports',     icon: BookOpen,        label: 'Reports' },
      { to: '/security',    icon: ShieldCheck,     label: 'Security Vault' },
      { to: '/settings',    icon: Settings,        label: 'Settings' },
    ],
  },
];

function Layout({ children }) {
  const { user, logout, isPaperTrading, isTradingRunning } = useStore();
  const [sidebarOpen, setSidebarOpen] = useState(false);

  return (
    <div className="flex h-screen bg-slate-950 text-white overflow-hidden">
      {/* Mobile overlay */}
      {sidebarOpen && (
        <div className="fixed inset-0 bg-black/60 z-20 lg:hidden" onClick={() => setSidebarOpen(false)} />
      )}
      {/* Mobile hamburger */}
      <button
        className="fixed top-4 left-4 z-30 lg:hidden p-2 bg-slate-800 rounded-lg border border-slate-700"
        onClick={() => setSidebarOpen(o => !o)}
      >
        {sidebarOpen ? <X className="w-4 h-4 text-white" /> : <Menu className="w-4 h-4 text-white" />}
      </button>

      {/* Sidebar */}
      <aside className={`${
        sidebarOpen ? 'translate-x-0' : '-translate-x-full'
      } lg:translate-x-0 fixed lg:static z-20 w-60 h-full flex-shrink-0 border-r border-slate-800 flex flex-col bg-slate-900 transition-transform duration-300`}>
        {/* Brand */}
        <div className="p-5 border-b border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 bg-gradient-to-br from-blue-500 via-indigo-500 to-purple-600 rounded-xl flex items-center justify-center shadow-lg shadow-blue-500/20">
              <Bot className="w-5 h-5 text-white" />
            </div>
            <div>
              <div className="font-bold text-sm text-white tracking-tight">SmartTrade AI</div>
              <div className="text-[11px] text-slate-400">v3.0 Unified Platform</div>
            </div>
          </div>
          {/* Safety & Engine Status Pills */}
          <div className="flex flex-wrap gap-1.5 mt-3">
            <span className={`text-[11px] px-2 py-0.5 rounded-full font-medium ${isPaperTrading ? 'bg-yellow-500/20 text-yellow-400' : 'bg-red-500/20 text-red-400'}`}>
              {isPaperTrading ? 'Paper Mode' : 'Live Mode'}
            </span>
            <span className="text-[11px] px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-400">
              HITL Safe
            </span>
            <span className={`text-[11px] px-2 py-0.5 rounded-full ${isTradingRunning ? 'bg-blue-500/20 text-blue-400' : 'bg-slate-700/40 text-slate-400'}`}>
              {isTradingRunning ? '● Active' : '○ Idle'}
            </span>
          </div>
        </div>

        {/* Navigation Sections */}
        <nav className="flex-1 overflow-y-auto p-3 space-y-4">
          {navSections.map(section => (
            <div key={section.title}>
              <div className="px-3 mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                {section.title}
              </div>
              <div className="space-y-0.5">
                {section.items.map(({ to, icon: Icon, label }) => (
                  <NavLink
                    key={to}
                    to={to}
                    end={to === '/'}
                    onClick={() => setSidebarOpen(false)}
                    className={({ isActive }) =>
                      `flex items-center gap-3 px-3 py-2 rounded-lg text-sm transition-all ${
                        isActive
                          ? 'bg-blue-600/20 text-blue-400 border border-blue-500/30 font-medium'
                          : 'text-slate-400 hover:text-white hover:bg-slate-800/80 border border-transparent'
                      }`
                    }
                  >
                    <Icon className="w-4 h-4 flex-shrink-0" />
                    {label}
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>

        {/* User Footer */}
        <div className="p-3 border-t border-slate-800">
          <div className="flex items-center justify-between">
            <div className="min-w-0">
              <div className="text-sm text-white font-medium truncate">{user?.username || 'User'}</div>
              <div className="text-xs text-slate-500 flex items-center gap-1">
                <Shield className="w-3 h-3" />{user?.role || 'trader'}
              </div>
            </div>
            <button
              onClick={logout}
              className="p-2 text-slate-400 hover:text-white hover:bg-slate-800 rounded-lg transition-all"
              title="Logout"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content + Footer */}
      <div className="flex-1 flex flex-col overflow-hidden">
        <main className="flex-1 overflow-y-auto">
          <div className="p-6 max-w-screen-2xl mx-auto">
            <React.Suspense fallback={
              <div className="flex items-center justify-center h-64">
                <div className="animate-spin h-8 w-8 border-2 border-blue-500 border-t-transparent rounded-full" />
              </div>
            }>
              {children}
            </React.Suspense>
          </div>
        </main>
        <Footer />
      </div>
    </div>
  );
}

function PrivateRoute({ children }) {
  const { token } = useStore();
  return token ? children : <Navigate to="/login" replace />;
}

export default function App() {
  const [showCookieBanner, setShowCookieBanner] = useState(false);

  useEffect(() => {
    if (localStorage.getItem('cookie_consent') === null) {
      setShowCookieBanner(true);
    }
  }, []);

  const handleCookieConsent = (accepted) => {
    localStorage.setItem('cookie_consent', String(accepted));
    setShowCookieBanner(false);
  };

  return (
    <QueryClientProvider client={queryClient}>
      <HashRouter>
        <Toaster
          position="top-right"
          toastOptions={{
            style: { background: '#1e293b', color: '#fff', border: '1px solid #334155' },
            duration: 4000,
          }}
        />
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/*" element={
            <PrivateRoute>
              <Layout>
                <Routes>
                  <Route path="/"             element={<Dashboard />} />
                  <Route path="/trading"      element={<Trading />} />
                  <Route path="/trade-ticket" element={<TradeTicket />} />
                  <Route path="/portfolio"    element={<Portfolio />} />
                  <Route path="/allocator"    element={<CapitalAllocator />} />
                  <Route path="/quant-lab"    element={<QuantLab />} />
                  <Route path="/ai"           element={<AIAgent />} />
                  <Route path="/screener"     element={<Screener />} />
                  <Route path="/options"      element={<Options />} />
                  <Route path="/strategies"   element={<Strategies />} />
                  <Route path="/backtest"     element={<Backtest />} />
                  <Route path="/analytics"    element={<Analytics />} />
                  <Route path="/journal"      element={<Journal />} />
                  <Route path="/approvals"    element={<ApprovalQueue />} />
                  <Route path="/reports"      element={<Reports />} />
                  <Route path="/security"     element={<SecurityVault />} />
                  <Route path="/settings"     element={<SettingsPage />} />
                </Routes>
              </Layout>
            </PrivateRoute>
          } />
        </Routes>
        {showCookieBanner && (
          <CookieBanner
            onAccept={() => handleCookieConsent(true)}
            onDecline={() => handleCookieConsent(false)}
          />
        )}
      </HashRouter>
    </QueryClientProvider>
  );
}
