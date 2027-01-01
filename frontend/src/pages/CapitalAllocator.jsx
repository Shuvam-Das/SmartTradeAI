import React, { useState } from 'react';
import { Wallet, Scale, ShieldCheck, RefreshCw } from 'lucide-react';
import toast from 'react-hot-toast';
import { allocateCapitalPlan, getPortfolioRebalance, getQuantRiskAnalytics } from '../services/api';

const PRESET_BUDGETS = [2000, 3000, 10000, 25000, 50000, 100000];

export default function CapitalAllocator() {
  const [budget, setBudget] = useState(10000);
  const [horizon, setHorizon] = useState('ALL');
  const [maxStocks, setMaxStocks] = useState(4);
  const [plan, setPlan] = useState(null);
  const [rebalance, setRebalance] = useState(null);
  const [risk, setRisk] = useState(null);
  const [loading, setLoading] = useState('');

  const handleAllocate = async () => {
    setLoading('allocate');
    try {
      const res = await allocateCapitalPlan(Number(budget), horizon, Number(maxStocks));
      setPlan(res.data);
      toast.success('Capital allocation plan generated');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Allocation failed');
    } finally {
      setLoading('');
    }
  };

  const handleRebalance = async () => {
    setLoading('rebalance');
    try {
      const [rebRes, riskRes] = await Promise.all([
        getPortfolioRebalance(25, 35),
        getQuantRiskAnalytics(),
      ]);
      setRebalance(rebRes.data);
      setRisk(riskRes.data);
      toast.success('Rebalance & VaR diagnostics loaded');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Diagnostics failed');
    } finally {
      setLoading('');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white flex items-center gap-2">
          <Wallet className="w-6 h-6 text-emerald-400" />
          Smart Capital Allocator &amp; Rebalancer
        </h1>
        <p className="text-sm text-slate-400 mt-1">
          Whole-share allocation plans inside your budget with sector diversification, Indian brokerage estimates, 95% 1-Day VaR &amp; rebalance flags.
        </p>
      </div>

      {/* Allocator Controls */}
      <div className="glass rounded-xl p-5 border border-slate-800 space-y-4">
        <div className="flex flex-wrap gap-2">
          {PRESET_BUDGETS.map(amt => (
            <button
              key={amt}
              onClick={() => setBudget(amt)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                Number(budget) === amt
                  ? 'bg-emerald-600/20 text-emerald-400 border-emerald-500/40'
                  : 'bg-slate-900 text-slate-400 border-slate-700 hover:text-white'
              }`}
            >
              ₹{amt.toLocaleString('en-IN')}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-4 gap-4 items-end">
          <div>
            <label className="block text-xs text-slate-400 mb-1">Budget (₹, 0 = Zerodha Cash)</label>
            <input type="number" value={budget} onChange={e => setBudget(e.target.value)} className="input w-full" />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Horizon</label>
            <select value={horizon} onChange={e => setHorizon(e.target.value)} className="input w-full">
              <option value="ALL">All Horizons</option>
              <option value="SHORT_TERM">Short Term</option>
              <option value="LONG_TERM">Long Term</option>
            </select>
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Max Stocks</label>
            <input type="number" min={1} max={15} value={maxStocks} onChange={e => setMaxStocks(e.target.value)} className="input w-full" />
          </div>
          <div className="flex gap-2">
            <button
              onClick={handleAllocate}
              disabled={loading === 'allocate'}
              className="flex-1 px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-medium flex items-center justify-center gap-2"
            >
              {loading === 'allocate' ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Wallet className="w-4 h-4" />}
              Allocate
            </button>
            <button
              onClick={handleRebalance}
              disabled={loading === 'rebalance'}
              className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-sm font-medium flex items-center gap-2"
            >
              <Scale className="w-4 h-4" />
              Audit
            </button>
          </div>
        </div>
      </div>

      {/* Allocation Table */}
      {plan && (
        <div className="glass rounded-xl p-5 border border-slate-800 space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
              <div className="text-xs text-slate-400">Budget</div>
              <div className="text-lg font-bold text-white font-mono">₹{Number(plan.budget_inr || 0).toLocaleString('en-IN')}</div>
            </div>
            <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
              <div className="text-xs text-slate-400">Allocated</div>
              <div className="text-lg font-bold text-emerald-400 font-mono">₹{Number(plan.allocated_inr || 0).toLocaleString('en-IN')}</div>
            </div>
            <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
              <div className="text-xs text-slate-400">Remaining Cash</div>
              <div className="text-lg font-bold text-blue-400 font-mono">₹{Number(plan.remaining_cash_inr || 0).toLocaleString('en-IN')}</div>
            </div>
          </div>

          {Array.isArray(plan.allocations) && plan.allocations.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-sm text-left">
                <thead className="text-xs text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="py-2 pr-4">Symbol</th>
                    <th className="py-2 pr-4">Sector</th>
                    <th className="py-2 pr-4">Qty</th>
                    <th className="py-2 pr-4">Price</th>
                    <th className="py-2 pr-4">Allocated</th>
                    <th className="py-2 pr-4">Est. Fees</th>
                    <th className="py-2 pr-4">Stop-Loss</th>
                    <th className="py-2 pr-4">Target</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {plan.allocations.map((a, idx) => (
                    <tr key={a.symbol || idx}>
                      <td className="py-2 pr-4 font-semibold text-white">{a.symbol}</td>
                      <td className="py-2 pr-4 text-xs text-slate-400">{a.sector || '—'}</td>
                      <td className="py-2 pr-4 font-mono text-white">{a.quantity}</td>
                      <td className="py-2 pr-4 font-mono text-slate-300">₹{Number(a.price || 0).toFixed(2)}</td>
                      <td className="py-2 pr-4 font-mono text-emerald-400">₹{Number(a.allocated_inr ?? a.total_cost ?? a.cost ?? 0).toFixed(2)}</td>
                      <td className="py-2 pr-4 font-mono text-amber-400">₹{Number(a.est_charges_inr || 0).toFixed(2)}</td>
                      <td className="py-2 pr-4 font-mono text-red-400">₹{Number(a.stop_loss || 0).toFixed(2)}</td>
                      <td className="py-2 pr-4 font-mono text-blue-400">₹{Number(a.target || 0).toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-sm text-slate-400">{plan.note || 'No affordable buy candidates matched your criteria.'}</p>
          )}
        </div>
      )}

      {(rebalance || risk) && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="glass rounded-xl p-5 border border-slate-800">
            <h2 className="text-base font-semibold text-white mb-3 flex items-center gap-2">
              <Scale className="w-4 h-4 text-amber-400" /> Rebalance Recommendations
            </h2>
            <pre className="text-xs bg-slate-950/80 border border-slate-800 rounded-lg p-3 overflow-auto max-h-64 text-slate-300 font-mono">
              {JSON.stringify(rebalance, null, 2)}
            </pre>
          </div>
          <div className="glass rounded-xl p-5 border border-slate-800">
            <h2 className="text-base font-semibold text-white mb-3 flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-blue-400" /> Risk Analytics &amp; VaR
            </h2>
            <pre className="text-xs bg-slate-950/80 border border-slate-800 rounded-lg p-3 overflow-auto max-h-64 text-slate-300 font-mono">
              {JSON.stringify(risk, null, 2)}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
