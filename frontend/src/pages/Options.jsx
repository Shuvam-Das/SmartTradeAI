import React, { useState, useMemo } from 'react';
import { useMutation } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import {
  AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer,
  ReferenceLine, CartesianGrid
} from 'recharts';
import { TrendingUp, Zap, ChevronRight, BarChart2 } from 'lucide-react';
import { api } from '../services/api';

const buildGreeks = (data) => api.post('/api/options/greeks', data);
const buildChain  = (data) => api.post('/api/options/chain', data);
const buildStrategy = (params) => api.post('/api/options/strategy/build', null, { params });

const STRATEGIES = [
  { id: 'long_straddle', label: 'Long Straddle', desc: 'Profit from big moves. Buy ATM CE + PE' },
  { id: 'short_straddle', label: 'Short Straddle', desc: 'Profit from low volatility. Sell ATM CE + PE' },
  { id: 'long_strangle', label: 'Long Strangle', desc: 'Cheaper than straddle. Buy OTM CE + OTM PE' },
  { id: 'bull_call_spread', label: 'Bull Call Spread', desc: 'Mildly bullish. Limited risk + reward' },
  { id: 'bear_put_spread', label: 'Bear Put Spread', desc: 'Mildly bearish. Limited risk + reward' },
  { id: 'iron_condor', label: 'Iron Condor', desc: 'Range-bound. Sell strangle + buy wider strangle' },
  { id: 'covered_call', label: 'Covered Call', desc: 'Earn premium on existing holdings' },
  { id: 'protective_put', label: 'Protective Put', desc: 'Insurance for your portfolio' },
];

const greekColors = {
  delta: '#3b82f6', gamma: '#8b5cf6', theta: '#ef4444', vega: '#22c55e',
};

function GreeksPanel() {
  const [form, setForm] = useState({ spot: 1500, strike: 1500, expiry_days: 30, option_type: 'CE', iv: 18, risk_free_rate: 6.5 });
  const [greeks, setGreeks] = useState(null);
  const set = (k, v) => setForm(f => ({ ...f, [k]: +v }));

  const mutation = useMutation({
    mutationFn: () => buildGreeks(form),
    onSuccess: r => setGreeks(r.data),
    onError: () => toast.error('Greeks computation failed'),
  });

  return (
    <div className="card space-y-4">
      <h3 className="text-white font-semibold flex items-center gap-2">
        <Zap className="w-4 h-4 text-yellow-400" /> BS Greeks Calculator
      </h3>
      <div className="grid grid-cols-2 gap-3">
        {[
          { label: 'Spot ₹', key: 'spot' }, { label: 'Strike ₹', key: 'strike' },
          { label: 'Days to Expiry', key: 'expiry_days' }, { label: 'IV %', key: 'iv' },
        ].map(({ label, key }) => (
          <div key={key}>
            <label className="text-slate-400 text-xs mb-1 block">{label}</label>
            <input type="number" className="input" value={form[key]} onChange={e => set(key, e.target.value)} />
          </div>
        ))}
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Type</label>
          <select className="input" value={form.option_type} onChange={e => setForm(f => ({...f, option_type: e.target.value}))}>
            <option>CE</option><option>PE</option>
          </select>
        </div>
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Risk-Free Rate %</label>
          <input type="number" className="input" step={0.1} value={form.risk_free_rate} onChange={e => set('risk_free_rate', e.target.value)} />
        </div>
      </div>
      <button onClick={() => mutation.mutate()} disabled={mutation.isPending} className="btn-primary w-full">
        {mutation.isPending ? 'Calculating…' : 'Compute Greeks'}
      </button>

      {greeks && (
        <div className="space-y-3">
          <div className="text-center bg-slate-900/60 rounded-xl p-4">
            <div className="text-3xl font-bold text-white">₹{greeks.price}</div>
            <div className="text-slate-400 text-sm mt-1">Theoretical Premium</div>
            <div className="flex justify-center gap-4 mt-2 text-xs text-slate-500">
              <span>Intrinsic: ₹{greeks.intrinsic}</span>
              <span>Time: ₹{greeks.time_value}</span>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            {[
              { label: 'Delta', val: greeks.delta, desc: 'Price sensitivity', color: 'blue' },
              { label: 'Gamma', val: greeks.gamma, desc: 'Delta rate of change', color: 'purple' },
              { label: 'Theta', val: greeks.theta, desc: 'Daily time decay (₹)', color: 'red' },
              { label: 'Vega', val: greeks.vega, desc: 'Per 1% IV change (₹)', color: 'green' },
            ].map(g => (
              <div key={g.label} className={`bg-${g.color}-500/10 border border-${g.color}-500/20 rounded-lg p-3`}>
                <div className={`text-${g.color}-400 font-bold text-lg`}>{g.val}</div>
                <div className="text-white text-sm font-medium">{g.label}</div>
                <div className="text-slate-500 text-xs">{g.desc}</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function OptionsChainPanel() {
  const [form, setForm] = useState({ spot: 22500, atm_strike: 22500, num_strikes: 10, strike_gap: 50, expiry_days: 7, iv: 15 });
  const [chain, setChain] = useState([]);
  const set = (k, v) => setForm(f => ({ ...f, [k]: +v }));

  const mutation = useMutation({
    mutationFn: () => buildChain(form),
    onSuccess: r => setChain(r.data?.chain || []),
    onError: () => toast.error('Chain build failed'),
  });

  const atm = useMemo(() => {
    if (!chain.length) return null;
    return chain.reduce((prev, curr) =>
      Math.abs(curr.strike - form.spot) < Math.abs(prev.strike - form.spot) ? curr : prev
    );
  }, [chain, form.spot]);

  return (
    <div className="space-y-4">
      <div className="card">
        <h3 className="text-white font-semibold mb-3 flex items-center gap-2">
          <BarChart2 className="w-4 h-4 text-blue-400" /> Options Chain Builder
        </h3>
        <div className="grid grid-cols-3 gap-3">
          <div>
            <label className="text-slate-400 text-xs mb-1 block">Spot ₹</label>
            <input type="number" className="input" value={form.spot} onChange={e => set('spot', e.target.value)} />
          </div>
          <div>
            <label className="text-slate-400 text-xs mb-1 block">ATM Strike</label>
            <input type="number" className="input" value={form.atm_strike} onChange={e => set('atm_strike', e.target.value)} />
          </div>
          <div>
            <label className="text-slate-400 text-xs mb-1 block">Strike Gap</label>
            <input type="number" className="input" value={form.strike_gap} onChange={e => set('strike_gap', e.target.value)} />
          </div>
          <div>
            <label className="text-slate-400 text-xs mb-1 block">Days to Expiry</label>
            <input type="number" className="input" value={form.expiry_days} onChange={e => set('expiry_days', e.target.value)} />
          </div>
          <div>
            <label className="text-slate-400 text-xs mb-1 block">IV %</label>
            <input type="number" className="input" step={0.5} value={form.iv} onChange={e => set('iv', e.target.value)} />
          </div>
          <div>
            <label className="text-slate-400 text-xs mb-1 block">Strikes</label>
            <input type="number" className="input" value={form.num_strikes} onChange={e => set('num_strikes', e.target.value)} />
          </div>
        </div>
        <button onClick={() => mutation.mutate()} disabled={mutation.isPending} className="btn-primary w-full mt-3">
          {mutation.isPending ? 'Building…' : 'Build Chain'}
        </button>
      </div>

      {chain.length > 0 && (
        <div className="table-container">
          <table>
            <thead>
              <tr>
                <th colSpan={5} className="text-green-400 text-center">CALL (CE)</th>
                <th className="text-center bg-slate-900">Strike</th>
                <th colSpan={5} className="text-red-400 text-center">PUT (PE)</th>
              </tr>
              <tr>
                <th>Premium</th><th>Delta</th><th>Theta</th><th>Vega</th><th>IV%</th>
                <th className="bg-slate-900 text-center">—</th>
                <th>Premium</th><th>Delta</th><th>Theta</th><th>Vega</th><th>IV%</th>
              </tr>
            </thead>
            <tbody>
              {chain.map((row, i) => {
                const isAtm = atm && row.strike === atm.strike;
                return (
                  <tr key={i} className={isAtm ? 'bg-blue-500/10 font-semibold' : ''}>
                    <td className="text-green-400 font-mono">₹{row.CE?.price}</td>
                    <td className="font-mono text-xs">{row.CE?.delta}</td>
                    <td className="font-mono text-xs text-red-400">{row.CE?.theta}</td>
                    <td className="font-mono text-xs">{row.CE?.vega}</td>
                    <td className="text-xs text-slate-400">{row.CE?.iv}%</td>
                    <td className={`text-center font-bold text-sm ${isAtm ? 'text-blue-400' : 'text-white'} bg-slate-900/50`}>
                      {row.strike}
                    </td>
                    <td className="text-red-400 font-mono">₹{row.PE?.price}</td>
                    <td className="font-mono text-xs">{row.PE?.delta}</td>
                    <td className="font-mono text-xs text-red-400">{row.PE?.theta}</td>
                    <td className="font-mono text-xs">{row.PE?.vega}</td>
                    <td className="text-xs text-slate-400">{row.PE?.iv}%</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function StrategyBuilder({ spot }) {
  const [selected, setSelected] = useState('long_straddle');
  const [atm, setAtm] = useState(Math.round((spot || 22500) / 50) * 50);
  const [dte, setDte] = useState(30);
  const [iv, setIv] = useState(18);
  const [result, setResult] = useState(null);

  const mutation = useMutation({
    mutationFn: () => buildStrategy({ strategy_name: selected, spot: spot || atm, atm_strike: atm, expiry_days: dte, iv }),
    onSuccess: r => setResult(r.data),
    onError: () => toast.error('Strategy build failed'),
  });

  const maxPnl = result ? Math.max(...result.payoff.map(p => p.pnl)) : 0;
  const minPnl = result ? Math.min(...result.payoff.map(p => p.pnl)) : 0;

  return (
    <div className="space-y-4">
      <div className="card">
        <h3 className="text-white font-semibold mb-4 flex items-center gap-2">
          <TrendingUp className="w-4 h-4 text-purple-400" /> Strategy Builder
        </h3>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
          <div>
            <label className="text-slate-400 text-xs mb-1 block">ATM Strike</label>
            <input type="number" className="input" value={atm} onChange={e => setAtm(+e.target.value)} />
          </div>
          <div>
            <label className="text-slate-400 text-xs mb-1 block">Days to Expiry</label>
            <input type="number" className="input" value={dte} onChange={e => setDte(+e.target.value)} />
          </div>
          <div>
            <label className="text-slate-400 text-xs mb-1 block">IV %</label>
            <input type="number" className="input" step={0.5} value={iv} onChange={e => setIv(+e.target.value)} />
          </div>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-2 mb-4">
          {STRATEGIES.map(s => (
            <button key={s.id} onClick={() => setSelected(s.id)}
              className={`text-left p-3 rounded-lg border text-sm transition-all ${
                selected === s.id
                  ? 'border-blue-500 bg-blue-500/10 text-white'
                  : 'border-slate-700 bg-slate-800/40 text-slate-400 hover:text-white hover:border-slate-600'
              }`}
            >
              <div className="font-semibold">{s.label}</div>
              <div className="text-xs opacity-70 mt-0.5 leading-tight">{s.desc}</div>
            </button>
          ))}
        </div>

        <button onClick={() => mutation.mutate()} disabled={mutation.isPending} className="btn-primary w-full flex items-center justify-center gap-2">
          {mutation.isPending ? <div className="spinner w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
          Build Strategy
        </button>
      </div>

      {result && (
        <>
          {/* Legs */}
          <div className="card">
            <h3 className="text-white font-semibold mb-3">{result.strategy} — Legs</h3>
            <p className="text-slate-400 text-sm mb-4">{result.description}</p>
            <div className="grid grid-cols-2 gap-3 mb-4">
              <div className="bg-slate-900/60 rounded-lg p-3 text-center">
                <div className="text-white font-bold text-lg">₹{Math.abs(result.net_premium_cost).toFixed(2)}</div>
                <div className={`text-xs mt-0.5 ${result.net_premium_cost > 0 ? 'text-red-400' : 'text-green-400'}`}>
                  {result.net_premium_cost > 0 ? 'Net Debit' : 'Net Credit'}
                </div>
              </div>
              <div className="bg-slate-900/60 rounded-lg p-3 text-center">
                <div className="text-white font-bold text-lg">{result.max_profit}</div>
                <div className="text-slate-400 text-xs mt-0.5">Max Profit</div>
              </div>
            </div>
            <div className="table-container">
              <table>
                <thead><tr><th>Type</th><th>Strike</th><th>Action</th><th>Premium ₹</th></tr></thead>
                <tbody>
                  {result.legs?.map((l, i) => (
                    <tr key={i}>
                      <td><span className={l.option_type === 'CE' ? 'badge-green' : 'badge-red'}>{l.option_type}</span></td>
                      <td className="font-mono">{l.strike}</td>
                      <td><span className={l.action === 'BUY' ? 'badge-blue' : 'badge-gray'}>{l.action}</span></td>
                      <td className="font-mono">₹{l.premium?.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {result.breakevens?.length > 0 && (
              <div className="mt-3 text-sm text-slate-400">
                Breakeven{result.breakevens.length > 1 ? 's' : ''}: {result.breakevens.map(b => `₹${b}`).join(' & ')}
              </div>
            )}
          </div>

          {/* Payoff chart */}
          <div className="card">
            <h3 className="text-white font-semibold mb-3">Payoff at Expiry</h3>
            <ResponsiveContainer width="100%" height={250}>
              <AreaChart data={result.payoff} margin={{ top: 10, right: 20, bottom: 0, left: 10 }}>
                <defs>
                  <linearGradient id="payoffGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.2} />
                    <stop offset="95%" stopColor="#3b82f6" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="spot" tick={{ fill: '#64748b', fontSize: 10 }} tickFormatter={v => `₹${v}`} />
                <YAxis tick={{ fill: '#64748b', fontSize: 10 }} tickFormatter={v => `₹${v}`} />
                <Tooltip
                  contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8 }}
                  formatter={(v) => [`₹${v}`, 'P&L at Expiry']}
                />
                <ReferenceLine y={0} stroke="#475569" strokeDasharray="4 4" />
                <Area type="monotone" dataKey="pnl" stroke="#3b82f6" fill="url(#payoffGrad)"
                  strokeWidth={2} dot={false}
                  activeDot={{ r: 4, fill: '#3b82f6' }}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </>
      )}
    </div>
  );
}

export default function Options() {
  const [tab, setTab] = useState('builder');
  const tabs = [
    { id: 'builder', label: '🏗️ Strategy Builder' },
    { id: 'chain', label: '📊 Options Chain' },
    { id: 'greeks', label: '🔢 Greeks Calculator' },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Options Desk</h1>
        <p className="text-slate-400 text-sm mt-1">Strategy builder, options chain, Black-Scholes Greeks, payoff diagrams</p>
      </div>

      <div className="flex border-b border-slate-700">
        {tabs.map(t => (
          <button key={t.id} onClick={() => setTab(t.id)}
            className={`px-5 py-3 text-sm font-medium transition-all ${tab === t.id ? 'text-blue-400 border-b-2 border-blue-400' : 'text-slate-400 hover:text-white'}`}>
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'builder' && <StrategyBuilder spot={22500} />}
      {tab === 'chain' && <OptionsChainPanel />}
      {tab === 'greeks' && (
        <div className="max-w-md">
          <GreeksPanel />
        </div>
      )}
    </div>
  );
}
