import React, { useState, useMemo } from 'react';
import { useQuery, useMutation } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import {
  AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer,
  CartesianGrid, ReferenceLine, LineChart, Line,
  BarChart, Bar, Cell, ComposedChart
} from 'recharts';
import {
  Brain, TrendingUp, TrendingDown, Minus, Activity, Bell, BellOff,
  Plus, Trash2, LineChart as LineChartIcon, BarChart3, Target,
  Download, RefreshCw, BookOpen, AlertTriangle, History, Building2
} from 'lucide-react';
import { api, getBacktestResults } from '../services/api';

// API helpers
const getMetrics     = () => api.get('/api/analytics/metrics');
const getDrawdown    = () => api.get('/api/analytics/drawdown');
const getRegime      = () => api.get('/api/analytics/regime');
const getFeedback    = () => api.get('/api/analytics/feedback/analysis');
const getCorrelation = () => api.get('/api/analytics/correlation');
const getBenchmark   = () => api.get('/api/analytics/benchmark');
const getFiiDii      = () => api.get('/api/analytics/fii-dii');
const getEarnings    = (days) => api.get('/api/analytics/earnings', { params: { days_ahead: days } });
const calcMargin     = (data) => api.post('/api/analytics/margin', data);
const createAlert    = (data) => api.post('/api/alerts/', data);
const getAlerts      = () => api.get('/api/alerts/');
const deleteAlert    = (id) => api.delete(`/api/alerts/${id}`);
const doBackup       = () => api.post('/api/analytics/backup');
const listBackups    = () => api.get('/api/analytics/backups');
const getLogs        = () => api.get('/api/analytics/system-logs', { params: { lines: 150 } });
const runMC          = (p) => api.post('/api/analytics/monte-carlo', null, { params: p });

// ── P&L Calendar Heatmap ─────────────────────────────────────────────────────
function PnlCalendarHeatmap({ curve }) {
  const daily = useMemo(() => {
    if (!curve || curve.length === 0) return {};
    const map = {};
    curve.forEach(d => {
      if (d.date) map[d.date] = (d.daily_pnl ?? d.drawdown ?? 0);
    });
    return map;
  }, [curve]);

  const entries = Object.entries(daily).sort(([a], [b]) => a.localeCompare(b));
  if (!entries.length) return null;

  const getColor = (v) => {
    if (v > 5000)  return 'bg-green-500';
    if (v > 1000)  return 'bg-green-500/60';
    if (v > 0)     return 'bg-green-500/25';
    if (v > -1000) return 'bg-red-500/25';
    if (v > -5000) return 'bg-red-500/60';
    return 'bg-red-600';
  };

  return (
    <div className="card">
      <h3 className="text-white font-semibold mb-1 flex items-center gap-2">
        <Activity className="w-4 h-4 text-yellow-400" /> Daily P&L Heatmap
      </h3>
      <p className="text-slate-500 text-xs mb-4">Each cell = one trading day — green=profit, red=loss</p>
      <div className="flex flex-wrap gap-1.5">
        {entries.map(([date, pnl]) => (
          <div key={date} title={`${date}: ₹${pnl.toFixed(0)}`}
            className={`w-7 h-7 rounded cursor-default transition-transform hover:scale-125 ${getColor(pnl)}`} />
        ))}
      </div>
      <div className="flex items-center gap-3 mt-3 text-xs text-slate-500">
        <span className="flex items-center gap-1"><span className="w-3 h-3 rounded bg-green-500 inline-block" />+₹5k+</span>
        <span className="flex items-center gap-1"><span className="w-3 h-3 rounded bg-green-500/60 inline-block" />+₹1k</span>
        <span className="flex items-center gap-1"><span className="w-3 h-3 rounded bg-red-500/60 inline-block" />-₹1k</span>
        <span className="flex items-center gap-1"><span className="w-3 h-3 rounded bg-red-600 inline-block" />-₹5k+</span>
      </div>
    </div>
  );
}

// ── FII/DII Chart ─────────────────────────────────────────────────────────────
function FiiDiiChart() {
  const { data } = useQuery({
    queryKey: ['fii_dii'],
    queryFn: () => getFiiDii().then(r => r.data),
    refetchInterval: 300000,
  });

  const rows = data?.data || [];
  const chartData = rows.filter(r => typeof r.fii_net === 'number').map(r => ({
    date: r.date,
    FII: r.fii_net,
    DII: r.dii_net || 0,
    net: (r.fii_net || 0) + (r.dii_net || 0),
  }));

  const totalFii = chartData.reduce((s, d) => s + (d.FII || 0), 0);
  const totalDii = chartData.reduce((s, d) => s + (d.DII || 0), 0);

  return (
    <div className="card">
      <div className="flex items-center justify-between mb-4">
        <h3 className="text-white font-semibold flex items-center gap-2">
          <Building2 className="w-4 h-4 text-blue-400" /> FII / DII Institutional Flow
        </h3>
        {chartData.length > 0 && (
          <div className="flex gap-3 text-xs">
            <span className={totalFii >= 0 ? 'text-green-400' : 'text-red-400'}>
              FII: {totalFii >= 0 ? '+' : ''}₹{(totalFii / 100).toFixed(0)}Cr
            </span>
            <span className={totalDii >= 0 ? 'text-blue-400' : 'text-orange-400'}>
              DII: {totalDii >= 0 ? '+' : ''}₹{(totalDii / 100).toFixed(0)}Cr
            </span>
          </div>
        )}
      </div>
      {chartData.length > 0 ? (
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={chartData} barGap={2}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
            <XAxis dataKey="date" tick={{ fill: '#64748b', fontSize: 9 }} />
            <YAxis tick={{ fill: '#64748b', fontSize: 10 }} tickFormatter={v => `₹${(v/100).toFixed(0)}Cr`} />
            <Tooltip contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8 }}
              formatter={(v, n) => [`₹${(v/100).toFixed(0)} Cr`, n]} />
            <ReferenceLine y={0} stroke="#475569" />
            <Bar dataKey="FII" name="FII Net" radius={[3,3,0,0]}>
              {chartData.map((d, i) => <Cell key={i} fill={d.FII >= 0 ? '#22c55e' : '#ef4444'} fillOpacity={0.8} />)}
            </Bar>
            <Bar dataKey="DII" name="DII Net" radius={[3,3,0,0]}>
              {chartData.map((d, i) => <Cell key={i} fill={d.DII >= 0 ? '#3b82f6' : '#f97316'} fillOpacity={0.8} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      ) : (
        <div className="text-center py-8">
          <p className="text-slate-400 text-sm">{data?.message || 'FII/DII data unavailable'}</p>
          <p className="text-slate-600 text-xs mt-1">NSE API requires a browser session — data shown when available</p>
        </div>
      )}
    </div>
  );
}

// ── Backtest History Tab ──────────────────────────────────────────────────────
function BacktestHistoryTab() {
  const { data: runs = [], isLoading } = useQuery({
    queryKey: ['backtestHistory'],
    queryFn: () => getBacktestResults().then(r => r.data || []),
  });

  if (isLoading) return <div className="card text-center py-10"><div className="spinner w-6 h-6 mx-auto" /></div>;
  if (!runs.length) return (
    <div className="card text-center py-12">
      <History className="w-10 h-10 text-slate-600 mx-auto mb-3" />
      <p className="text-slate-400">No backtest runs yet</p>
      <p className="text-slate-600 text-sm mt-1">Run a backtest from the Backtest page to see history here</p>
    </div>
  );

  const sorted = [...runs].sort((a, b) => (b.return_pct || 0) - (a.return_pct || 0));
  const bestSharpe = sorted.reduce((best, r) => (!best || (r.sharpe || 0) > (best.sharpe || 0)) ? r : best, null);

  // Chart: return% by run
  const chartData = sorted.slice(0, 15).map((r, i) => ({
    label: `${r.symbol}/${r.strategy}`,
    return: parseFloat((r.return_pct || 0).toFixed(2)),
  }));

  return (
    <div className="space-y-6">
      {/* Summary bar */}
      <div className="grid grid-cols-3 gap-4">
        <div className="card text-center">
          <div className="text-2xl font-bold text-white">{runs.length}</div>
          <div className="text-slate-400 text-sm mt-1">Total Runs</div>
        </div>
        <div className="card text-center">
          <div className={`text-2xl font-bold ${(sorted[0]?.return_pct || 0) >= 0 ? 'text-green-400' : 'text-red-400'}`}>
            {sorted[0]?.return_pct?.toFixed(2) ?? '—'}%
          </div>
          <div className="text-slate-400 text-sm mt-1">Best Return</div>
          <div className="text-slate-600 text-xs">{sorted[0]?.symbol} / {sorted[0]?.strategy}</div>
        </div>
        <div className="card text-center">
          <div className="text-2xl font-bold text-blue-400">
            {((runs.reduce((s, r) => s + (r.return_pct || 0), 0) / runs.length) || 0).toFixed(2)}%
          </div>
          <div className="text-slate-400 text-sm mt-1">Avg Return</div>
        </div>
      </div>

      {/* Returns bar chart */}
      <div className="card">
        <h3 className="text-white font-semibold mb-4">Strategy Return Comparison</h3>
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={chartData} layout="vertical">
            <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" horizontal={false} />
            <XAxis type="number" tick={{ fill: '#64748b', fontSize: 10 }} tickFormatter={v => `${v}%`} />
            <YAxis type="category" dataKey="label" tick={{ fill: '#94a3b8', fontSize: 9 }} width={100} />
            <Tooltip contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8 }}
              formatter={v => [`${v}%`, 'Return']} />
            <ReferenceLine x={0} stroke="#475569" />
            <Bar dataKey="return" radius={[0,4,4,0]}>
              {chartData.map((d, i) => <Cell key={i} fill={d.return >= 0 ? '#22c55e' : '#ef4444'} fillOpacity={0.8} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* Full table */}
      <div className="card p-0 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-800">
                {['#', 'Symbol', 'Strategy', 'Return', 'Win Rate', 'Trades', 'Date', ''].map(h => (
                  <th key={h} className="px-4 py-3 text-left text-xs text-slate-400 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sorted.map((r, i) => {
                const pos = (r.return_pct || 0) >= 0;
                const isBest = r === sorted[0];
                return (
                  <tr key={i} className={`border-b border-slate-800/50 hover:bg-slate-800/30 transition-colors ${isBest ? 'bg-green-500/5' : ''}`}>
                    <td className="px-4 py-3 text-slate-500 text-xs">{i + 1}</td>
                    <td className="px-4 py-3 font-mono font-semibold text-white">{r.symbol}</td>
                    <td className="px-4 py-3"><span className="badge-blue text-xs">{r.strategy}</span></td>
                    <td className={`px-4 py-3 font-bold ${pos ? 'text-green-400' : 'text-red-400'}`}>
                      {pos ? '+' : ''}{r.return_pct?.toFixed(2)}%
                    </td>
                    <td className="px-4 py-3 text-slate-300">{((r.win_rate || 0) * 100).toFixed(1)}%</td>
                    <td className="px-4 py-3 text-slate-400">{r.trades}</td>
                    <td className="px-4 py-3 text-slate-500 text-xs font-mono">{r.created_at?.slice(0, 10)}</td>
                    <td className="px-4 py-3">{isBest && <span className="badge bg-green-500/20 text-green-300 border-green-500/30 text-xs">🏆 Best</span>}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

const REGIME_STYLES = {
  trending_up:   { col: 'text-green-400', bg: 'bg-green-500/10 border-green-500/30', emoji: '📈', label: 'Trending Up' },
  trending_down: { col: 'text-red-400', bg: 'bg-red-500/10 border-red-500/30', emoji: '📉', label: 'Trending Down' },
  ranging:       { col: 'text-yellow-400', bg: 'bg-yellow-500/10 border-yellow-500/30', emoji: '↔️', label: 'Ranging' },
  volatile:      { col: 'text-purple-400', bg: 'bg-purple-500/10 border-purple-500/30', emoji: '⚡', label: 'Volatile' },
  unknown:       { col: 'text-slate-400', bg: 'bg-slate-700/30 border-slate-600', emoji: '❓', label: 'Unknown' },
};

function MetricTile({ label, value, sub, positive }) {
  const ok = positive === undefined ? true : positive;
  return (
    <div className="card text-center py-4 hover:border-slate-500 transition-all">
      <div className={`text-2xl font-bold ${ok ? 'text-green-400' : value === '—' ? 'text-slate-500' : 'text-red-400'}`}>
        {value ?? '—'}
      </div>
      <div className="text-slate-400 text-sm mt-1">{label}</div>
      {sub && <div className="text-slate-600 text-xs mt-0.5">{sub}</div>}
    </div>
  );
}

// ── Metrics Tab ───────────────────────────────────────────────────────────────
function MetricsTab() {
  const { data: metrics } = useQuery({ queryKey: ['analytics_metrics'], queryFn: () => getMetrics().then(r => r.data) });
  const { data: drawdownData } = useQuery({ queryKey: ['drawdown'], queryFn: () => getDrawdown().then(r => r.data) });
  const drawdown = drawdownData?.curve || [];
  const { data: benchmark } = useQuery({ queryKey: ['benchmark'], queryFn: () => getBenchmark().then(r => r.data) });

  return (
    <div className="space-y-6">
      {/* Metric tiles */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricTile label="Sharpe Ratio" value={metrics?.sharpe_ratio?.toFixed(3)} positive={(metrics?.sharpe_ratio||0)>1} sub=">1 is good" />
        <MetricTile label="Sortino Ratio" value={metrics?.sortino_ratio?.toFixed(3)} positive={(metrics?.sortino_ratio||0)>1} sub="Downside-adj" />
        <MetricTile label="Calmar Ratio" value={metrics?.calmar_ratio?.toFixed(3)} positive={(metrics?.calmar_ratio||0)>0.5} />
        <MetricTile label="CAGR" value={`${metrics?.cagr?.toFixed(2)||0}%`} positive={(metrics?.cagr||0)>0} />
        <MetricTile label="Win Rate" value={`${metrics?.win_rate?.toFixed(1)||0}%`} positive={(metrics?.win_rate||0)>50} />
        <MetricTile label="Profit Factor" value={metrics?.profit_factor?.toFixed(2)} positive={(metrics?.profit_factor||0)>1} sub=">1 = profitable" />
        <MetricTile label="Max Drawdown" value={`${metrics?.max_drawdown_pct?.toFixed(2)||0}%`} positive={false} />
        <MetricTile label="Expectancy" value={`₹${metrics?.expectancy?.toFixed(0)||0}`} positive={(metrics?.expectancy||0)>0} sub="Avg P&L/trade" />
        <MetricTile label="Avg Win" value={`₹${metrics?.avg_win?.toFixed(0)||0}`} positive />
        <MetricTile label="Avg Loss" value={`₹${metrics?.avg_loss?.toFixed(0)||0}`} positive={false} />
        <MetricTile label="Total Trades" value={metrics?.total_trades||0} positive />
        <MetricTile label="Total P&L" value={`₹${metrics?.total_pnl?.toFixed(0)||0}`} positive={(metrics?.total_pnl||0)>0} />
      </div>

      {/* P&L Calendar Heatmap */}
      <PnlCalendarHeatmap curve={drawdown} />

      {/* Drawdown curve */}
      {drawdown?.length > 0 && (
        <div className="card">
          <h3 className="text-white font-semibold mb-4">Drawdown Curve</h3>
          <ResponsiveContainer width="100%" height={200}>
            <AreaChart data={drawdown}>
              <defs>
                <linearGradient id="ddG" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#ef4444" stopOpacity={0.4}/>
                  <stop offset="95%" stopColor="#ef4444" stopOpacity={0}/>
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b"/>
              <XAxis dataKey="date" tick={{ fill:'#64748b', fontSize:10 }}/>
              <YAxis tick={{ fill:'#64748b', fontSize:10 }} tickFormatter={v=>`₹${v}`}/>
              <Tooltip contentStyle={{ background:'#1e293b', border:'1px solid #334155', borderRadius:8 }}/>
              <ReferenceLine y={0} stroke="#475569" strokeDasharray="4 4"/>
              <Area type="monotone" dataKey="drawdown" stroke="#ef4444" fill="url(#ddG)" strokeWidth={2} dot={false} name="Drawdown"/>
              <Area type="monotone" dataKey="cumulative_pnl" stroke="#22c55e" fill="none" strokeWidth={1.5} strokeDasharray="4 4" dot={false} name="Cumul. P&L"/>
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Benchmark */}
      {benchmark?.chart_data?.length > 0 && (
        <div className="card">
          <h3 className="text-white font-semibold mb-3">Portfolio vs Nifty 50</h3>
          <div className="grid grid-cols-3 gap-3 mb-4">
            <div className="bg-slate-900/60 rounded-lg p-3 text-center">
              <div className="text-green-400 font-bold">{benchmark.portfolio_cagr?.toFixed(2)}%</div>
              <div className="text-slate-400 text-xs">Portfolio CAGR</div>
            </div>
            <div className="bg-slate-900/60 rounded-lg p-3 text-center">
              <div className="text-blue-400 font-bold">{benchmark.nifty_cagr?.toFixed(2)}%</div>
              <div className="text-slate-400 text-xs">Nifty CAGR</div>
            </div>
            <div className="bg-slate-900/60 rounded-lg p-3 text-center">
              <div className={`font-bold ${(benchmark.outperformance||0)>0?'text-green-400':'text-red-400'}`}>
                {benchmark.outperformance?.toFixed(2)}%
              </div>
              <div className="text-slate-400 text-xs">Outperformance</div>
            </div>
          </div>
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={benchmark.chart_data}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b"/>
              <XAxis dataKey="day" tick={{ fill:'#64748b', fontSize:10 }}/>
              <YAxis tick={{ fill:'#64748b', fontSize:10 }} domain={['auto','auto']} tickFormatter={v=>`${((v-1)*100).toFixed(0)}%`}/>
              <Tooltip contentStyle={{ background:'#1e293b', border:'1px solid #334155', borderRadius:8 }} formatter={(v)=>`${((v-1)*100).toFixed(2)}%`}/>
              <Line type="monotone" dataKey="portfolio" stroke="#3b82f6" strokeWidth={2} dot={false} name="Portfolio"/>
              <Line type="monotone" dataKey="nifty" stroke="#64748b" strokeWidth={1.5} strokeDasharray="4 4" dot={false} name="Nifty"/>
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}

// ── Monte Carlo Tab ───────────────────────────────────────────────────────────
function MonteCarloTab() {
  const [params, setParams] = useState({ simulations: 1000, periods: 252, initial_capital: 100000 });
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);

  const run = async () => {
    setLoading(true);
    try {
      const res = await runMC(params);
      if (res.data.error) toast.error(res.data.error);
      else setResult(res.data);
    } catch { toast.error('Monte Carlo failed'); }
    setLoading(false);
  };

  return (
    <div className="space-y-6">
      <div className="card">
        <h3 className="text-white font-semibold mb-4 flex items-center gap-2">
          <BarChart3 className="w-4 h-4 text-purple-400"/> Monte Carlo Simulation
        </h3>
        <p className="text-slate-400 text-sm mb-4">
          Randomly resamples your historical trade P&Ls to project future performance ranges.
          Shows probability of profit, ruin risk, and 90% confidence interval.
        </p>
        <div className="grid grid-cols-3 gap-3 mb-4">
          <div>
            <label className="text-slate-400 text-xs mb-1 block">Simulations</label>
            <select className="input" value={params.simulations} onChange={e=>setParams(p=>({...p,simulations:+e.target.value}))}>
              {[500,1000,5000].map(n=><option key={n}>{n}</option>)}
            </select>
          </div>
          <div>
            <label className="text-slate-400 text-xs mb-1 block">Trading Periods (days)</label>
            <input type="number" className="input" value={params.periods} onChange={e=>setParams(p=>({...p,periods:+e.target.value}))}/>
          </div>
          <div>
            <label className="text-slate-400 text-xs mb-1 block">Initial Capital ₹</label>
            <input type="number" className="input" value={params.initial_capital} onChange={e=>setParams(p=>({...p,initial_capital:+e.target.value}))}/>
          </div>
        </div>
        <button onClick={run} disabled={loading} className="btn-primary w-full flex items-center justify-center gap-2">
          {loading ? <div className="spinner w-4 h-4"/> : <BarChart3 className="w-4 h-4"/>}
          {loading ? 'Simulating…' : `Run ${params.simulations} Simulations`}
        </button>
      </div>

      {result && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="card text-center">
              <div className="text-2xl font-bold text-green-400">{result.probability_of_profit}%</div>
              <div className="text-slate-400 text-sm mt-1">Probability of Profit</div>
            </div>
            <div className="card text-center">
              <div className="text-2xl font-bold text-red-400">{result.ruin_probability}%</div>
              <div className="text-slate-400 text-sm mt-1">Ruin Risk (&lt;50% capital)</div>
            </div>
            <div className="card text-center">
              <div className="text-2xl font-bold text-white">₹{result.expected_final?.toLocaleString()}</div>
              <div className="text-slate-400 text-sm mt-1">Expected Final (P50)</div>
            </div>
            <div className="card text-center">
              <div className={`text-2xl font-bold ${result.expected_return_pct>=0?'text-green-400':'text-red-400'}`}>
                {result.expected_return_pct?.toFixed(1)}%
              </div>
              <div className="text-slate-400 text-sm mt-1">Expected Return</div>
            </div>
          </div>

          <div className="card">
            <h3 className="text-white font-semibold mb-3">Confidence Bands (P5 / P50 / P95)</h3>
            <ResponsiveContainer width="100%" height={240}>
              <AreaChart data={result.chart_data}>
                <defs>
                  <linearGradient id="mcG" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.15}/>
                    <stop offset="95%" stopColor="#3b82f6" stopOpacity={0}/>
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b"/>
                <XAxis dataKey="day" tick={{ fill:'#64748b', fontSize:10 }} label={{ value:'Day', position:'insideBottom', fill:'#64748b', offset:-5 }}/>
                <YAxis tick={{ fill:'#64748b', fontSize:10 }} tickFormatter={v=>`₹${(v/1000).toFixed(0)}k`}/>
                <Tooltip contentStyle={{ background:'#1e293b', border:'1px solid #334155', borderRadius:8 }} formatter={(v)=>`₹${v?.toLocaleString()}`}/>
                <ReferenceLine y={result.initial_capital} stroke="#475569" strokeDasharray="4 4"/>
                <Area type="monotone" dataKey="p95" stroke="#22c55e" fill="none" strokeWidth={1} strokeDasharray="3 3" name="P95 (best 5%)"/>
                <Area type="monotone" dataKey="p50" stroke="#3b82f6" fill="url(#mcG)" strokeWidth={2} dot={false} name="P50 (median)"/>
                <Area type="monotone" dataKey="p5" stroke="#ef4444" fill="none" strokeWidth={1} strokeDasharray="3 3" name="P5 (worst 5%)"/>
              </AreaChart>
            </ResponsiveContainer>
            <div className="flex gap-4 mt-3 text-xs text-slate-500">
              <span className="flex items-center gap-1"><span className="w-4 h-0.5 bg-green-500 inline-block"/>P95 Best 5%</span>
              <span className="flex items-center gap-1"><span className="w-4 h-0.5 bg-blue-500 inline-block"/>P50 Median</span>
              <span className="flex items-center gap-1"><span className="w-4 h-0.5 bg-red-500 inline-block"/>P5 Worst 5%</span>
            </div>
          </div>

          <div className="card">
            <h3 className="text-white font-semibold mb-3">Percentile Outcomes</h3>
            <div className="grid grid-cols-5 gap-2">
              {Object.entries(result.percentiles).map(([k,v]) => (
                <div key={k} className="text-center bg-slate-900/60 rounded-lg p-3">
                  <div className="text-white font-bold text-sm">₹{v?.toLocaleString()}</div>
                  <div className="text-slate-500 text-xs mt-0.5">{k.toUpperCase()}</div>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

// ── Regime + Alerts Tab ───────────────────────────────────────────────────────
function RegimeAlertsTab() {
  const qc = React.useQueryClient();
  const { data: regime } = useQuery({ queryKey: ['regime'], queryFn: () => getRegime().then(r=>r.data), refetchInterval:60000 });
  const { data: alertsRes } = useQuery({ queryKey: ['alerts'], queryFn: () => getAlerts().then(r=>r.data), refetchInterval:30000 });
  const [form, setForm] = useState({ symbol:'', exchange:'NSE', condition_type:'PRICE_ABOVE', trigger_value:0, notes:'' });

  const createMut = useMutation({
    mutationFn: () => createAlert(form),
    onSuccess: () => { toast.success(`Alert: ${form.symbol} ${form.condition_type} ${form.trigger_value}`); qc.invalidateQueries(['alerts']); setForm(f=>({...f,symbol:'',notes:'',trigger_value:0})); },
  });
  const deleteMut = useMutation({
    mutationFn: (id) => deleteAlert(id),
    onSuccess: () => qc.invalidateQueries(['alerts']),
  });

  const rStyle = REGIME_STYLES[regime?.regime] || REGIME_STYLES.unknown;
  const alerts = alertsRes?.alerts || [];

  return (
    <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
      {/* Regime card */}
      <div className="space-y-4">
        {regime?.regime && (
          <div className={`card border ${rStyle.bg}`}>
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-white font-semibold flex items-center gap-2">
                <Activity className="w-4 h-4"/> Market Regime
              </h3>
              <span className={`badge ${rStyle.bg} ${rStyle.col}`}>{rStyle.emoji} {rStyle.label}</span>
            </div>
            <p className="text-slate-300 text-sm mb-3">{regime.reason}</p>
            <div className="grid grid-cols-3 gap-2">
              {regime.adx&&<div className="bg-slate-900/40 rounded py-2 text-center"><div className="text-white font-bold">{regime.adx}</div><div className="text-slate-500 text-xs">ADX</div></div>}
              {regime.atr_pct&&<div className="bg-slate-900/40 rounded py-2 text-center"><div className="text-white font-bold">{regime.atr_pct}%</div><div className="text-slate-500 text-xs">ATR%</div></div>}
              {regime.confidence&&<div className="bg-slate-900/40 rounded py-2 text-center"><div className="text-white font-bold">{(regime.confidence*100).toFixed(0)}%</div><div className="text-slate-500 text-xs">Confidence</div></div>}
            </div>
            {regime.recommended_strategies?.length>0&&(
              <div className="mt-3">
                <p className="text-slate-500 text-xs mb-1">Best strategies now:</p>
                <div className="flex flex-wrap gap-1">{regime.recommended_strategies.map((s,i)=><span key={i} className="badge-blue text-xs">{s}</span>)}</div>
              </div>
            )}
          </div>
        )}

          {/* Earnings watch */}
        <EarningsTab />

        {/* FII/DII Flow */}
        <FiiDiiChart />
      </div>

      {/* Alerts */}
      <div className="space-y-4">
        <div className="card">
          <h3 className="text-white font-semibold mb-4 flex items-center gap-2">
            <Bell className="w-4 h-4 text-yellow-400"/> Create Price Alert
          </h3>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-slate-400 text-xs mb-1 block">Symbol</label>
              <input className="input" placeholder="INFY" value={form.symbol} onChange={e=>setForm(f=>({...f,symbol:e.target.value.toUpperCase()}))}/>
            </div>
            <div>
              <label className="text-slate-400 text-xs mb-1 block">Condition</label>
              <select className="input" value={form.condition_type} onChange={e=>setForm(f=>({...f,condition_type:e.target.value}))}>
                <option value="PRICE_ABOVE">Price Above ↑</option>
                <option value="PRICE_BELOW">Price Below ↓</option>
                <option value="RSI_ABOVE">RSI Above</option>
                <option value="RSI_BELOW">RSI Below</option>
                <option value="VOLUME_SPIKE">Volume Spike ×</option>
                <option value="PERCENT_CHANGE">% Change</option>
              </select>
            </div>
            <div>
              <label className="text-slate-400 text-xs mb-1 block">Value</label>
              <input type="number" step="0.5" className="input" value={form.trigger_value} onChange={e=>setForm(f=>({...f,trigger_value:+e.target.value}))}/>
            </div>
            <div>
              <label className="text-slate-400 text-xs mb-1 block">Notes</label>
              <input className="input" placeholder="Near resistance…" value={form.notes} onChange={e=>setForm(f=>({...f,notes:e.target.value}))}/>
            </div>
          </div>
          <button onClick={()=>createMut.mutate()} disabled={!form.symbol||createMut.isPending} className="btn-primary w-full mt-3 flex items-center justify-center gap-2">
            <Plus className="w-4 h-4"/> Set Alert
          </button>
        </div>

        <div className="card p-0 overflow-hidden">
          <div className="p-4 border-b border-slate-700 flex items-center justify-between">
            <h3 className="text-white font-semibold">Alerts ({alerts.filter(a=>!a.is_triggered).length} active)</h3>
          </div>
          {alerts.length===0
            ? <div className="text-center py-8 text-slate-500 text-sm">No alerts yet</div>
            : <div className="divide-y divide-slate-800">
                {alerts.map((a,i)=>(
                  <div key={i} className="flex items-center gap-3 px-4 py-3">
                    {a.is_triggered?<BellOff className="w-4 h-4 text-slate-500 flex-shrink-0"/>:<Bell className="w-4 h-4 text-yellow-400 flex-shrink-0"/>}
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-white font-mono font-semibold text-sm">{a.symbol}</span>
                        <span className="badge-yellow text-xs">{a.condition_type.replace(/_/g,' ')}</span>
                        <span className="text-slate-300 text-sm">@ {a.trigger_value}</span>
                        {a.is_triggered&&<span className="badge-gray text-xs">Triggered</span>}
                      </div>
                      {a.notes&&<p className="text-slate-500 text-xs mt-0.5 truncate">{a.notes}</p>}
                    </div>
                    <button onClick={()=>deleteMut.mutate(a.id)} className="text-slate-600 hover:text-red-400 p-1 rounded transition-colors flex-shrink-0">
                      <Trash2 className="w-3.5 h-3.5"/>
                    </button>
                  </div>
                ))}
              </div>
          }
        </div>
      </div>
    </div>
  );
}

function EarningsTab() {
  const { data } = useQuery({ queryKey: ['earnings'], queryFn: () => getEarnings(7).then(r=>r.data) });
  const earnings = data?.earnings || [];
  return (
    <div className="card">
      <h3 className="text-white font-semibold mb-3 flex items-center gap-2">
        <AlertTriangle className="w-4 h-4 text-yellow-400"/> Earnings This Week
      </h3>
      {earnings.length===0
        ? <p className="text-slate-500 text-sm">No earnings data (requires internet + yfinance)</p>
        : earnings.map((e,i)=>(
          <div key={i} className="flex items-center justify-between py-2 border-b border-slate-800 last:border-0">
            <span className="text-white font-mono font-semibold">{e.symbol}</span>
            <div className="text-right">
              <div className="text-yellow-400 text-sm">{e.earnings_date}</div>
              <div className="text-slate-500 text-xs">{e.days_away}d away</div>
            </div>
          </div>
        ))
      }
    </div>
  );
}

// ── System Tab ────────────────────────────────────────────────────────────────
function SystemTab() {
  const [backup, setBackup] = useState(null);
  const [logs,   setLogs]   = useState([]);
  const [logsLoading, setLogsLoading] = useState(false);
  const { data: backupsData, refetch: refetchBackups } = useQuery({ queryKey: ['backups'], queryFn: () => listBackups().then(r=>r.data) });

  const doBackupMut = useMutation({
    mutationFn: doBackup,
    onSuccess: r => { setBackup(r.data); toast.success('Backup created'); refetchBackups(); },
    onError: () => toast.error('Backup failed'),
  });

  const loadLogs = async () => {
    setLogsLoading(true);
    try { const r = await getLogs(); setLogs(r.data?.logs || []); }
    catch { toast.error('Log load failed'); }
    setLogsLoading(false);
  };

  return (
    <div className="space-y-6">
      {/* Margin Calculator */}
      <MarginCalculator />

      {/* Backup */}
      <div className="card">
        <h3 className="text-white font-semibold mb-4 flex items-center gap-2">
          <Download className="w-4 h-4 text-blue-400"/> Database Backup
        </h3>
        <button onClick={()=>doBackupMut.mutate()} disabled={doBackupMut.isPending} className="btn-primary flex items-center gap-2">
          {doBackupMut.isPending?<div className="spinner w-4 h-4"/>:<Download className="w-4 h-4"/>}
          Create Backup Now
        </button>
        {backup && <p className="text-green-400 text-sm mt-2">✅ Saved: {backup.backup} ({backup.size_mb} MB)</p>}
        {backupsData?.backups?.length>0&&(
          <div className="mt-4">
            <p className="text-slate-400 text-xs mb-2">Saved backups ({backupsData.backups.length})</p>
            <div className="space-y-1 max-h-40 overflow-y-auto">
              {backupsData.backups.map((b,i)=>(
                <div key={i} className="flex items-center justify-between text-xs bg-slate-800/50 px-3 py-1.5 rounded">
                  <span className="text-slate-300 font-mono">{b.filename}</span>
                  <span className="text-slate-500">{b.size_mb} MB</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Log Viewer */}
      <div className="card">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-white font-semibold flex items-center gap-2">
            <BookOpen className="w-4 h-4 text-green-400"/> System Log Viewer
          </h3>
          <button onClick={loadLogs} disabled={logsLoading} className="btn-ghost text-sm flex items-center gap-2">
            {logsLoading?<div className="spinner w-3.5 h-3.5"/>:<RefreshCw className="w-3.5 h-3.5"/>}Refresh
          </button>
        </div>
        {logs.length===0
          ? <button onClick={loadLogs} className="btn-ghost w-full">Load Logs</button>
          : <div className="bg-slate-950 rounded-lg p-3 max-h-80 overflow-y-auto font-mono text-xs space-y-0.5">
              {logs.slice(-100).reverse().map((l,i)=>{
                const clean = typeof l==='string'?l.trim():'';
                const color = clean.includes('ERROR')?'text-red-400':clean.includes('WARN')?'text-yellow-400':clean.includes('INFO')?'text-green-400':'text-slate-400';
                return <div key={i} className={color}>{clean}</div>;
              })}
            </div>
        }
      </div>
    </div>
  );
}

function MarginCalculator() {
  const [form, setForm] = useState({ symbol:'NIFTY', exchange:'NFO', quantity:50, price:22500, product:'NRML', instrument_type:'FUT' });
  const [result, setResult] = useState(null);
  const s = (k,v) => setForm(f=>({...f,[k]:v}));
  const calc = async () => {
    try { const r = await calcMargin(form); setResult(r.data); }
    catch { toast.error('Margin calc failed'); }
  };
  return (
    <div className="card">
      <h3 className="text-white font-semibold mb-4 flex items-center gap-2">
        <Target className="w-4 h-4 text-purple-400"/> Margin Calculator
      </h3>
      <div className="grid grid-cols-2 md:grid-cols-3 gap-3 mb-4">
        <div><label className="text-slate-400 text-xs mb-1 block">Symbol</label>
          <input className="input" value={form.symbol} onChange={e=>s('symbol',e.target.value.toUpperCase())}/></div>
        <div><label className="text-slate-400 text-xs mb-1 block">Exchange</label>
          <select className="input" value={form.exchange} onChange={e=>s('exchange',e.target.value)}>
            <option>NSE</option><option>NFO</option><option>MCX</option><option>CDS</option></select></div>
        <div><label className="text-slate-400 text-xs mb-1 block">Instrument</label>
          <select className="input" value={form.instrument_type} onChange={e=>s('instrument_type',e.target.value)}>
            <option value="EQ">Equity</option><option value="FUT">Futures</option>
            <option value="CE">Call Option</option><option value="PE">Put Option</option></select></div>
        <div><label className="text-slate-400 text-xs mb-1 block">Quantity</label>
          <input type="number" className="input" value={form.quantity} onChange={e=>s('quantity',+e.target.value)}/></div>
        <div><label className="text-slate-400 text-xs mb-1 block">Price ₹</label>
          <input type="number" className="input" value={form.price} onChange={e=>s('price',+e.target.value)}/></div>
        <div><label className="text-slate-400 text-xs mb-1 block">Product</label>
          <select className="input" value={form.product} onChange={e=>s('product',e.target.value)}>
            <option>MIS</option><option>CNC</option><option>NRML</option></select></div>
      </div>
      <button onClick={calc} className="btn-primary w-full">Calculate Margin</button>
      {result&&(
        <div className="mt-4 grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="text-center bg-slate-900/60 rounded-lg p-3">
            <div className="text-white font-bold">₹{result.total_margin?.toLocaleString()||result.required_margin?.toLocaleString()}</div>
            <div className="text-slate-400 text-xs mt-0.5">Total Margin</div>
            <div className="text-slate-600 text-xs">{result.source==='estimated'?'(estimated)':''}</div>
          </div>
          {result.span_margin!=null&&<div className="text-center bg-slate-900/60 rounded-lg p-3">
            <div className="text-blue-400 font-bold">₹{result.span_margin?.toLocaleString()}</div>
            <div className="text-slate-400 text-xs mt-0.5">SPAN</div>
          </div>}
          {result.exposure_margin!=null&&<div className="text-center bg-slate-900/60 rounded-lg p-3">
            <div className="text-purple-400 font-bold">₹{result.exposure_margin?.toLocaleString()}</div>
            <div className="text-slate-400 text-xs mt-0.5">Exposure</div>
          </div>}
          {result.value&&<div className="text-center bg-slate-900/60 rounded-lg p-3">
            <div className="text-slate-300 font-bold">₹{result.value?.toLocaleString()}</div>
            <div className="text-slate-400 text-xs mt-0.5">Order Value</div>
            {result.leverage&&<div className="text-yellow-400 text-xs">{result.leverage}× leverage</div>}
          </div>}
        </div>
      )}
    </div>
  );
}

// ── Correlation Tab ───────────────────────────────────────────────────────────
function CorrelationTab() {
  const { data } = useQuery({ queryKey: ['correlation'], queryFn: () => getCorrelation().then(r=>r.data) });
  return (
    <div className="space-y-4">
      {data?.high_correlation_warnings?.length>0&&data.high_correlation_warnings.map((w,i)=>(
        <div key={i} className="bg-yellow-500/10 border border-yellow-500/30 rounded-lg px-4 py-2 text-sm text-yellow-400">
          ⚠️ High correlation ({w.correlation}) between <strong>{w.pair}</strong>
        </div>
      ))}
      <div className="card">
        <h3 className="text-white font-semibold mb-4">Position Correlation Matrix</h3>
        {data?.correlation_matrix && Object.keys(data.correlation_matrix).length>0?(
          <div className="overflow-x-auto">
            <table className="text-xs w-full">
              <thead><tr>
                <th className="text-slate-500 pr-2 pb-2"></th>
                {Object.keys(data.correlation_matrix).map(k=><th key={k} className="font-mono text-slate-400 px-2 pb-2">{k}</th>)}
              </tr></thead>
              <tbody>
                {Object.entries(data.correlation_matrix).map(([sym,vals])=>(
                  <tr key={sym}>
                    <td className="font-mono text-white font-medium pr-3 py-1.5">{sym}</td>
                    {Object.entries(vals).map(([k,v])=>{
                      const val=parseFloat(v);
                      const bg=val>0.8?'bg-red-500/30':val>0.5?'bg-yellow-500/20':val<-0.5?'bg-blue-500/20':'';
                      return <td key={k} className={`text-center px-2 py-1.5 font-mono rounded ${bg} ${k===sym?'text-slate-600':'text-slate-300'}`}>{v}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ):<p className="text-slate-500 text-center py-8">Need 2+ open positions to compute correlation</p>}
        <p className="text-slate-600 text-xs mt-3">{data?.note}</p>
      </div>
    </div>
  );
}

export default function Analytics() {
  const [tab, setTab] = useState('metrics');
  const [aiFeedback, setAiFeedback] = useState('');
  const [feedbackLoading, setFeedbackLoading] = useState(false);

  const tabs = [
    { id: 'metrics',     label: '📊 Metrics' },
    { id: 'monte_carlo', label: '🎲 Monte Carlo' },
    { id: 'backtest_history', label: '📈 Backtest History' },
    { id: 'regime',      label: '🌡️ Regime & Alerts' },
    { id: 'correlation', label: '🔗 Correlation' },
    { id: 'system',      label: '⚙️ System' },
  ];

  const loadFeedback = async () => {
    setFeedbackLoading(true);
    try { const r = await getFeedback(); setAiFeedback(r.data?.analysis || 'No analysis'); }
    catch { toast.error('Feedback unavailable'); }
    setFeedbackLoading(false);
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            <LineChartIcon className="w-6 h-6 text-blue-400"/> Analytics
          </h1>
          <p className="text-slate-400 text-sm mt-1">
            Portfolio metrics · Market regime · Monte Carlo · Margin calculator · Backup
          </p>
        </div>
        <button onClick={loadFeedback} disabled={feedbackLoading} className="btn-ghost flex items-center gap-2">
          {feedbackLoading?<div className="spinner w-4 h-4"/>:<Brain className="w-4 h-4"/>}AI Analysis
        </button>
      </div>

      {aiFeedback&&(
        <div className="card border-purple-500/30 bg-purple-500/5 animate-fade-in">
          <div className="flex items-start gap-3">
            <Brain className="w-5 h-5 text-purple-400 flex-shrink-0 mt-0.5"/>
            <div>
              <h3 className="text-white font-semibold mb-2">AI Performance Analysis</h3>
              <p className="text-slate-300 text-sm leading-relaxed whitespace-pre-wrap">{aiFeedback}</p>
            </div>
          </div>
        </div>
      )}

      <div className="flex border-b border-slate-700 overflow-x-auto">
        {tabs.map(t=>(
          <button key={t.id} onClick={()=>setTab(t.id)}
            className={`px-5 py-3 text-sm font-medium whitespace-nowrap transition-all ${tab===t.id?'text-blue-400 border-b-2 border-blue-400':'text-slate-400 hover:text-white'}`}>
            {t.label}
          </button>
        ))}
      </div>

      {tab==='metrics'          && <MetricsTab/>}
      {tab==='monte_carlo'      && <MonteCarloTab/>}
      {tab==='backtest_history' && <BacktestHistoryTab/>}
      {tab==='regime'           && <RegimeAlertsTab/>}
      {tab==='correlation'      && <CorrelationTab/>}
      {tab==='system'           && <SystemTab/>}
    </div>
  );
}
