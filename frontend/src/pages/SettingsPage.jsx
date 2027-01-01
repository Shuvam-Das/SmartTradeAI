import React, { useState } from 'react';
import { useQuery, useMutation } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import { Settings, Shield, Zap, Bell, RefreshCw, CheckCircle, XCircle, AlertTriangle } from 'lucide-react';
import { getSystemStatus, getKiteStatus, refreshKiteToken, startTrading, stopTrading, pauseTrading, panicStop } from '../services/api';
import { useStore } from '../store';

function StatusRow({ label, ok, note }) {
  return (
    <div className="flex items-center justify-between py-3 border-b border-slate-800 last:border-0">
      <div>
        <span className="text-slate-300 text-sm">{label}</span>
        {note && <p className="text-slate-500 text-xs mt-0.5">{note}</p>}
      </div>
      {ok
        ? <CheckCircle className="w-4 h-4 text-green-400" />
        : <XCircle className="w-4 h-4 text-red-400" />
      }
    </div>
  );
}

export default function SettingsPage() {
  const { isPaperTrading } = useStore();
  const [confirmPanic, setConfirmPanic] = useState(false);

  const { data: status } = useQuery({
    queryKey: ['status'], queryFn: () => getSystemStatus().then(r => r.data), refetchInterval: 5000,
  });
  const { data: kite } = useQuery({
    queryKey: ['kiteStatus'], queryFn: () => getKiteStatus().then(r => r.data), refetchInterval: 30000,
  });

  const refreshMut = useMutation({
    mutationFn: refreshKiteToken,
    onSuccess: (r) => {
      if (r.data.success) toast.success('Token refreshed via TOTP!');
      else toast.error(r.data.message);
    },
  });
  const startMut = useMutation({ mutationFn: startTrading, onSuccess: () => toast.success('Trading started') });
  const pauseMut = useMutation({ mutationFn: pauseTrading, onSuccess: () => toast.success('Trading paused') });
  const stopMut = useMutation({ mutationFn: stopTrading, onSuccess: () => toast.success('Trading stopped') });
  const panicMut = useMutation({
    mutationFn: panicStop,
    onSuccess: (r) => {
      toast.success(`PANIC: cancelled ${r.data.cancelled} orders, exited ${r.data.exited} positions`);
      setConfirmPanic(false);
    },
    onError: () => { toast.error('Panic stop failed — check backend'); setConfirmPanic(false); }
  });

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="text-2xl font-bold text-white flex items-center gap-2">
          <Settings className="w-6 h-6 text-blue-400" /> Settings & Control
        </h1>
        <p className="text-slate-400 text-sm mt-1">System health, trading controls, Zerodha connection</p>
      </div>

      {/* Trading Controls */}
      <div className="card">
        <h2 className="text-white font-semibold mb-4 flex items-center gap-2">
          <Zap className="w-4 h-4 text-yellow-400" /> Trading Controls
        </h2>
        <div className="flex items-center gap-3 mb-4 flex-wrap">
          <button onClick={() => startMut.mutate()} disabled={startMut.isPending || status?.is_running}
            className="btn-success flex items-center gap-2">
            ▶ Start
          </button>
          <button onClick={() => pauseMut.mutate()} disabled={pauseMut.isPending || !status?.is_running}
            className="btn-ghost flex items-center gap-2">
            ⏸ Pause
          </button>
          <button onClick={() => stopMut.mutate()} disabled={stopMut.isPending || !status?.is_running}
            className="btn-ghost flex items-center gap-2">
            ⏹ Stop
          </button>
        </div>

        {/* PANIC */}
        {!confirmPanic ? (
          <button onClick={() => setConfirmPanic(true)} className="btn-danger w-full flex items-center justify-center gap-2">
            <AlertTriangle className="w-4 h-4" /> PANIC STOP — Exit All Positions
          </button>
        ) : (
          <div className="bg-red-500/10 border border-red-500/30 rounded-lg p-4">
            <p className="text-red-400 font-bold mb-3">⚠️ This will cancel ALL orders and exit ALL positions at market price. Confirm?</p>
            <div className="flex gap-3">
              <button onClick={() => panicMut.mutate()} disabled={panicMut.isPending}
                className="btn-danger flex items-center gap-2">
                {panicMut.isPending ? <div className="spinner w-4 h-4" /> : null}
                YES — PANIC EXIT
              </button>
              <button onClick={() => setConfirmPanic(false)} className="btn-ghost">Cancel</button>
            </div>
          </div>
        )}

        <div className="mt-4 text-sm text-slate-400 space-y-1">
          <div>Status: <span className={status?.is_running ? 'text-green-400' : 'text-slate-500'}>{status?.is_running ? '● Running' : '○ Stopped'}</span></div>
          <div>Mode: <span className={isPaperTrading ? 'text-yellow-400' : 'text-green-400'}>{isPaperTrading ? '📄 Paper Trading' : '💰 Live Trading'}</span></div>
          <div>Market: <span className={status?.is_market_open ? 'text-green-400' : 'text-slate-500'}>{status?.is_market_open ? '🟢 Open' : '🔴 Closed'}</span></div>
        </div>
      </div>

      {/* Zerodha Connection */}
      <div className="card">
        <h2 className="text-white font-semibold mb-4 flex items-center gap-2">
          <Shield className="w-4 h-4 text-blue-400" /> Zerodha Connection
        </h2>
        <StatusRow label="API Token Valid" ok={kite?.token_valid} note={kite?.token_valid ? 'Kite session active' : 'Login required'} />
        <StatusRow label="WebSocket (Ticker)" ok={status?.kite_websocket} note="Real-time price feed" />

        <div className="flex gap-3 mt-4">
          <button onClick={() => refreshMut.mutate()} disabled={refreshMut.isPending}
            className="btn-ghost flex items-center gap-2">
            {refreshMut.isPending ? <div className="spinner w-4 h-4" /> : <RefreshCw className="w-4 h-4" />}
            TOTP Refresh
          </button>
          <a href={`${import.meta.env.VITE_API_URL || 'http://127.0.0.1:55555'}/api/kite/login`} target="_blank" rel="noreferrer"
            className="btn-primary flex items-center gap-2">
            Manual Login →
          </a>
        </div>
      </div>

      {/* System Health */}
      <div className="card">
        <h2 className="text-white font-semibold mb-4 flex items-center gap-2">
          <Bell className="w-4 h-4 text-purple-400" /> System Health
        </h2>
        <StatusRow label="Database (SQLite)" ok={true} note={`./data/trading.db · Put in Google Drive folder for backup`} />
        <StatusRow label="Scheduler" ok={status?.scheduler ?? true} note="APScheduler — 7 market jobs active" />
        <StatusRow label="Knowledge Base" ok={true} note="ChromaDB + sentence-transformers (local)" />
        <StatusRow label="AI Agent" ok={!!status?.is_running} note="Gemini 1.5 Flash via MCP" />

        <div className="mt-4 bg-slate-900/50 rounded-lg p-3 text-xs text-slate-400 font-mono space-y-1">
          <div>API: <span className="text-white">{import.meta.env.VITE_API_URL || 'http://127.0.0.1:55555'}</span></div>
          <div>Daily P&L: <span className={parseFloat(status?.daily_pnl || 0) >= 0 ? 'text-green-400' : 'text-red-400'}>₹{parseFloat(status?.daily_pnl || 0).toFixed(2)}</span></div>
          <div>Orders Today: <span className="text-white">{status?.orders_today || 0}</span></div>
          <div>Last Scan: <span className="text-white">{status?.last_scan ? new Date(status.last_scan).toLocaleTimeString() : 'Never'}</span></div>
        </div>
      </div>

      {/* Documentation links */}
      <div className="card">
        <h2 className="text-white font-semibold mb-3">Quick Links</h2>
        <div className="grid grid-cols-2 gap-3">
          {[
            { label: 'API Documentation', url: `${import.meta.env.VITE_API_URL || 'http://127.0.0.1:55555'}/docs` },
            { label: 'Health Check', url: `${import.meta.env.VITE_API_URL || 'http://127.0.0.1:55555'}/health` },
            { label: 'Kite Login', url: `${import.meta.env.VITE_API_URL || 'http://127.0.0.1:55555'}/api/kite/login` },
            { label: 'Zerodha Dashboard', url: 'https://kite.zerodha.com' },
          ].map((l, i) => (
            <a key={i} href={l.url} target="_blank" rel="noreferrer"
              className="block text-blue-400 hover:text-blue-300 text-sm bg-slate-900/50 border border-slate-700 rounded-lg px-3 py-2 hover:border-slate-600 transition-all">
              {l.label} →
            </a>
          ))}
        </div>
      </div>
    </div>
  );
}
