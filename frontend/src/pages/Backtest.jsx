import React, { useState, useMemo } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import {
  BarChart2, Play, TrendingUp, Clock, Brain, AlertCircle,
  ChevronDown, ChevronUp, Table, Activity, ArrowUpRight, ArrowDownRight
} from 'lucide-react';
import {
  ResponsiveContainer, BarChart, Bar, Cell, XAxis, YAxis, Tooltip,
  LineChart, Line, CartesianGrid, ReferenceLine, ComposedChart, Scatter
} from 'recharts';
import { getBacktestResults, runBacktest, runAgenticBacktest } from '../services/api';

const WATCHLIST = ['INFY', 'RELIANCE', 'TCS', 'HDFCBANK', 'ICICIBANK', 'SBIN', 'WIPRO', 'LT', 'BAJFINANCE', 'TATAMOTORS'];
const STRATEGIES = ['RSI', 'MA_CROSSOVER', 'MACD', 'BOLLINGER', 'BREAKOUT'];

// ── Helpers ───────────────────────────────────────────────────────────────────

function buildEquityCurve(trades, initial) {
  if (!trades || trades.length === 0) return [];
  let capital = initial;
  const curve = [{ trade: 0, capital, label: 'Start' }];
  trades.forEach((t, i) => {
    capital += t.pnl || 0;
    curve.push({
      trade: i + 1,
      capital: Math.round(capital),
      pnl: t.pnl || 0,
      label: t.date || `T${i + 1}`,
      type: (t.pnl || 0) >= 0 ? 'WIN' : 'LOSS',
    });
  });
  return curve;
}

function buildPnlDistribution(trades) {
  if (!trades || trades.length === 0) return [];
  const bucketSize = 500;
  const buckets = {};
  trades.forEach(t => {
    const pnl = t.pnl || 0;
    const key = Math.floor(pnl / bucketSize) * bucketSize;
    buckets[key] = (buckets[key] || 0) + 1;
  });
  return Object.entries(buckets)
    .sort(([a], [b]) => +a - +b)
    .map(([key, count]) => ({
      range: +key >= 0 ? `+₹${+key}` : `-₹${Math.abs(+key)}`,
      count,
      positive: +key >= 0,
    }));
}

function buildMonthlyReturns(trades, initial) {
  if (!trades || trades.length === 0) return {};
  const monthly = {};
  let capital = initial;
  trades.forEach(t => {
    capital += t.pnl || 0;
    const dateStr = t.date || '';
    if (dateStr.length >= 7) {
      const month = dateStr.slice(0, 7);
      if (!monthly[month]) monthly[month] = { start: capital - (t.pnl || 0), end: capital };
      else monthly[month].end = capital;
    }
  });
  return Object.entries(monthly).reduce((acc, [m, v]) => {
    acc[m] = v.start > 0 ? ((v.end - v.start) / v.start) * 100 : 0;
    return acc;
  }, {});
}

// ── Sub-components ────────────────────────────────────────────────────────────

function MetricBadge({ label, value, positive }) {
  const color = positive === undefined ? 'text-white' : positive ? 'text-green-400' : 'text-red-400';
  return (
    <div className="bg-slate-900/60 rounded-xl p-4 text-center border border-slate-700/50 hover:border-slate-600 transition-all">
      <div className={`text-xl font-bold ${color}`}>{value ?? '—'}</div>
      <div className="text-slate-400 text-xs mt-1">{label}</div>
    </div>
  );
}

function EquityCurveChart({ curve, initialCapital }) {
  const CustomDot = (props) => {
    const { cx, cy, payload } = props;
    if (payload.trade === 0) return null;
    const color = payload.type === 'WIN' ? '#22c55e' : '#ef4444';
    return <circle cx={cx} cy={cy} r={4} fill={color} stroke="#0f172a" strokeWidth={1.5} />;
  };

  return (
    <div className="card">
      <h3 className="text-white font-semibold mb-1 flex items-center gap-2">
        <Activity className="w-4 h-4 text-blue-400" /> Equity Curve
      </h3>
      <p className="text-slate-500 text-xs mb-4">Capital trajectory — green dots = wins, red dots = losses</p>
      <ResponsiveContainer width="100%" height={240}>
        <ComposedChart data={curve}>
          <defs>
            <linearGradient id="eqG" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.2} />
              <stop offset="95%" stopColor="#3b82f6" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
          <XAxis dataKey="trade" tick={{ fill: '#64748b', fontSize: 10 }} label={{ value: 'Trade #', position: 'insideBottom', fill: '#64748b', offset: -2 }} />
          <YAxis tick={{ fill: '#64748b', fontSize: 10 }} tickFormatter={v => `₹${(v / 1000).toFixed(0)}k`} />
          <Tooltip
            contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8 }}
            formatter={(v, n) => [`₹${v?.toLocaleString()}`, n === 'capital' ? 'Capital' : n]}
            labelFormatter={l => `Trade ${l}`}
          />
          <ReferenceLine y={initialCapital} stroke="#475569" strokeDasharray="4 4" label={{ value: 'Start', fill: '#64748b', fontSize: 10 }} />
          <Line
            type="monotone" dataKey="capital" stroke="#3b82f6" strokeWidth={2}
            fill="url(#eqG)" dot={<CustomDot />} activeDot={{ r: 6 }} name="capital"
          />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

function PnlDistributionChart({ dist }) {
  if (!dist.length) return null;
  return (
    <div className="card">
      <h3 className="text-white font-semibold mb-1 flex items-center gap-2">
        <BarChart2 className="w-4 h-4 text-purple-400" /> P&L Distribution
      </h3>
      <p className="text-slate-500 text-xs mb-4">How often did each profit/loss range occur?</p>
      <ResponsiveContainer width="100%" height={180}>
        <BarChart data={dist}>
          <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
          <XAxis dataKey="range" tick={{ fill: '#64748b', fontSize: 9 }} />
          <YAxis tick={{ fill: '#64748b', fontSize: 10 }} allowDecimals={false} />
          <Tooltip contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8 }}
            formatter={v => [`${v} trades`, 'Count']} />
          <Bar dataKey="count" radius={[4, 4, 0, 0]}>
            {dist.map((d, i) => <Cell key={i} fill={d.positive ? '#22c55e' : '#ef4444'} fillOpacity={0.8} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

function MonthlyReturnsHeatmap({ monthly }) {
  const entries = Object.entries(monthly).sort(([a], [b]) => a.localeCompare(b));
  if (!entries.length) return null;

  const getColor = (pct) => {
    if (pct > 5) return 'bg-green-500 text-white';
    if (pct > 2) return 'bg-green-500/50 text-green-200';
    if (pct > 0) return 'bg-green-500/20 text-green-300';
    if (pct > -2) return 'bg-red-500/20 text-red-300';
    if (pct > -5) return 'bg-red-500/50 text-red-200';
    return 'bg-red-600 text-white';
  };

  return (
    <div className="card">
      <h3 className="text-white font-semibold mb-4 flex items-center gap-2">
        <Clock className="w-4 h-4 text-yellow-400" /> Monthly Returns Heatmap
      </h3>
      <div className="flex flex-wrap gap-2">
        {entries.map(([month, pct]) => (
          <div key={month} className={`rounded-lg px-3 py-2 text-center min-w-[80px] transition-all hover:scale-105 ${getColor(pct)}`}>
            <div className="text-xs font-mono opacity-75">{month}</div>
            <div className="font-bold text-sm">{pct >= 0 ? '+' : ''}{pct.toFixed(1)}%</div>
          </div>
        ))}
      </div>
      <div className="flex items-center gap-3 mt-4 text-xs text-slate-500">
        <span className="flex items-center gap-1"><span className="w-3 h-3 rounded bg-green-500 inline-block" />{'>'} +5%</span>
        <span className="flex items-center gap-1"><span className="w-3 h-3 rounded bg-green-500/50 inline-block" />0–5%</span>
        <span className="flex items-center gap-1"><span className="w-3 h-3 rounded bg-red-500/50 inline-block" />-5–0%</span>
        <span className="flex items-center gap-1"><span className="w-3 h-3 rounded bg-red-600 inline-block" />{'<'} -5%</span>
      </div>
    </div>
  );
}

function TradeLogTable({ trades }) {
  const [sort, setSort] = useState({ key: 'pnl', dir: -1 });
  const [expanded, setExpanded] = useState(false);

  const sorted = useMemo(() => {
    if (!trades) return [];
    return [...trades].sort((a, b) => {
      const av = a[sort.key] ?? 0, bv = b[sort.key] ?? 0;
      return typeof av === 'string' ? av.localeCompare(bv) * sort.dir : (av - bv) * sort.dir;
    });
  }, [trades, sort]);

  const shown = expanded ? sorted : sorted.slice(0, 8);

  const toggleSort = (key) => setSort(s => ({ key, dir: s.key === key ? -s.dir : -1 }));
  const SortIcon = ({ k }) => sort.key === k ? (sort.dir < 0 ? <ChevronDown className="w-3 h-3" /> : <ChevronUp className="w-3 h-3" />) : null;

  return (
    <div className="card p-0 overflow-hidden">
      <div className="px-5 py-4 border-b border-slate-700 flex items-center justify-between">
        <h3 className="text-white font-semibold flex items-center gap-2">
          <Table className="w-4 h-4 text-slate-400" /> Trade Log
          <span className="badge-gray ml-1">{trades?.length ?? 0} trades</span>
        </h3>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-slate-800">
              {[['#', null], ['Date', 'date'], ['Action', 'type'], ['Entry ₹', 'entry'], ['Exit ₹', 'exit'], ['P&L ₹', 'pnl'], ['Qty', 'qty']].map(([h, k]) => (
                <th key={h}
                  onClick={() => k && toggleSort(k)}
                  className={`px-4 py-3 text-left text-xs text-slate-400 font-medium ${k ? 'cursor-pointer hover:text-white select-none' : ''}`}>
                  <span className="flex items-center gap-1">{h}{k && <SortIcon k={k} />}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((t, i) => {
              const win = (t.pnl || 0) >= 0;
              return (
                <tr key={i} className="border-b border-slate-800/50 hover:bg-slate-800/30 transition-colors">
                  <td className="px-4 py-2.5 text-slate-500 text-xs">{i + 1}</td>
                  <td className="px-4 py-2.5 text-slate-300 font-mono text-xs">{t.date || '—'}</td>
                  <td className="px-4 py-2.5">
                    <span className={`badge text-xs ${t.type === 'BUY' ? 'badge-green' : 'badge-red'}`}>{t.type || 'TRADE'}</span>
                  </td>
                  <td className="px-4 py-2.5 text-slate-300 font-mono text-xs">₹{(t.entry || 0).toFixed(2)}</td>
                  <td className="px-4 py-2.5 text-slate-300 font-mono text-xs">₹{(t.exit || t.price || 0).toFixed(2)}</td>
                  <td className="px-4 py-2.5">
                    <div className={`flex items-center gap-1 font-mono font-semibold text-xs ${win ? 'text-green-400' : 'text-red-400'}`}>
                      {win ? <ArrowUpRight className="w-3 h-3" /> : <ArrowDownRight className="w-3 h-3" />}
                      ₹{Math.abs(t.pnl || 0).toFixed(0)}
                    </div>
                  </td>
                  <td className="px-4 py-2.5 text-slate-400 text-xs">{t.qty || 1}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {sorted.length > 8 && (
        <button onClick={() => setExpanded(e => !e)}
          className="w-full py-2.5 text-slate-400 text-xs hover:text-white hover:bg-slate-800/40 transition-all flex items-center justify-center gap-1">
          {expanded ? <><ChevronUp className="w-3 h-3" />Show Less</> : <><ChevronDown className="w-3 h-3" />Show All {sorted.length} Trades</>}
        </button>
      )}
    </div>
  );
}

// ── Main Backtest Page ────────────────────────────────────────────────────────

export default function Backtest() {
  const today = new Date().toISOString().split('T')[0];
  const oneYearAgo = new Date(Date.now() - 365 * 86400000).toISOString().split('T')[0];

  const [mode, setMode] = useState('TECHNICAL');
  const [form, setForm] = useState({
    symbol: 'INFY', exchange: 'NSE',
    from_date: oneYearAgo, to_date: today,
    strategy_type: 'RSI', initial_capital: 100000,
    params: { rsi_buy: 35, rsi_sell: 70 },
  });
  const [result, setResult] = useState(null);
  const [activeView, setActiveView] = useState('curve'); // curve | dist | monthly | log

  const { data: history = [] } = useQuery({
    queryKey: ['backtestHistory'],
    queryFn: () => getBacktestResults().then(r => r.data || []),
  });

  const runMut = useMutation({
    mutationFn: () => mode === 'AGENTIC' ? runAgenticBacktest(form) : runBacktest(form),
    onSuccess: (res) => {
      if (res.data?.error) { toast.error(res.data.error); return; }
      setResult({ ...res.data, mode });
      setActiveView('curve');
      toast.success(`✅ ${res.data.total_return_pct?.toFixed(2)}% return over ${res.data.total_trades} trades`);
    },
    onError: (e) => toast.error(e.response?.data?.error || 'Backtest failed'),
  });

  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  const setParam = (k, v) => setForm(f => ({ ...f, params: { ...f.params, [k]: +v } }));

  const handleAgenticDate = (val, isFrom) => {
    const diff = Math.abs((new Date(val) - new Date(isFrom ? form.to_date : form.from_date)) / 86400000);
    if (diff > 30) { toast.error('Agentic mode is limited to 30 days'); return; }
    set(isFrom ? 'from_date' : 'to_date', val);
  };

  // Derived chart data
  const trades = result?.trade_log || [];
  const equityCurve = useMemo(() => buildEquityCurve(trades, result?.initial_capital || 100000), [trades, result]);
  const pnlDist = useMemo(() => buildPnlDistribution(trades), [trades]);
  const monthly = useMemo(() => buildMonthlyReturns(trades, result?.initial_capital || 100000), [trades, result]);

  const metrics = result ? [
    { label: 'Total Return', value: `${result.total_return_pct?.toFixed(2)}%`, positive: result.total_return_pct > 0 },
    { label: 'Final Capital', value: `₹${(result.final_capital || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`, positive: result.final_capital > result.initial_capital },
    { label: 'Win Rate', value: `${(result.win_rate_pct || result.win_rate || 0).toFixed(1)}%`, positive: (result.win_rate_pct || result.win_rate || 0) > 50 },
    { label: 'Total Trades', value: result.total_trades, positive: true },
    { label: 'Net P&L', value: `₹${((result.final_capital || 0) - (result.initial_capital || 0)).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`, positive: result.final_capital > result.initial_capital },
    { label: 'Sharpe (est.)', value: result.sharpe_ratio?.toFixed(2) ?? '—', positive: (result.sharpe_ratio || 0) > 1 },
  ] : [];

  const viewTabs = [
    { id: 'curve', label: '📈 Equity Curve' },
    { id: 'dist', label: '📊 P&L Dist' },
    { id: 'monthly', label: '🗓️ Monthly' },
    { id: 'log', label: '🧾 Trade Log' },
  ];

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            <BarChart2 className="w-6 h-6 text-blue-400" /> Backtest Simulator
          </h1>
          <p className="text-slate-400 text-sm mt-1">Test AI and technical strategies on historical data with full visual analytics</p>
        </div>
        {/* Mode toggle */}
        <div className="flex bg-slate-800 rounded-xl p-1 gap-1">
          {[['TECHNICAL', '⚙️ Technical'], ['AGENTIC', '🧠 AI Agent']].map(([m, l]) => (
            <button key={m} onClick={() => setMode(m)}
              className={`px-4 py-2 rounded-lg text-sm font-medium transition-all ${mode === m ? 'bg-blue-600 text-white shadow' : 'text-slate-400 hover:text-white'}`}>
              {l}
            </button>
          ))}
        </div>
      </div>

      {/* Configuration */}
      <div className="card">
        <h3 className="text-white font-semibold mb-4 flex items-center gap-2">
          <Play className="w-4 h-4 text-green-400" /> Configure Backtest
          {mode === 'AGENTIC' && (
            <span className="badge ml-2 bg-purple-500/20 text-purple-300 border-purple-500/30 text-xs">Gemini AI — max 30 days</span>
          )}
        </h3>
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
          <div>
            <label className="text-slate-400 text-xs mb-1 block">Symbol</label>
            <select className="input" value={form.symbol} onChange={e => set('symbol', e.target.value)}>
              {WATCHLIST.map(s => <option key={s}>{s}</option>)}
            </select>
          </div>
          <div>
            <label className="text-slate-400 text-xs mb-1 block">Exchange</label>
            <select className="input" value={form.exchange} onChange={e => set('exchange', e.target.value)}>
              {['NSE', 'BSE', 'MCX'].map(x => <option key={x}>{x}</option>)}
            </select>
          </div>
          {mode === 'TECHNICAL' && (
            <div>
              <label className="text-slate-400 text-xs mb-1 block">Strategy</label>
              <select className="input" value={form.strategy_type} onChange={e => set('strategy_type', e.target.value)}>
                {STRATEGIES.map(s => <option key={s}>{s}</option>)}
              </select>
            </div>
          )}
          <div>
            <label className="text-slate-400 text-xs mb-1 block">From</label>
            <input type="date" className="input" value={form.from_date}
              onChange={e => mode === 'AGENTIC' ? handleAgenticDate(e.target.value, true) : set('from_date', e.target.value)} />
          </div>
          <div>
            <label className="text-slate-400 text-xs mb-1 block">To</label>
            <input type="date" className="input" value={form.to_date}
              onChange={e => mode === 'AGENTIC' ? handleAgenticDate(e.target.value, false) : set('to_date', e.target.value)} />
          </div>
          <div>
            <label className="text-slate-400 text-xs mb-1 block">Capital ₹</label>
            <input type="number" className="input" value={form.initial_capital} onChange={e => set('initial_capital', +e.target.value)} />
          </div>
        </div>

        {mode === 'TECHNICAL' && form.strategy_type === 'RSI' && (
          <div className="grid grid-cols-2 gap-3 mt-3 max-w-xs">
            <div>
              <label className="text-slate-400 text-xs mb-1 block">RSI Buy ≤</label>
              <input type="number" className="input" value={form.params.rsi_buy} onChange={e => setParam('rsi_buy', e.target.value)} />
            </div>
            <div>
              <label className="text-slate-400 text-xs mb-1 block">RSI Sell ≥</label>
              <input type="number" className="input" value={form.params.rsi_sell} onChange={e => setParam('rsi_sell', e.target.value)} />
            </div>
          </div>
        )}

        <button onClick={() => runMut.mutate()} disabled={runMut.isPending}
          className="btn-primary mt-4 flex items-center gap-2 px-8">
          {runMut.isPending ? <><div className="spinner w-4 h-4" />Running…</> : <><Play className="w-4 h-4" />Run Backtest</>}
        </button>
      </div>

      {/* Results */}
      {result && (
        <>
          {/* Metric Row */}
          <div className="grid grid-cols-3 md:grid-cols-6 gap-3">
            {metrics.map((m, i) => <MetricBadge key={i} {...m} />)}
          </div>

          {/* Chart view switcher */}
          <div className="flex border-b border-slate-700 gap-0 overflow-x-auto">
            {viewTabs.map(t => (
              <button key={t.id} onClick={() => setActiveView(t.id)}
                className={`px-5 py-3 text-sm font-medium whitespace-nowrap transition-all ${activeView === t.id ? 'text-blue-400 border-b-2 border-blue-400' : 'text-slate-400 hover:text-white'}`}>
                {t.label}
              </button>
            ))}
          </div>

          {activeView === 'curve' && <EquityCurveChart curve={equityCurve} initialCapital={result.initial_capital} />}
          {activeView === 'dist' && (
            pnlDist.length ? <PnlDistributionChart dist={pnlDist} /> :
              <div className="card text-center py-10 text-slate-500">No trade P&L data for distribution chart</div>
          )}
          {activeView === 'monthly' && (
            Object.keys(monthly).length ? <MonthlyReturnsHeatmap monthly={monthly} /> :
              <div className="card text-center py-10 text-slate-500">No dated trades for monthly heatmap</div>
          )}
          {activeView === 'log' && <TradeLogTable trades={trades} />}
        </>
      )}

      {/* History Table */}
      {history.length > 0 && (
        <div className="card p-0 overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-700">
            <h3 className="text-white font-semibold flex items-center gap-2">
              <Clock className="w-4 h-4 text-slate-400" /> Recent Backtest Runs
            </h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-800">
                  {['Symbol', 'Strategy', 'Return', 'Win Rate', 'Trades', 'Date'].map(h => (
                    <th key={h} className="px-4 py-3 text-left text-xs text-slate-400 font-medium">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {history.slice(0, 10).map((r, i) => {
                  const pos = (r.return_pct || 0) >= 0;
                  return (
                    <tr key={i} className="border-b border-slate-800/50 hover:bg-slate-800/30 transition-colors">
                      <td className="px-4 py-3 font-mono font-semibold text-white text-sm">{r.symbol}</td>
                      <td className="px-4 py-3"><span className="badge-blue text-xs">{r.strategy}</span></td>
                      <td className={`px-4 py-3 font-bold text-sm ${pos ? 'text-green-400' : 'text-red-400'}`}>
                        {pos ? '+' : ''}{r.return_pct?.toFixed(2)}%
                      </td>
                      <td className="px-4 py-3 text-slate-300 text-sm">{((r.win_rate || 0) * 100).toFixed(1)}%</td>
                      <td className="px-4 py-3 text-slate-400 text-sm">{r.trades}</td>
                      <td className="px-4 py-3 text-slate-500 text-xs font-mono">{r.created_at?.slice(0, 10)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
