import React from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Check, X, Clock, Brain, Target, Activity } from 'lucide-react';
import toast from 'react-hot-toast';

export default function ApprovalQueue() {
  const queryClient = useQueryClient();

  const { data: pendingSignals, isLoading } = useQuery({
    queryKey: ['pending-approvals'],
    queryFn: async () => {
      const res = await fetch('/api/approvals/pending', {
        headers: { Authorization: `Bearer ${localStorage.getItem('token')}` }
      });
      if (!res.ok) throw new Error('Failed to fetch pending approvals');
      return res.json();
    }
  });

  const approveMut = useMutation({
    mutationFn: async (id) => {
      const res = await fetch(`/api/approvals/${id}/approve`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${localStorage.getItem('token')}` }
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to approve');
      return data;
    },
    onSuccess: () => {
      toast.success('Strategy Approved & Live Order Placed');
      queryClient.invalidateQueries({ queryKey: ['pending-approvals'] });
    },
    onError: (e) => toast.error(`Approval failed: ${e.message}`)
  });

  const rejectMut = useMutation({
    mutationFn: async (id) => {
      const res = await fetch(`/api/approvals/${id}/reject`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${localStorage.getItem('token')}` }
      });
      if (!res.ok) throw new Error('Failed to reject');
      return res.json();
    },
    onSuccess: () => {
      toast.success('Strategy Rejected');
      queryClient.invalidateQueries({ queryKey: ['pending-approvals'] });
    }
  });

  if (isLoading) return <div className="p-8 text-center text-slate-400">Loading proposals...</div>;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Review Queue</h1>
        <p className="text-slate-400">Human-in-the-Loop required for these strategies.</p>
      </div>

      {(!pendingSignals || pendingSignals.length === 0) ? (
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-12 text-center text-slate-400">
          <Check className="w-12 h-12 text-green-500/50 mx-auto mb-4" />
          <p>No pending strategies to review.</p>
          <p className="text-sm">You are all caught up!</p>
        </div>
      ) : (
        <div className="grid gap-4">
          {pendingSignals.map((s) => (
            <div key={s.id} className="bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-lg">
              <div className="flex justify-between items-start">
                <div>
                  <div className="flex items-center gap-3 mb-2">
                    <span className={`px-2.5 py-1 rounded-md text-xs font-bold ${s.action === 'BUY' ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'}`}>
                      {s.action}
                    </span>
                    <span className="text-lg font-bold">{s.symbol}</span>
                    <span className="text-sm text-slate-400">Qty: {s.suggested_qty || 'Auto'}</span>
                  </div>
                  <div className="flex gap-4 text-xs text-slate-400 mt-3">
                    <div className="flex items-center gap-1.5"><Target className="w-3.5 h-3.5"/> Entry: ₹{s.price_at_signal}</div>
                    <div className="flex items-center gap-1.5"><Activity className="w-3.5 h-3.5"/> SL: ₹{s.suggested_sl}</div>
                    <div className="flex items-center gap-1.5"><Activity className="w-3.5 h-3.5"/> TP: ₹{s.suggested_tp}</div>
                  </div>
                </div>
                {/* Metrics */}
                <div className="text-right">
                  <div className={`text-sm font-semibold flex flex-col items-end gap-1 ${s.sim_win_rate_pct ? 'opacity-100' : 'opacity-0'}`}>
                    <div className="text-blue-400 flex items-center gap-1"><Brain className="w-4 h-4"/> Win Rate: {s.sim_win_rate_pct}%</div>
                    <div className="text-orange-400 flex items-center gap-1"><Activity className="w-4 h-4"/> Drawdown: {s.sim_max_drawdown_pct}%</div>
                  </div>
                  <div className="text-xs text-slate-500 flex items-center justify-end mt-2 gap-1">
                    <Clock className="w-3.5 h-3.5"/>
                    Proposed at: {s.created_at ? new Date(s.created_at).toLocaleTimeString() : 'Unknown'}
                  </div>
                </div>
              </div>
              
              <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="p-4 bg-slate-950 rounded-lg border border-slate-800 text-sm text-slate-300 leading-relaxed italic">
                  <div className="text-[10px] text-blue-400 font-bold uppercase mb-1 flex items-center gap-1"><Brain className="w-3 h-3"/> Generator Reasoning</div>
                  "{s.agent_reasoning || 'No specific reasoning provided.'}"
                </div>
                {s.auditor_reasoning && (
                  <div className={`p-4 bg-slate-950 rounded-lg border border-purple-500/20 text-sm leading-relaxed italic`}>
                    <div className="text-[10px] text-purple-400 font-bold uppercase mb-1 flex items-center gap-1"><Target className="w-3 h-3"/> Gemma 4 Auditor Report</div>
                    <p className="text-purple-200">"{s.auditor_reasoning}"</p>
                    <div className="mt-2 text-[10px] flex items-center justify-between">
                      <span className={`px-1.5 py-0.5 rounded ${s.validation_status === 'APPROVED' ? 'bg-green-500/10 text-green-400' : 'bg-red-500/10 text-red-400'}`}>
                        {s.validation_status}
                      </span>
                      <div className="flex gap-2">
                        <span className={`text-[10px] ${s.sentiment_score > 0.7 ? 'text-green-400' : 'text-slate-500'}`}>Sent: {(s.sentiment_score*100).toFixed(0)}%</span>
                        <span className={`text-[10px] ${s.value_score > 0.7 ? 'text-green-400' : 'text-slate-500'}`}>Val: {(s.value_score*100).toFixed(0)}%</span>
                        <span className={`text-[10px] ${s.risk_score > 0.7 ? 'text-green-400' : 'text-slate-500'}`}>Risk: {(s.risk_score*100).toFixed(0)}%</span>
                      </div>
                      <span className="text-purple-500 font-semibold">Total: {(s.consensus_score * 100).toFixed(0)}%</span>
                    </div>
                  </div>
                )}
              </div>

              <div className="mt-5 flex items-center justify-end gap-3 border-t border-slate-800 pt-4">
                <button 
                  onClick={() => rejectMut.mutate(s.id)}
                  disabled={rejectMut.isPending || approveMut.isPending}
                  className="flex items-center gap-2 px-4 py-2 border border-slate-700 bg-slate-800 hover:bg-slate-700 text-white rounded-lg transition-colors"
                >
                  <X className="w-4 h-4 text-red-400" />
                  Reject
                </button>
                <button 
                  onClick={() => approveMut.mutate(s.id)}
                  disabled={rejectMut.isPending || approveMut.isPending}
                  className="flex items-center gap-2 px-6 py-2 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-500 hover:to-indigo-500 text-white rounded-lg shadow-lg font-medium transition-all"
                >
                  <Check className="w-4 h-4" />
                  Approve & Trade Live
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
