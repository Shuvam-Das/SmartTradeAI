import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { BookOpen, TrendingUp, TrendingDown, BarChart2, Calendar } from 'lucide-react';
import { BarChart, Bar, Cell, XAxis, YAxis, Tooltip, ResponsiveContainer, PieChart, Pie, Legend } from 'recharts';
import { getPortfolioHistory, getTradeHistory, getSystemStatus } from '../services/api';

const fmtINR = v => `₹${(v || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;

export default function Reports() {
  const { data: history = [] } = useQuery({ queryKey: ['history'], queryFn: () => getPortfolioHistory().then(r => r.data || []) });
  const { data: trades = [] } = useQuery({ queryKey: ['tradeHistory'], queryFn: () => getTradeHistory().then(r => r.data || []) });
  const { data: status } = useQuery({ queryKey: ['status'], queryFn: () => getSystemStatus().then(r => r.data), refetchInterval: 5000 });

  const wins = trades.filter(t => parseFloat(t.pnl || 0) > 0);
  const losses = trades.filter(t => parseFloat(t.pnl || 0) <= 0);
  const totalPnl = trades.reduce((s, t) => s + parseFloat(t.pnl || 0), 0);
  const avgWin = wins.length ? wins.reduce((s, t) => s + parseFloat(t.pnl || 0), 0) / wins.length : 0;
  const avgLoss = losses.length ? losses.reduce((s, t) => s + parseFloat(t.pnl || 0), 0) / losses.length : 0;
  const winRate = trades.length ? (wins.length / trades.length * 100).toFixed(1) : 0;
  const profitFactor = Math.abs(avgLoss) > 0 ? (avgWin / Math.abs(avgLoss)).toFixed(2) : 'N/A';

  // Monthly P&L
  const monthly = trades.reduce((acc, t) => {
    const m = (t.closed_at || '').slice(0, 7);
    if (!m) return acc;
    acc[m] = (acc[m] || 0) + parseFloat(t.pnl || 0);
    return acc;
  }, {});
  const monthlyData = Object.entries(monthly).sort(([a],[b]) => a.localeCompare(b)).map(([month, pnl]) => ({ month, pnl }));

  // Symbol performance
  const bySymbol = trades.reduce((acc, t) => {
    acc[t.symbol] = (acc[t.symbol] || 0) + parseFloat(t.pnl || 0);
    return acc;
  }, {});
  const symbolData = Object.entries(bySymbol).sort(([,a],[,b]) => b - a).slice(0, 8).map(([sym, pnl]) => ({ sym, pnl }));

  // Pie: Win vs Loss
  const pieData = [
    { name: 'Wins', value: wins.length, fill: '#22c55e' },
    { name: 'Losses', value: losses.length, fill: '#ef4444' },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white flex items-center gap-2">
          <BookOpen className="w-6 h-6 text-blue-400" /> Reports & Analytics
        </h1>
        <p className="text-slate-400 text-sm mt-1">Performance metrics, P&L breakdown, system activity</p>
      </div>

      {/* Key Metrics */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
        {[
          { label: 'Total P&L', value: fmtINR(totalPnl), pos: totalPnl >= 0 },
          { label: 'Win Rate', value: `${winRate}%`, pos: winRate > 50 },
          { label: 'Avg Win', value: fmtINR(avgWin), pos: true },
          { label: 'Avg Loss', value: fmtINR(avgLoss), pos: false },
          { label: 'Profit Factor', value: profitFactor, pos: parseFloat(profitFactor) > 1 },
        ].map((m, i) => (
          <div key={i} className="card text-center">
            <div className={`text-2xl font-bold ${m.pos ? 'text-green-400' : 'text-red-400'}`}>{m.value}</div>
            <div className="text-slate-400 text-xs mt-1">{m.label}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        {/* Monthly P&L */}
        <div className="xl:col-span-2 card">
          <h3 className="text-white font-semibold mb-4 flex items-center gap-2">
            <Calendar className="w-4 h-4 text-blue-400" /> Monthly P&L
          </h3>
          {monthlyData.length > 0 ? (
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={monthlyData}>
                <XAxis dataKey="month" tick={{ fill: '#64748b', fontSize: 10 }} tickFormatter={m => m.slice(5)} />
                <YAxis tick={{ fill: '#64748b', fontSize: 10 }} tickFormatter={v => `₹${(v/1000).toFixed(0)}k`} />
                <Tooltip contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8 }} formatter={v => [fmtINR(v), 'Monthly P&L']} />
                <Bar dataKey="pnl" radius={[4,4,0,0]}>
                  {monthlyData.map((d,i) => <Cell key={i} fill={d.pnl >= 0 ? '#22c55e' : '#ef4444'} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          ) : <p className="text-slate-500 text-center py-8">No trade data yet</p>}
        </div>

        {/* Win/Loss Pie */}
        <div className="card flex flex-col">
          <h3 className="text-white font-semibold mb-4">Win vs Loss</h3>
          {trades.length > 0 ? (
            <ResponsiveContainer width="100%" height={200}>
              <PieChart>
                <Pie data={pieData} innerRadius={50} outerRadius={80} dataKey="value">
                  {pieData.map((e, i) => <Cell key={i} fill={e.fill} />)}
                </Pie>
                <Legend />
                <Tooltip contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8 }} />
              </PieChart>
            </ResponsiveContainer>
          ) : <p className="text-slate-500 text-center py-8">No data</p>}
        </div>
      </div>

      {/* Symbol P&L */}
      {symbolData.length > 0 && (
        <div className="card">
          <h3 className="text-white font-semibold mb-4 flex items-center gap-2">
            <BarChart2 className="w-4 h-4 text-purple-400" /> P&L by Symbol
          </h3>
          <ResponsiveContainer width="100%" height={200}>
            <BarChart data={symbolData} layout="vertical">
              <XAxis type="number" tick={{ fill: '#64748b', fontSize: 11 }} tickFormatter={v => `₹${v}`} />
              <YAxis type="category" dataKey="sym" tick={{ fill: '#94a3b8', fontSize: 12 }} width={80} />
              <Tooltip contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8 }} formatter={v => [fmtINR(v), 'P&L']} />
              <Bar dataKey="pnl" radius={[0,4,4,0]}>
                {symbolData.map((d,i) => <Cell key={i} fill={d.pnl >= 0 ? '#22c55e' : '#ef4444'} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* System Activity Log */}
      {status?.recent_logs?.length > 0 && (
        <div className="card">
          <h3 className="text-white font-semibold mb-3">System Activity Log</h3>
          <div className="space-y-1 max-h-64 overflow-y-auto bg-slate-900/60 rounded-lg p-3">
            {(status.recent_logs || []).slice().reverse().map((log, i) => (
              <div key={i} className="text-slate-400 text-xs font-mono">{log}</div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
