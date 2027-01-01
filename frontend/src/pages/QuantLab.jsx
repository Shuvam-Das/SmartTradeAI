import React, { useState } from 'react';
import { Sparkles, Radar, Brain, TrendingUp, RefreshCw, Play, Award } from 'lucide-react';
import toast from 'react-hot-toast';
import {
  getQuantScanner,
  autoGenerateQuantStrategy,
  rankQuantStrategies,
  trainMlEvaluator,
  getNewsSentiment,
} from '../services/api';

const REGIME_COLORS = {
  BULLISH_TREND: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
  BEARISH_TREND: 'bg-red-500/15 text-red-400 border-red-500/30',
  SIDEWAYS: 'bg-amber-500/15 text-amber-400 border-amber-500/30',
  LOW_VOLATILITY: 'bg-blue-500/15 text-blue-400 border-blue-500/30',
  HIGH_VOLATILITY: 'bg-purple-500/15 text-purple-400 border-purple-500/30',
};

export default function QuantLab() {
  const [symbol, setSymbol] = useState('RELIANCE.NS');
  const [minScore, setMinScore] = useState(0);
  const [scanResults, setScanResults] = useState([]);
  const [autoStrat, setAutoStrat] = useState(null);
  const [rankings, setRankings] = useState([]);
  const [mlResult, setMlResult] = useState(null);
  const [news, setNews] = useState(null);
  const [loading, setLoading] = useState('');

  const runAction = async (key, fn, onSuccess) => {
    setLoading(key);
    try {
      const res = await fn();
      onSuccess(res.data);
    } catch (err) {
      toast.error(err.response?.data?.detail || `Failed to run ${key}`);
    } finally {
      setLoading('');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            <Sparkles className="w-6 h-6 text-purple-400" />
            QuantPulse Research Lab
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Multi-factor stock scanner, Auto-Strategy Synthesizer, walk-forward validation, ML probability calibration &amp; RSS sentiment.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <input
            value={symbol}
            onChange={e => setSymbol(e.target.value.toUpperCase())}
            className="input w-40 text-sm"
            placeholder="RELIANCE.NS"
          />
          <button
            onClick={() => runAction('scanner', () => getQuantScanner(minScore), d => {
              setScanResults(Array.isArray(d) ? d : d.results || d.items || []);
              toast.success('Multi-factor scan complete');
            })}
            disabled={loading === 'scanner'}
            className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-sm font-medium flex items-center gap-2"
          >
            {loading === 'scanner' ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Radar className="w-4 h-4" />}
            Scan Universe
          </button>
        </div>
      </div>

      {/* Quick Action Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <button
          onClick={() => runAction('auto', () => autoGenerateQuantStrategy(symbol), d => {
            setAutoStrat(d);
            toast.success(`Synthesized strategy for ${symbol}`);
          })}
          className="glass rounded-xl p-4 text-left hover:border-purple-500/40 transition-all border border-slate-800"
        >
          <div className="flex items-center justify-between mb-2">
            <Sparkles className="w-5 h-5 text-purple-400" />
            {loading === 'auto' && <RefreshCw className="w-4 h-4 animate-spin text-purple-400" />}
          </div>
          <div className="font-semibold text-white text-sm">Auto-Strategy Synthesizer</div>
          <div className="text-xs text-slate-400 mt-1">Generate optimal rule set from regime &amp; indicators</div>
        </button>

        <button
          onClick={() => runAction('rank', () => rankQuantStrategies(symbol), d => {
            setRankings(Array.isArray(d) ? d : d.rankings || d.strategies || []);
            toast.success('Walk-forward ranking updated');
          })}
          className="glass rounded-xl p-4 text-left hover:border-emerald-500/40 transition-all border border-slate-800"
        >
          <div className="flex items-center justify-between mb-2">
            <Award className="w-5 h-5 text-emerald-400" />
            {loading === 'rank' && <RefreshCw className="w-4 h-4 animate-spin text-emerald-400" />}
          </div>
          <div className="font-semibold text-white text-sm">Walk-Forward Ranking</div>
          <div className="text-xs text-slate-400 mt-1">Out-of-sample strategy ranking penalizing overfitting</div>
        </button>

        <button
          onClick={() => runAction('ml', () => trainMlEvaluator(symbol), d => {
            setMlResult(d);
            toast.success('ML evaluation complete');
          })}
          className="glass rounded-xl p-4 text-left hover:border-blue-500/40 transition-all border border-slate-800"
        >
          <div className="flex items-center justify-between mb-2">
            <Brain className="w-5 h-5 text-blue-400" />
            {loading === 'ml' && <RefreshCw className="w-4 h-4 animate-spin text-blue-400" />}
          </div>
          <div className="font-semibold text-white text-sm">ML Calibration</div>
          <div className="text-xs text-slate-400 mt-1">Train &amp; inspect ROC-AUC &amp; Brier score</div>
        </button>

        <button
          onClick={() => runAction('news', () => getNewsSentiment(10), d => {
            setNews(d);
            toast.success('RSS sentiment refreshed');
          })}
          className="glass rounded-xl p-4 text-left hover:border-amber-500/40 transition-all border border-slate-800"
        >
          <div className="flex items-center justify-between mb-2">
            <TrendingUp className="w-5 h-5 text-amber-400" />
            {loading === 'news' && <RefreshCw className="w-4 h-4 animate-spin text-amber-400" />}
          </div>
          <div className="font-semibold text-white text-sm">RSS News Sentiment</div>
          <div className="text-xs text-slate-400 mt-1">Live Indian market headline polarity score</div>
        </button>
      </div>

      {/* Scanner Results */}
      <div className="glass rounded-xl p-5 border border-slate-800">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-base font-semibold text-white">Multi-Factor Scanner ({scanResults.length})</h2>
          <label className="text-xs text-slate-400 flex items-center gap-2 whitespace-nowrap">
            Min Score
            <input
              type="number"
              min={0}
              max={100}
              value={minScore}
              onChange={e => setMinScore(Number(e.target.value) || 0)}
              className="input w-20 py-1 px-2 text-xs"
            />
          </label>
        </div>
        {scanResults.length === 0 ? (
          <p className="text-sm text-slate-500">Click <strong className="text-slate-300">Scan Universe</strong> to score Trend, Momentum, Volume, Volatility &amp; Market Regime.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="text-xs text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2 pr-4">Symbol</th>
                  <th className="py-2 pr-4">Price</th>
                  <th className="py-2 pr-4">Score</th>
                  <th className="py-2 pr-4">Signal</th>
                  <th className="py-2 pr-4">Regime</th>
                  <th className="py-2 pr-4">Horizon</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {scanResults.map((row, idx) => (
                  <tr key={row.symbol || idx} className="hover:bg-slate-800/40">
                    <td className="py-2.5 pr-4 font-medium text-white">{row.symbol}</td>
                    <td className="py-2.5 pr-4 font-mono text-slate-300">₹{Number(row.current_price || row.price || 0).toFixed(2)}</td>
                    <td className="py-2.5 pr-4 font-mono text-blue-400">{Number(row.composite_score || row.score || 0).toFixed(1)}</td>
                    <td className="py-2.5 pr-4">
                      <span className={`px-2 py-0.5 rounded-full text-xs border ${
                        String(row.candidate_signal || row.signal).includes('BUY')
                          ? 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30'
                          : String(row.candidate_signal || row.signal).includes('SELL')
                          ? 'bg-red-500/15 text-red-400 border-red-500/30'
                          : 'bg-slate-700/40 text-slate-300 border-slate-600/40'
                      }`}>
                        {row.candidate_signal || row.signal || 'HOLD'}
                      </span>
                    </td>
                    <td className="py-2.5 pr-4">
                      <span className={`px-2 py-0.5 rounded-full text-xs border ${REGIME_COLORS[row.market_regime] || 'bg-slate-700/40 text-slate-300 border-slate-700'}`}>
                        {row.market_regime || row.regime || 'UNKNOWN'}
                      </span>
                    </td>
                    <td className="py-2.5 pr-4 text-xs text-slate-400">{row.horizon || 'SWING'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Results Panels */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="glass rounded-xl p-5 border border-slate-800">
          <h2 className="text-base font-semibold text-white mb-3 flex items-center gap-2">
            <Play className="w-4 h-4 text-purple-400" /> Auto-Synthesized Strategy
          </h2>
          {!autoStrat ? (
            <p className="text-sm text-slate-500">Run the synthesizer for <span className="text-slate-300">{symbol}</span> to inspect generated parameters and backtest metrics.</p>
          ) : (
            <pre className="text-xs bg-slate-950/80 border border-slate-800 rounded-lg p-3 overflow-auto max-h-72 text-slate-300 font-mono">
              {JSON.stringify(autoStrat, null, 2)}
            </pre>
          )}
        </div>

        <div className="glass rounded-xl p-5 border border-slate-800">
          <h2 className="text-base font-semibold text-white mb-3 flex items-center gap-2">
            <Brain className="w-4 h-4 text-blue-400" /> ML Evaluation &amp; Walk-Forward
          </h2>
          {!mlResult && rankings.length === 0 ? (
            <p className="text-sm text-slate-500">Trigger <strong className="text-slate-300">ML Calibration</strong> or <strong className="text-slate-300">Walk-Forward Ranking</strong> above.</p>
          ) : (
            <div className="space-y-3">
              {mlResult && (
                <pre className="text-xs bg-slate-950/80 border border-slate-800 rounded-lg p-3 overflow-auto max-h-40 text-blue-200 font-mono">
                  {JSON.stringify(mlResult, null, 2)}
                </pre>
              )}
              {rankings.length > 0 && (
                <pre className="text-xs bg-slate-950/80 border border-slate-800 rounded-lg p-3 overflow-auto max-h-40 text-emerald-200 font-mono">
                  {JSON.stringify(rankings.slice(0, 6), null, 2)}
                </pre>
              )}
            </div>
          )}
        </div>
      </div>

      {news && (
        <div className="glass rounded-xl p-5 border border-slate-800">
          <h2 className="text-base font-semibold text-white mb-3">RSS News Sentiment</h2>
          <pre className="text-xs bg-slate-950/80 border border-slate-800 rounded-lg p-3 overflow-auto max-h-60 text-slate-300 font-mono">
            {JSON.stringify(news, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}
