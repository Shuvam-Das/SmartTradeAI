import React, { useState } from 'react';
import { useQuery, useMutation } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import { Search, Filter, TrendingUp, TrendingDown, Minus, RefreshCw, Eye } from 'lucide-react';
import { api } from '../services/api';

const getScreenResults = (filters = [], topN = 30) =>
  api.get('/api/screener/scan', { params: { filters, top_n: topN } });
const getMovers = () => api.get('/api/screener/movers');
const getPatterns = (exchange, symbol) => api.get(`/api/screener/patterns/${exchange}/${symbol}`);

const FILTER_PRESETS = {
  "Momentum": ["uptrend", "macd_bullish", "volume_spike"],
  "Oversold": ["rsi_oversold"],
  "Breakout": ["near_52w_high", "volume_spike"],
  "Reversal": ["rsi_oversold", "macd_bullish"],
  "Big Movers": ["big_movers"],
};

const ACTION_STYLE = {
  BUY: 'badge-green',
  SELL: 'badge-red',
  WATCH: 'badge-gray',
};

const TREND_ICON = {
  UPTREND: <TrendingUp className="w-3.5 h-3.5 text-green-400" />,
  DOWNTREND: <TrendingDown className="w-3.5 h-3.5 text-red-400" />,
  SIDEWAYS: <Minus className="w-3.5 h-3.5 text-slate-400" />,
};

const PATTERN_BIAS = {
  BULLISH: 'text-green-400', BEARISH: 'text-red-400', NEUTRAL: 'text-slate-400',
};

function MoverCard({ symbol, change_pct, ltp, direction }) {
  const isUp = direction === 'up' || change_pct > 0;
  return (
    <div className={`card glass-hover py-3 px-4 flex items-center justify-between ${isUp ? 'border-green-500/20' : 'border-red-500/20'}`}>
      <span className="text-white font-mono font-semibold text-sm">{symbol}</span>
      <div className="text-right">
        <div className="text-slate-400 text-xs">₹{ltp?.toFixed(2)}</div>
        <div className={`font-bold text-sm ${isUp ? 'pnl-positive' : 'pnl-negative'}`}>
          {isUp ? '+' : ''}{change_pct?.toFixed(2)}%
        </div>
      </div>
    </div>
  );
}

function PatternModal({ symbol, onClose }) {
  const { data, isLoading } = useQuery({
    queryKey: ['patterns', symbol],
    queryFn: () => getPatterns('NSE', symbol).then(r => r.data),
    enabled: !!symbol,
  });

  const biasBadge = { BULLISH: 'badge-green', BEARISH: 'badge-red', NEUTRAL: 'badge-gray' };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" />
      <div className="relative bg-slate-900 border border-slate-700 rounded-2xl p-6 w-full max-w-md animate-fade-in" onClick={e => e.stopPropagation()}>
        <h3 className="text-white font-bold mb-4">Candlestick Patterns — {symbol}</h3>
        {isLoading ? <div className="spinner mx-auto" /> : (
          data?.patterns?.length > 0 ? (
            <div className="space-y-3">
              {data.details?.map((d, i) => (
                <div key={i} className="bg-slate-800 rounded-lg p-3">
                  <div className="flex items-center gap-2 mb-1">
                    <span className={`badge ${biasBadge[d.bias] || 'badge-gray'}`}>{d.pattern}</span>
                    <span className="text-slate-400 text-xs">{d.strength}</span>
                  </div>
                  <p className="text-slate-400 text-xs">{d.desc}</p>
                </div>
              ))}
            </div>
          ) : <p className="text-slate-500 text-center py-4">No significant patterns detected on {symbol}</p>
        )}
        <button onClick={onClose} className="btn-ghost w-full mt-4">Close</button>
      </div>
    </div>
  );
}

export default function Screener() {
  const [selectedFilters, setSelectedFilters] = useState([]);
  const [topN, setTopN] = useState(30);
  const [scanning, setScanning] = useState(false);
  const [results, setResults] = useState(null);
  const [patternSymbol, setPatternSymbol] = useState(null);
  const [sortKey, setSortKey] = useState('momentum_score');

  const { data: movers } = useQuery({
    queryKey: ['movers'], queryFn: () => getMovers().then(r => r.data), refetchInterval: 30000,
  });

  const handleScan = async () => {
    setScanning(true);
    try {
      const res = await getScreenResults(selectedFilters, topN);
      setResults(res.data);
      toast.success(`Scanned: ${res.data.count} stocks`);
    } catch (e) {
      toast.error('Scan failed — check backend and Zerodha connection');
    } finally {
      setScanning(false);
    }
  };

  const toggleFilter = (f) =>
    setSelectedFilters(prev => prev.includes(f) ? prev.filter(x => x !== f) : [...prev, f]);

  const applyPreset = (name) => setSelectedFilters(FILTER_PRESETS[name]);

  const sortedResults = results?.results
    ? [...results.results].sort((a, b) => {
        if (sortKey === 'momentum_score') return Math.abs(b.momentum_score) - Math.abs(a.momentum_score);
        if (sortKey === 'rsi_asc') return a.rsi - b.rsi;
        if (sortKey === 'rsi_desc') return b.rsi - a.rsi;
        if (sortKey === 'change_pct') return Math.abs(b.change_pct) - Math.abs(a.change_pct);
        return 0;
      })
    : [];

  return (
    <div className="space-y-6">
      {patternSymbol && <PatternModal symbol={patternSymbol} onClose={() => setPatternSymbol(null)} />}

      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            <Search className="w-6 h-6 text-blue-400" /> Market Screener
          </h1>
          <p className="text-slate-400 text-sm mt-1">Scan Nifty500 universe · RSI, MACD, BB, Volume, Trend, Patterns</p>
        </div>
      </div>

      {/* Top movers */}
      {movers && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="card">
            <h3 className="text-green-400 font-semibold mb-3 flex items-center gap-2">
              <TrendingUp className="w-4 h-4" /> Top Gainers
            </h3>
            <div className="space-y-2">
              {(movers.gainers || []).map((m, i) => <MoverCard key={i} {...m} direction="up" />)}
            </div>
          </div>
          <div className="card">
            <h3 className="text-red-400 font-semibold mb-3 flex items-center gap-2">
              <TrendingDown className="w-4 h-4" /> Top Losers
            </h3>
            <div className="space-y-2">
              {(movers.losers || []).map((m, i) => <MoverCard key={i} {...m} direction="down" />)}
            </div>
          </div>
        </div>
      )}

      {/* Filter Panel */}
      <div className="card">
        <div className="flex items-center gap-2 mb-4">
          <Filter className="w-4 h-4 text-blue-400" />
          <h3 className="text-white font-semibold">Filters</h3>
          {selectedFilters.length > 0 && (
            <button onClick={() => setSelectedFilters([])} className="text-xs text-slate-400 hover:text-white ml-auto">
              Clear all
            </button>
          )}
        </div>

        {/* Presets */}
        <div className="flex flex-wrap gap-2 mb-4">
          {Object.keys(FILTER_PRESETS).map(preset => (
            <button key={preset} onClick={() => applyPreset(preset)}
              className="badge-blue cursor-pointer hover:bg-blue-500/30 transition-all px-3 py-1 text-xs">
              ⚡ {preset}
            </button>
          ))}
        </div>

        {/* Individual Filters */}
        <div className="flex flex-wrap gap-2">
          {Object.values(FILTER_PRESETS).flat().filter((v, i, a) => a.indexOf(v) === i).map(f => (
            <button key={f}
              onClick={() => toggleFilter(f)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition-all ${
                selectedFilters.includes(f)
                  ? 'bg-blue-600 border-blue-500 text-white'
                  : 'bg-slate-800 border-slate-700 text-slate-400 hover:text-white'
              }`}
            >
              {f.replace(/_/g, ' ')}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-4 mt-4">
          <div>
            <label className="text-slate-400 text-xs mb-1 block">Max Results</label>
            <select className="input w-24 text-sm" value={topN} onChange={e => setTopN(+e.target.value)}>
              {[20, 30, 50, 100].map(n => <option key={n}>{n}</option>)}
            </select>
          </div>
          <div>
            <label className="text-slate-400 text-xs mb-1 block">Sort By</label>
            <select className="input text-sm" value={sortKey} onChange={e => setSortKey(e.target.value)}>
              <option value="momentum_score">Momentum Score</option>
              <option value="rsi_asc">RSI (Low first)</option>
              <option value="rsi_desc">RSI (High first)</option>
              <option value="change_pct">% Change</option>
            </select>
          </div>
          <button onClick={handleScan} disabled={scanning} className="btn-primary flex items-center gap-2 mt-5">
            {scanning ? <div className="spinner w-4 h-4" /> : <RefreshCw className="w-4 h-4" />}
            {scanning ? 'Scanning…' : 'Run Scan'}
          </button>
        </div>
        {scanning && (
          <p className="text-slate-500 text-xs mt-2">First scan may take 30-60 seconds (fetching historical data for 500 stocks)…</p>
        )}
      </div>

      {/* AI Signal Highlights */}
      {results && (results.top_buys?.length > 0 || results.top_sells?.length > 0) && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {results.top_buys?.length > 0 && (
            <div className="card border-green-500/20">
              <h3 className="text-green-400 font-semibold mb-3">🟢 Top Buy Signals</h3>
              <div className="space-y-2">
                {results.top_buys.map((r, i) => (
                  <div key={i} className="flex items-center justify-between text-sm">
                    <span className="text-white font-mono font-medium">{r.symbol}</span>
                    <div className="flex items-center gap-2">
                      {TREND_ICON[r.trend]}
                      <span className="text-slate-400">RSI {r.rsi}</span>
                      <span className="text-green-400 font-bold">+{r.momentum_score}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
          {results.top_sells?.length > 0 && (
            <div className="card border-red-500/20">
              <h3 className="text-red-400 font-semibold mb-3">🔴 Top Sell Signals</h3>
              <div className="space-y-2">
                {results.top_sells.map((r, i) => (
                  <div key={i} className="flex items-center justify-between text-sm">
                    <span className="text-white font-mono font-medium">{r.symbol}</span>
                    <div className="flex items-center gap-2">
                      {TREND_ICON[r.trend]}
                      <span className="text-slate-400">RSI {r.rsi}</span>
                      <span className="text-red-400 font-bold">{r.momentum_score}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Full Results Table */}
      {sortedResults.length > 0 && (
        <div className="card p-0 overflow-hidden">
          <div className="p-4 border-b border-slate-700 flex items-center justify-between">
            <h3 className="text-white font-semibold">Scan Results — {sortedResults.length} stocks</h3>
          </div>
          <div className="table-container border-0">
            <table>
              <thead>
                <tr>
                  <th>Symbol</th><th>LTP</th><th>Chg%</th>
                  <th>RSI</th><th>MACD</th><th>BB</th>
                  <th>Trend</th><th>Vol×</th>
                  <th>Pattern</th><th>Score</th><th>Signal</th><th></th>
                </tr>
              </thead>
              <tbody>
                {sortedResults.map((r, i) => (
                  <tr key={i} className={r.action === 'BUY' ? 'bg-green-500/5' : r.action === 'SELL' ? 'bg-red-500/5' : ''}>
                    <td className="font-mono text-white font-semibold">{r.symbol}</td>
                    <td className="font-mono">₹{r.ltp?.toFixed(2)}</td>
                    <td className={r.change_pct >= 0 ? 'pnl-positive' : 'pnl-negative'}>
                      {r.change_pct >= 0 ? '+' : ''}{r.change_pct?.toFixed(2)}%
                    </td>
                    <td className={`font-mono ${r.rsi < 35 ? 'text-green-400' : r.rsi > 65 ? 'text-red-400' : 'text-slate-300'}`}>
                      {r.rsi}
                    </td>
                    <td className={`text-xs ${r.macd_signal?.includes('BULLISH') ? 'text-green-400' : r.macd_signal?.includes('BEARISH') ? 'text-red-400' : 'text-slate-400'}`}>
                      {r.macd_signal?.replace('_', ' ')}
                    </td>
                    <td className={`text-xs ${r.bb_position === 'LOWER' ? 'text-green-400' : r.bb_position === 'UPPER' ? 'text-red-400' : 'text-slate-400'}`}>
                      {r.bb_position}
                    </td>
                    <td className="flex items-center gap-1">
                      {TREND_ICON[r.trend]}
                      <span className="text-xs text-slate-400">{r.trend?.replace('_', ' ')}</span>
                    </td>
                    <td className={`text-xs font-mono ${r.volume_ratio >= 2 ? 'text-yellow-400 font-bold' : 'text-slate-400'}`}>
                      {r.volume_ratio > 0 ? `${r.volume_ratio}×` : '—'}
                    </td>
                    <td className="text-xs text-purple-400">{r.pattern || '—'}</td>
                    <td className={`font-mono font-bold ${r.momentum_score > 0 ? 'text-green-400' : r.momentum_score < 0 ? 'text-red-400' : 'text-slate-400'}`}>
                      {r.momentum_score > 0 ? '+' : ''}{r.momentum_score}
                    </td>
                    <td><span className={ACTION_STYLE[r.action]}>{r.action}</span></td>
                    <td>
                      <button onClick={() => setPatternSymbol(r.symbol)}
                        className="text-slate-500 hover:text-white transition-colors p-1 rounded">
                        <Eye className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {!results && (
        <div className="card text-center py-16">
          <Search className="w-12 h-12 text-slate-700 mx-auto mb-4" />
          <p className="text-slate-400 mb-2">Select filters and click "Run Scan" to scan Nifty500</p>
          <p className="text-slate-600 text-sm">First run fetches historical data — may take up to 60 seconds</p>
        </div>
      )}
    </div>
  );
}
