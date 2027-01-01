import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, PieChart, Pie, Cell, Legend, BarChart, Bar } from 'recharts';
import { Briefcase, TrendingUp, TrendingDown, DollarSign, BarChart2, Calendar } from 'lucide-react';
import { getPortfolioSummary, getPortfolioHistory, getTradeHistory, getHoldings } from '../services/api';

const SECTOR_COLORS = ['#3b82f6','#8b5cf6','#06b6d4','#22c55e','#f59e0b','#ef4444','#ec4899','#14b8a6'];

const fmtINR = (v) => `₹${(v || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
const fmtPct = (v) => `${(v || 0) >= 0 ? '+' : ''}${(v || 0).toFixed(2)}%`;

function PnLChart({ history }) {
  const data = (history || []).slice().reverse().map(h => ({
    date: h.date,
    pnl: parseFloat(h.pnl || 0),
    value: parseFloat(h.total_value || 0),
  }));
  if (!data.length) return <div className="text-slate-500 text-center py-8">No history yet</div>;
  const isUp = (data[data.length - 1]?.pnl || 0) >= 0;
  return (
    <ResponsiveContainer width="100%" height={220}>
      <AreaChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: 8 }}>
        <defs>
          <linearGradient id="pnlGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="5%" stopColor={isUp ? '#22c55e' : '#ef4444'} stopOpacity={0.3} />
            <stop offset="95%" stopColor={isUp ? '#22c55e' : '#ef4444'} stopOpacity={0} />
          </linearGradient>
        </defs>
        <XAxis dataKey="date" tick={{ fill: '#64748b', fontSize: 11 }} tickFormatter={d => d?.slice(5)} />
        <YAxis tick={{ fill: '#64748b', fontSize: 11 }} tickFormatter={v => `₹${(v/1000).toFixed(0)}k`} />
        <Tooltip
          contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8, color: '#fff' }}
          formatter={v => [fmtINR(v), 'Daily P&L']}
        />
        <Area type="monotone" dataKey="pnl" stroke={isUp ? '#22c55e' : '#ef4444'} fill="url(#pnlGrad)" strokeWidth={2} dot={false} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export default function Portfolio() {
  const { data: summary } = useQuery({ queryKey: ['portfolio'], queryFn: () => getPortfolioSummary().then(r => r.data), refetchInterval: 30000 });
  const { data: history = [] } = useQuery({ queryKey: ['history'], queryFn: () => getPortfolioHistory().then(r => r.data || []) });
  const { data: trades = [] } = useQuery({ queryKey: ['tradeHistory'], queryFn: () => getTradeHistory().then(r => r.data || []) });
  const { data: holdings = [] } = useQuery({ queryKey: ['holdings'], queryFn: () => getHoldings().then(r => r.data?.holdings || []) });

  // Monthly P&L bucketing
  const monthlyPnl = trades.reduce((acc, t) => {
    if (!t.closed_at) return acc;
    const month = t.closed_at?.slice(0, 7);
    acc[month] = (acc[month] || 0) + parseFloat(t.pnl || 0);
    return acc;
  }, {});
  const monthlyData = Object.entries(monthlyPnl).map(([month, pnl]) => ({ month, pnl })).sort((a,b) => a.month.localeCompare(b.month));

  // Win rate
  const totalTrades = trades.length;
  const winTrades = trades.filter(t => parseFloat(t.pnl || 0) > 0).length;
  const winRate = totalTrades ? ((winTrades / totalTrades) * 100).toFixed(1) : 0;

  const unrealPnl = parseFloat(summary?.unrealized_pnl || 0);
  const holdingsValue = holdings.reduce((s, h) => s + (parseFloat(h.last_price || 0) * parseInt(h.quantity || 0)), 0);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Portfolio</h1>
        <p className="text-slate-400 text-sm mt-1">Holdings, P&L analytics, trade history</p>
      </div>

      {/* Summary cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          { label: 'Total Value', value: fmtINR(summary?.total_value), icon: DollarSign, color: 'blue' },
          { label: 'Unrealized P&L', value: fmtINR(unrealPnl), sub: fmtPct(unrealPnl / (summary?.invested || 1) * 100), icon: unrealPnl >= 0 ? TrendingUp : TrendingDown, color: unrealPnl >= 0 ? 'green' : 'red' },
          { label: 'Cash Available', value: fmtINR(summary?.cash), icon: DollarSign, color: 'emerald' },
          { label: 'Win Rate', value: `${winRate}%`, sub: `${totalTrades} trades`, icon: BarChart2, color: 'purple' },
        ].map((c, i) => (
          <div key={i} className="card">
            <div className="flex justify-between items-start mb-2">
              <span className="text-slate-400 text-sm">{c.label}</span>
              <c.icon className={`w-4 h-4 text-${c.color}-400`} />
            </div>
            <div className="text-2xl font-bold text-white">{c.value}</div>
            {c.sub && <div className="text-xs text-slate-400 mt-1">{c.sub}</div>}
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        {/* P&L Chart */}
        <div className="xl:col-span-2 card">
          <h2 className="text-white font-semibold mb-4 flex items-center gap-2">
            <TrendingUp className="w-4 h-4 text-blue-400" /> Daily P&L (90 days)
          </h2>
          <PnLChart history={history} />
        </div>

        {/* Monthly Bar */}
        <div className="card">
          <h2 className="text-white font-semibold mb-4 flex items-center gap-2">
            <Calendar className="w-4 h-4 text-purple-400" /> Monthly P&L
          </h2>
          {monthlyData.length > 0 ? (
            <ResponsiveContainer width="100%" height={200}>
              <BarChart data={monthlyData}>
                <XAxis dataKey="month" tick={{ fill: '#64748b', fontSize: 10 }} tickFormatter={m => m.slice(5)} />
                <YAxis tick={{ fill: '#64748b', fontSize: 10 }} tickFormatter={v => `₹${(v/1000).toFixed(0)}k`} />
                <Tooltip contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8 }} formatter={v => [fmtINR(v), 'P&L']} />
                <Bar dataKey="pnl" radius={[4,4,0,0]}>
                  {monthlyData.map((d, i) => <Cell key={i} fill={d.pnl >= 0 ? '#22c55e' : '#ef4444'} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          ) : <p className="text-slate-500 text-center py-8 text-sm">No trade history yet</p>}
        </div>
      </div>

      {/* Holdings */}
      {holdings.length > 0 && (
        <div className="card p-0 overflow-hidden">
          <div className="p-4 border-b border-slate-700">
            <h2 className="text-white font-semibold flex items-center gap-2">
              <Briefcase className="w-4 h-4 text-blue-400" /> Holdings
            </h2>
          </div>
          <div className="table-container border-0">
            <table>
              <thead><tr><th>Symbol</th><th>Qty</th><th>Avg Cost</th><th>LTP</th><th>Value</th><th>P&L</th><th>P&L%</th></tr></thead>
              <tbody>
                {holdings.map((h, i) => {
                  const pnl = (parseFloat(h.last_price) - parseFloat(h.average_price)) * parseInt(h.quantity);
                  const pnlPct = (parseFloat(h.last_price) - parseFloat(h.average_price)) / parseFloat(h.average_price) * 100;
                  return (
                    <tr key={i}>
                      <td className="font-mono text-white font-medium">{h.tradingsymbol}</td>
                      <td>{h.quantity}</td>
                      <td className="font-mono">₹{parseFloat(h.average_price || 0).toFixed(2)}</td>
                      <td className="font-mono">₹{parseFloat(h.last_price || 0).toFixed(2)}</td>
                      <td className="font-mono">{fmtINR(parseFloat(h.last_price) * h.quantity)}</td>
                      <td className={`font-mono font-bold ${pnl >= 0 ? 'pnl-positive' : 'pnl-negative'}`}>{fmtINR(pnl)}</td>
                      <td className={pnlPct >= 0 ? 'pnl-positive' : 'pnl-negative'}>{fmtPct(pnlPct)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Trade History */}
      <div className="card p-0 overflow-hidden">
        <div className="p-4 border-b border-slate-700">
          <h2 className="text-white font-semibold">Trade History</h2>
        </div>
        <div className="table-container border-0">
          <table>
            <thead><tr><th>Symbol</th><th>Side</th><th>Qty</th><th>Entry</th><th>Exit</th><th>Net P&L</th><th>Date</th></tr></thead>
            <tbody>
              {trades.slice(0, 50).map((t, i) => (
                <tr key={i}>
                  <td className="font-mono text-white font-medium">{t.symbol}</td>
                  <td><span className={t.side === 'BUY' ? 'badge-green' : 'badge-red'}>{t.side}</span></td>
                  <td>{t.qty}</td>
                  <td className="font-mono">₹{parseFloat(t.entry || 0).toFixed(2)}</td>
                  <td className="font-mono">{t.exit ? `₹${parseFloat(t.exit).toFixed(2)}` : '—'}</td>
                  <td className={`font-mono font-bold ${parseFloat(t.pnl || 0) >= 0 ? 'pnl-positive' : 'pnl-negative'}`}>
                    {fmtINR(t.pnl)}
                  </td>
                  <td className="text-slate-400 text-xs">{t.closed_at?.slice(0, 10) || '—'}</td>
                </tr>
              ))}
              {trades.length === 0 && <tr><td colSpan={7} className="text-center text-slate-500 py-8">No trades yet</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
