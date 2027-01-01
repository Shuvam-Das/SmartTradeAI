import React, { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  AlertCircle, CheckCircle, Newspaper, ExternalLink, AlertTriangle,
  ShieldCheck, ShieldAlert, Cpu, UserCheck, Clock, TrendingUp,
  TrendingDown, DollarSign, Activity, Target, Zap, BarChart2,
} from 'lucide-react';
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, AreaChart, Area } from 'recharts';
import TradingChart from '../components/TradingChart';
import { useStore } from '../store';
import {
  getSystemStatus, getWatchlist, getIntradayPlan,
  getTradingMode, setTradingMode,
} from '../services/api';
import { api } from '../services/api';

/* ── API helpers ─────────────────────────────────────────────────────────── */
const getLiveNews   = (sym) => api.get('/api/ai/live-news', { params: sym ? { symbol: sym, limit: 12 } : { limit: 12 } }).catch(() => ({ data: { articles: [] } }));
const getEarnings   = () => api.get('/api/analytics/earnings', { params: { days_ahead: 5 } }).catch(() => ({ data: { earnings: [] } }));
const getPortfolioSummary = () => api.get('/api/portfolio/summary').catch(() => ({ data: {} }));
const getIndices    = () => api.get('/api/market/indices').catch(() => ({ data: {} }));
const getSignals    = () => api.get('/api/ai/signals').catch(() => ({ data: { signals: [] } }));

/* ── Sub-components ──────────────────────────────────────────────────────── */
const StatCard = ({ label, value, sub, icon: Icon, color = 'blue', trend }) => (
  <div className="bg-slate-800/60 backdrop-blur border border-slate-700 rounded-xl p-5 hover:border-slate-500 transition-all">
    <div className="flex justify-between items-start mb-3">
      <span className="text-slate-400 text-sm">{label}</span>
      <div className={`p-2 rounded-lg bg-${color}-500/10`}>
        <Icon className={`w-4 h-4 text-${color}-400`} />
      </div>
    </div>
    <div className="text-2xl font-bold text-white mb-1">{value}</div>
    {sub && <div className={`text-xs ${trend === 'up' ? 'text-green-400' : trend === 'down' ? 'text-red-400' : 'text-slate-400'}`}>{sub}</div>}
  </div>
);

const SignalBadge = ({ action, confidence }) => {
  const colors = {
    BUY: 'bg-green-500/20 text-green-400 border-green-500/30',
    SELL: 'bg-red-500/20 text-red-400 border-red-500/30',
    HOLD: 'bg-yellow-500/20 text-yellow-400 border-yellow-500/30',
    EXIT: 'bg-orange-500/20 text-orange-400 border-orange-500/30',
  };
  return (
    <span className={`px-2 py-1 rounded-md text-xs font-bold border ${colors[action] || colors.HOLD}`}>
      {action} {confidence ? `${(confidence * 100).toFixed(0)}%` : ''}
    </span>
  );
};

const SentimentBadge = ({ sentiment }) => {
  const map = {
    BULLISH: 'bg-green-500/20 text-green-400 border-green-500/30',
    BEARISH: 'bg-red-500/20 text-red-400 border-red-500/30',
    NEUTRAL: 'bg-slate-600/40 text-slate-400 border-slate-600/30',
  };
  return (
    <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold border ${map[sentiment] || map.NEUTRAL} flex-shrink-0`}>
      {sentiment === 'BULLISH' ? '▲' : sentiment === 'BEARISH' ? '▼' : '●'} {sentiment}
    </span>
  );
};

/* ── Main Dashboard ──────────────────────────────────────────────────────── */
export default function Dashboard() {
  const { systemStatus, isPaperTrading, setSystemStatus } = useStore();
  const [selectedSymbol, setSelectedSymbol] = useState('INFY');
  const [newsSymbol, setNewsSymbol] = useState('');
  const [tradingMode, _setTradingMode] = useState('COLLABORATIVE');
  const [modeLoading, setModeLoading] = useState(false);

  const { data: portfolio } = useQuery({
    queryKey: ['portfolio'],
    queryFn: () => getPortfolioSummary().then(r => r.data),
    refetchInterval: 30000,
  });

  const { data: indices } = useQuery({
    queryKey: ['indices'],
    queryFn: () => getIndices().then(r => r.data),
    refetchInterval: 10000,
  });

  const { data: signals } = useQuery({
    queryKey: ['signals'],
    queryFn: () => getSignals().then(r => r.data?.signals || []),
    refetchInterval: 60000,
  });

  const { data: status, refetch: refetchStatus } = useQuery({
    queryKey: ['status'],
    queryFn: () => getSystemStatus().then(r => r.data),
    refetchInterval: 5000,
  });

  const { data: modeData } = useQuery({
    queryKey: ['trading_mode'],
    queryFn: () => getTradingMode().then(r => r.data),
  });

  useEffect(() => { if (modeData?.mode) _setTradingMode(modeData.mode); }, [modeData]);
  useEffect(() => { if (status) setSystemStatus(status); }, [status]);

  const toggleMode = async () => {
    setModeLoading(true);
    const newMode = tradingMode === 'AUTONOMOUS' ? 'COLLABORATIVE' : 'AUTONOMOUS';
    try {
      await setTradingMode(newMode);
      _setTradingMode(newMode);
      refetchStatus();
    } finally {
      setModeLoading(false);
    }
  };

  const fmtINR = v => `₹${(v || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
  const fmtPct = v => `${v >= 0 ? '+' : ''}${(v || 0).toFixed(2)}%`;

  const nifty    = indices?.['NSE:NIFTY 50'] || {};
  const bankNifty = indices?.['NSE:NIFTY BANK'] || {};
  const vix      = indices?.['NSE:INDIA VIX'] || {};

  const cooldowns = status?.symbol_cooldowns || {};
  const hasCooldowns = Object.keys(cooldowns).length > 0;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between flex-wrap gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Trading Dashboard</h1>
          <p className="text-slate-400 text-sm mt-1">
            {status?.is_market_open ? '🟢 Market Open' : '🔴 Market Closed'} •
            {isPaperTrading ? ' 📄 Paper Trading' : ' 💰 Live Trading'} •
            {status?.is_running ? ' 🤖 Agent Active' : ' ⏸️ Agent Paused'}
            {status?.consecutive_failures > 0 && (
              <span className="ml-2 text-yellow-400">• ⚠️ {status.consecutive_failures} consecutive failures</span>
            )}
          </p>
        </div>
        <div className="flex gap-4 items-center flex-wrap">
          {/* Mode Toggle */}
          <div className={`flex items-center gap-3 p-1.5 rounded-2xl border backdrop-blur-md transition-all ${
            tradingMode === 'AUTONOMOUS'
              ? 'bg-green-500/10 border-green-500/30'
              : 'bg-blue-500/10 border-blue-500/30'
          }`}>
            <button
              onClick={toggleMode}
              disabled={modeLoading}
              className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-bold transition-all shadow-lg ${
                tradingMode === 'AUTONOMOUS'
                  ? 'bg-green-600 text-white shadow-green-500/20'
                  : 'bg-blue-600 text-white shadow-blue-500/20'
              }`}
            >
              {modeLoading
                ? <div className="w-4 h-4 border-2 border-white/40 border-t-white rounded-full animate-spin" />
                : (tradingMode === 'AUTONOMOUS' ? <Cpu className="w-4 h-4" /> : <UserCheck className="w-4 h-4" />)
              }
              {tradingMode === 'AUTONOMOUS' ? 'AI PILOT' : 'CO-PILOT'}
            </button>
            <div className="flex flex-col pr-3">
              <span className={`text-[10px] uppercase font-bold tracking-wider ${
                tradingMode === 'AUTONOMOUS' ? 'text-green-400' : 'text-blue-400'
              }`}>Trading Mode</span>
              <span className="text-white text-xs font-medium">
                {tradingMode === 'AUTONOMOUS' ? 'Autonomous Execution' : 'Manual Approval'}
              </span>
            </div>
          </div>

          {/* Index Pills */}
          <div className="hidden md:flex gap-3">
            {[
              { name: 'NIFTY', data: nifty },
              { name: 'BANKNIFTY', data: bankNifty },
              { name: 'VIX', data: vix },
            ].map(({ name, data }) => (
              <div key={name} className="bg-slate-800 rounded-lg px-3 py-2 border border-slate-700">
                <div className="text-slate-400 text-xs">{name}</div>
                <div className="text-white font-bold text-sm">{data.last_price?.toLocaleString() || '--'}</div>
                <div className={`text-xs ${(data.change || 0) >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                  {fmtPct(data.change || 0)}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Symbol Cooldown Warning Panel */}
      {hasCooldowns && (
        <div className="bg-orange-500/10 border border-orange-500/30 rounded-xl p-4">
          <div className="flex items-center gap-2 mb-3">
            <Clock className="w-4 h-4 text-orange-400" />
            <span className="text-orange-300 font-semibold text-sm">
              Symbol Cooldown Active — Re-entry blocked after Stop-Loss
            </span>
          </div>
          <div className="flex flex-wrap gap-2">
            {Object.entries(cooldowns).map(([sym, mins]) => (
              <div key={sym}
                className="flex items-center gap-2 bg-orange-500/10 border border-orange-500/20 rounded-lg px-3 py-1.5"
              >
                <span className="text-white font-mono font-bold text-sm">{sym}</span>
                <span className="text-orange-300 text-xs font-medium">{mins}m remaining</span>
                <div
                  className="w-16 h-1.5 rounded-full bg-slate-700 overflow-hidden"
                  title={`${mins} of 30 minutes remaining`}
                >
                  <div
                    className="h-full rounded-full bg-orange-400 transition-all duration-1000"
                    style={{ width: `${Math.min(100, (mins / 30) * 100)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
          <p className="text-slate-500 text-xs mt-2">
            🛡️ These symbols will be unblocked automatically. This prevents double-loss on same position.
          </p>
        </div>
      )}

      {/* Portfolio Stats */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Total Portfolio Value"
          value={fmtINR(portfolio?.total_value)}
          sub="Available cash + invested"
          icon={DollarSign}
          color="blue"
        />
        <StatCard
          label="Unrealized P&L"
          value={fmtINR(portfolio?.unrealized_pnl)}
          sub={portfolio?.unrealized_pnl >= 0 ? '▲ Today' : '▼ Today'}
          icon={portfolio?.unrealized_pnl >= 0 ? TrendingUp : TrendingDown}
          color={portfolio?.unrealized_pnl >= 0 ? 'green' : 'red'}
          trend={portfolio?.unrealized_pnl >= 0 ? 'up' : 'down'}
        />
        <StatCard
          label="Open Positions"
          value={portfolio?.positions_count || 0}
          sub={`${portfolio?.holdings_count || 0} holdings`}
          icon={Activity}
          color="purple"
        />
        <StatCard
          label="Cash Available"
          value={fmtINR(portfolio?.cash)}
          sub="Deployable capital"
          icon={Target}
          color="emerald"
        />
      </div>

      {/* Chart + AI Signals */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <div className="xl:col-span-2 bg-slate-800/60 backdrop-blur border border-slate-700 rounded-xl p-4">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-white font-semibold">Price Chart</h2>
            <select
              value={selectedSymbol}
              onChange={e => setSelectedSymbol(e.target.value)}
              className="bg-slate-700 text-white text-sm px-3 py-1.5 rounded-lg border border-slate-600"
            >
              {['INFY', 'RELIANCE', 'TCS', 'HDFCBANK', 'ICICIBANK', 'SBIN', 'WIPRO', 'LT'].map(s => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </div>
          <TradingChart symbol={selectedSymbol} exchange="NSE" height={340} />
        </div>

        <div className="bg-slate-800/60 backdrop-blur border border-slate-700 rounded-xl p-4">
          <div className="flex items-center gap-2 mb-4">
            <Zap className="w-4 h-4 text-yellow-400" />
            <h2 className="text-white font-semibold">AI Signals</h2>
          </div>
          <div className="space-y-3 max-h-80 overflow-y-auto scrollbar-thin">
            {(signals || []).slice(0, 10).map((sig, i) => (
              <div key={i} className="flex items-start justify-between gap-2 p-3 bg-slate-900/60 rounded-lg border border-slate-700/50">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-white font-medium text-sm">{sig.symbol}</span>
                    <SignalBadge action={sig.action} confidence={sig.confidence} />
                  </div>
                  <p className="text-slate-400 text-xs mt-1 truncate">{sig.reasoning?.slice(0, 80)}</p>
                </div>
                {sig.is_executed
                  ? <CheckCircle className="w-4 h-4 text-green-400 flex-shrink-0 mt-0.5" />
                  : <AlertCircle className="w-4 h-4 text-yellow-400 flex-shrink-0 mt-0.5" />
                }
              </div>
            ))}
            {(!signals || signals.length === 0) && (
              <div className="text-slate-500 text-sm text-center py-8">
                No signals yet — click "Scan Watchlist" in the AI tab.
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Activity log */}
      {status?.recent_logs?.length > 0 && (
        <div className="bg-slate-800/60 backdrop-blur border border-slate-700 rounded-xl p-4">
          <h2 className="text-white font-semibold mb-3">System Activity</h2>
          <div className="space-y-1 max-h-36 overflow-y-auto">
            {(status.recent_logs || []).slice(-8).reverse().map((log, i) => (
              <div key={i} className="text-slate-400 text-xs font-mono">{log}</div>
            ))}
          </div>
        </div>
      )}

      {/* Live News + Earnings */}
      <LiveNewsFeed />
    </div>
  );
}

/* ── Live News Feed Component ────────────────────────────────────────────── */
function LiveNewsFeed() {
  const [filterSymbol, setFilterSymbol] = useState('');
  const [activeFilter, setActiveFilter] = useState('');

  const { data: newsData, isLoading, refetch } = useQuery({
    queryKey: ['live_news', activeFilter],
    queryFn: () => getLiveNews(activeFilter || null).then(r => r.data),
    refetchInterval: 300000, // 5 min
    staleTime: 120000,
  });

  const { data: earningsData } = useQuery({
    queryKey: ['dashboard_earnings'],
    queryFn: () => getEarnings().then(r => r.data),
    staleTime: 3600000, // 1 hour
  });

  const articles = newsData?.articles || [];
  const earnings = earningsData?.earnings || [];

  const handleFilter = () => {
    setActiveFilter(filterSymbol.trim().toUpperCase());
  };

  return (
    <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
      {/* Live News Feed */}
      <div className="xl:col-span-2 bg-slate-800/60 backdrop-blur border border-slate-700 rounded-xl p-4">
        <div className="flex items-center justify-between mb-4 flex-wrap gap-2">
          <div className="flex items-center gap-2">
            <Newspaper className="w-4 h-4 text-blue-400" />
            <h2 className="text-white font-semibold">Live Market News</h2>
            {newsData?.source && (
              <span className="text-xs text-slate-500 bg-slate-700 px-2 py-0.5 rounded-full">
                via {newsData.source}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={filterSymbol}
              onChange={e => setFilterSymbol(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && handleFilter()}
              placeholder="Filter: INFY, TCS..."
              className="bg-slate-700 text-white text-xs px-3 py-1.5 rounded-lg border border-slate-600 w-32 focus:outline-none focus:border-blue-500"
            />
            <button
              onClick={handleFilter}
              className="text-xs bg-blue-600 hover:bg-blue-500 text-white px-3 py-1.5 rounded-lg transition-colors"
            >
              Filter
            </button>
            {activeFilter && (
              <button
                onClick={() => { setActiveFilter(''); setFilterSymbol(''); }}
                className="text-xs text-slate-400 hover:text-white px-2 py-1.5"
              >
                ✕ Clear
              </button>
            )}
            <button
              onClick={() => refetch()}
              className="text-xs text-slate-400 hover:text-white px-2 py-1.5 transition-colors"
              title="Refresh news"
            >
              ↻
            </button>
          </div>
        </div>

        {isLoading ? (
          <div className="flex items-center justify-center py-12">
            <div className="w-6 h-6 border-2 border-blue-500/30 border-t-blue-500 rounded-full animate-spin" />
          </div>
        ) : articles.length === 0 ? (
          <div className="text-center py-10">
            <Newspaper className="w-8 h-8 text-slate-600 mx-auto mb-2" />
            <p className="text-slate-500 text-sm">No articles found</p>
            <p className="text-slate-600 text-xs mt-1">
              Set <code className="bg-slate-700 px-1 rounded">NEWS_API_KEY</code> in .env for best results
            </p>
          </div>
        ) : (
          <div className="space-y-3 max-h-96 overflow-y-auto scrollbar-thin pr-1">
            {articles.slice(0, 12).map((a, i) => (
              <div
                key={i}
                className="flex items-start gap-3 p-3 bg-slate-900/60 rounded-lg border border-slate-700/50 hover:border-slate-600 transition-all group"
              >
                <div className="flex-1 min-w-0">
                  <div className="flex items-start gap-2 mb-1">
                    <a
                      href={a.url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-white text-sm font-medium hover:text-blue-400 transition-colors line-clamp-2 flex-1"
                    >
                      {a.title}
                    </a>
                    <SentimentBadge sentiment={a.sentiment} />
                  </div>
                  <div className="flex items-center gap-2 mt-1">
                    <span className="text-slate-500 text-xs">{a.source}</span>
                    {a.publishedAt && (
                      <span className="text-slate-600 text-xs">
                        {new Date(a.publishedAt).toLocaleString('en-IN', {
                          hour: '2-digit', minute: '2-digit', day: 'numeric', month: 'short'
                        })}
                      </span>
                    )}
                  </div>
                  {a.description && (
                    <p className="text-slate-500 text-xs mt-1 line-clamp-1">{a.description}</p>
                  )}
                </div>
                {a.url && (
                  <a
                    href={a.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-slate-600 hover:text-blue-400 transition-colors flex-shrink-0 opacity-0 group-hover:opacity-100"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                  </a>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Earnings Warning */}
      <div className="bg-slate-800/60 backdrop-blur border border-slate-700 rounded-xl p-4">
        <div className="flex items-center gap-2 mb-4">
          <AlertTriangle className="w-4 h-4 text-yellow-400" />
          <h2 className="text-white font-semibold">Upcoming Earnings</h2>
        </div>
        {earnings.length === 0 ? (
          <p className="text-slate-500 text-sm text-center py-6">
            No earnings alerts in next 5 days
          </p>
        ) : (
          <div className="space-y-2">
            {earnings.map((e, i) => (
              <div key={i} className="flex items-center justify-between p-3 bg-yellow-500/5 border border-yellow-500/20 rounded-lg">
                <div>
                  <span className="text-white font-mono font-bold">{e.symbol}</span>
                  <p className="text-slate-400 text-xs mt-0.5">Results on {e.earnings_date}</p>
                </div>
                <span className={`text-xs font-bold px-2 py-1 rounded-full ${
                  e.days_away <= 1 ? 'bg-red-500/20 text-red-400' :
                  e.days_away <= 3 ? 'bg-yellow-500/20 text-yellow-400' :
                  'bg-slate-600/20 text-slate-400'
                }`}>
                  {e.days_away}d
                </span>
              </div>
            ))}
            <p className="text-slate-600 text-xs mt-2">
              ⚠️ Agent avoids new positions in these symbols before results
            </p>
          </div>
        )}

        {/* Sentiment Distribution (if news loaded) */}
        <div className="mt-6 pt-4 border-t border-slate-700">
          <h3 className="text-slate-400 text-xs font-semibold uppercase tracking-wider mb-3">
            News Sentiment
          </h3>
          <SentimentSummaryWidget />
        </div>
      </div>
    </div>
  );
}

function SentimentSummaryWidget() {
  const { data: newsData } = useQuery({
    queryKey: ['live_news', ''],
    queryFn: () => getLiveNews(null).then(r => r.data),
    staleTime: 120000,
  });
  const articles = newsData?.articles || [];
  const bull = articles.filter(a => a.sentiment === 'BULLISH').length;
  const bear = articles.filter(a => a.sentiment === 'BEARISH').length;
  const neutral = articles.filter(a => a.sentiment === 'NEUTRAL').length;
  const total = articles.length || 1;

  if (!articles.length) return (
    <p className="text-slate-600 text-xs">Load news to see sentiment</p>
  );

  return (
    <div className="space-y-2">
      {[
        { label: 'Bullish', count: bull, color: 'bg-green-500', pct: (bull / total * 100) },
        { label: 'Bearish', count: bear, color: 'bg-red-500', pct: (bear / total * 100) },
        { label: 'Neutral', count: neutral, color: 'bg-slate-500', pct: (neutral / total * 100) },
      ].map(({ label, count, color, pct }) => (
        <div key={label} className="flex items-center gap-2">
          <span className="text-slate-400 text-xs w-14">{label}</span>
          <div className="flex-1 h-2 bg-slate-700 rounded-full overflow-hidden">
            <div
              className={`h-full rounded-full ${color} transition-all duration-500`}
              style={{ width: `${pct}%` }}
            />
          </div>
          <span className="text-slate-500 text-xs w-6 text-right">{count}</span>
        </div>
      ))}
      <p className="text-slate-600 text-xs mt-1">Based on {total} recent articles</p>
    </div>
  );
}
