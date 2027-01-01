import React, { useState } from 'react';
import { ClipboardCheck, Calculator, Copy, ShieldAlert, RefreshCw } from 'lucide-react';
import toast from 'react-hot-toast';
import { estimateIndianBrokerage, generateTradeTicket } from '../services/api';

export default function TradeTicket() {
  const [form, setForm] = useState({
    symbol: 'RELIANCE.NS',
    signal_type: 'BUY',
    entry: 2950,
    stop_loss: 2850,
    target: 3150,
    quantity: 10,
    is_intraday: false,
    atr: 0,
  });
  const [fees, setFees] = useState(null);
  const [ticket, setTicket] = useState(null);
  const [loading, setLoading] = useState('');

  const handleEstimateFees = async () => {
    setLoading('fees');
    try {
      const res = await estimateIndianBrokerage({
        price: Number(form.entry),
        quantity: Number(form.quantity),
        side: form.signal_type === 'SELL' ? 'SELL' : 'BUY',
        is_intraday: form.is_intraday,
      });
      setFees(res.data);
      toast.success('Indian brokerage & regulatory charges calculated');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Fee calculation failed');
    } finally {
      setLoading('');
    }
  };

  const handleGenerateTicket = async () => {
    setLoading('ticket');
    try {
      const res = await generateTradeTicket({
        symbol: form.symbol,
        signal_type: form.signal_type,
        entry: Number(form.entry),
        stop_loss: Number(form.stop_loss),
        target: Number(form.target),
        atr: Number(form.atr) || 0,
      });
      setTicket(res.data);
      if (res.data.approved) {
        toast.success('Manual Trade Ticket staged (NOT executed)');
      } else {
        toast.error(res.data.reason || 'Ticket rejected by risk rules');
      }
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Ticket generation failed');
    } finally {
      setLoading('');
    }
  };

  const copyTicket = () => {
    if (ticket?.ticket_text) {
      navigator.clipboard.writeText(ticket.ticket_text);
      toast.success('Ticket copied to clipboard');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white flex items-center gap-2">
          <ClipboardCheck className="w-6 h-6 text-blue-400" />
          Human-in-the-Loop Trade Ticket &amp; Brokerage Calculator
        </h1>
        <p className="text-sm text-slate-400 mt-1">
          Stage risk-sized manual trade tickets and inspect exact Indian Brokerage, STT, GST, SEBI turnover, Stamp Duty &amp; slippage before placing any order.
        </p>
      </div>

      <div className="flex items-center gap-3 p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-300 text-xs">
        <ShieldAlert className="w-4 h-4 flex-shrink-0" />
        <span>
          <strong>Safety Guarantee:</strong> Staging a Manual Trade Ticket <em>never</em> submits an automated live broker order to Zerodha Kite.
        </span>
      </div>

      <div className="glass rounded-xl p-5 border border-slate-800 space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div>
            <label className="block text-xs text-slate-400 mb-1">Symbol</label>
            <input value={form.symbol} onChange={e => setForm({ ...form, symbol: e.target.value.toUpperCase() })} className="input w-full" />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Side</label>
            <select value={form.signal_type} onChange={e => setForm({ ...form, signal_type: e.target.value })} className="input w-full">
              <option value="BUY">BUY</option>
              <option value="SELL">SELL</option>
            </select>
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Entry Price (₹)</label>
            <input type="number" step="0.05" value={form.entry} onChange={e => setForm({ ...form, entry: e.target.value })} className="input w-full" />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Quantity (for Fee Calc)</label>
            <input type="number" min={1} value={form.quantity} onChange={e => setForm({ ...form, quantity: e.target.value })} className="input w-full" />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Stop-Loss (₹)</label>
            <input type="number" step="0.05" value={form.stop_loss} onChange={e => setForm({ ...form, stop_loss: e.target.value })} className="input w-full" />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Target (₹)</label>
            <input type="number" step="0.05" value={form.target} onChange={e => setForm({ ...form, target: e.target.value })} className="input w-full" />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">ATR (0 = auto 1.5%)</label>
            <input type="number" step="0.1" value={form.atr} onChange={e => setForm({ ...form, atr: e.target.value })} className="input w-full" />
          </div>
          <div className="flex items-end pb-2">
            <label className="flex items-center gap-2 text-sm text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={form.is_intraday}
                onChange={e => setForm({ ...form, is_intraday: e.target.checked })}
                className="rounded border-slate-700"
              />
              Intraday (MIS)
            </label>
          </div>
        </div>

        <div className="flex flex-wrap gap-3 pt-2">
          <button
            onClick={handleGenerateTicket}
            disabled={loading === 'ticket'}
            className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-sm font-medium flex items-center gap-2"
          >
            {loading === 'ticket' ? <RefreshCw className="w-4 h-4 animate-spin" /> : <ClipboardCheck className="w-4 h-4" />}
            Generate Risk-Sized Ticket
          </button>
          <button
            onClick={handleEstimateFees}
            disabled={loading === 'fees'}
            className="px-4 py-2 rounded-lg bg-emerald-600/20 hover:bg-emerald-600/30 border border-emerald-500/40 text-emerald-300 text-sm font-medium flex items-center gap-2"
          >
            {loading === 'fees' ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Calculator className="w-4 h-4" />}
            Estimate Indian Charges
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Manual Trade Ticket */}
        <div className="glass rounded-xl p-5 border border-slate-800 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-white">Staged Manual Ticket</h2>
            {ticket?.ticket_text && (
              <button onClick={copyTicket} className="text-xs text-blue-400 hover:text-blue-300 flex items-center gap-1">
                <Copy className="w-3.5 h-3.5" /> Copy
              </button>
            )}
          </div>
          {!ticket ? (
            <p className="text-sm text-slate-500">Click <strong className="text-slate-300">Generate Risk-Sized Ticket</strong> to run pre-trade risk checks and size your order.</p>
          ) : ticket.approved ? (
            <>
              <pre className="text-xs bg-slate-950 border border-emerald-500/30 rounded-lg p-4 text-emerald-300 font-mono whitespace-pre-wrap">
                {ticket.ticket_text}
              </pre>
              {ticket.zerodha_note && <p className="text-xs text-amber-300">{ticket.zerodha_note}</p>}
            </>
          ) : (
            <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm">
              Rejected: {ticket.reason}
            </div>
          )}
        </div>

        {/* Indian Brokerage Breakdown */}
        <div className="glass rounded-xl p-5 border border-slate-800 space-y-3">
          <h2 className="text-base font-semibold text-white">Exact Indian Charge Breakdown</h2>
          {!fees ? (
            <p className="text-sm text-slate-500">Click <strong className="text-slate-300">Estimate Indian Charges</strong> to compute Brokerage, STT, NSE Turnover, SEBI, Stamp Duty &amp; GST.</p>
          ) : (
            <div className="space-y-2 text-sm">
              {[
                ['Turnover', fees.turnover],
                ['Brokerage', fees.brokerage],
                ['STT', fees.stt],
                ['Exchange Turnover Fee', fees.exchange_fee],
                ['SEBI Charges', fees.sebi_fee],
                ['Stamp Duty', fees.stamp_duty],
                ['GST (18%)', fees.gst],
                ['Modeled Slippage', fees.slippage_cost],
              ].map(([label, val]) => (
                <div key={label} className="flex justify-between border-b border-slate-800/70 pb-1.5">
                  <span className="text-slate-400">{label}</span>
                  <span className="font-mono text-slate-200">₹{Number(val || 0).toFixed(2)}</span>
                </div>
              ))}
              <div className="flex justify-between pt-2 text-base font-semibold">
                <span className="text-white">Total Cost</span>
                <span className="font-mono text-amber-400">₹{Number(fees.total_cost || 0).toFixed(2)}</span>
              </div>
              <div className="text-xs text-slate-400 text-right">
                Breakeven move: ₹{Number(fees.breakeven_per_share || 0).toFixed(4)} / share
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
