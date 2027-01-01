import React, { useEffect, useState } from 'react';
import { ShieldCheck, Lock, KeyRound, Activity, Calendar, RefreshCw } from 'lucide-react';
import toast from 'react-hot-toast';
import {
  getSafetyMode,
  getSecurityStatus,
  encryptEnvFile,
  getWatchdogStatus,
  getNseCalendar,
} from '../services/api';

export default function SecurityVault() {
  const [safety, setSafety] = useState(null);
  const [vault, setVault] = useState(null);
  const [watchdog, setWatchdog] = useState(null);
  const [calendar, setCalendar] = useState(null);
  const [loading, setLoading] = useState(false);

  const loadAll = async () => {
    setLoading(true);
    try {
      const [sRes, vRes, wRes, cRes] = await Promise.allSettled([
        getSafetyMode(),
        getSecurityStatus(),
        getWatchdogStatus(),
        getNseCalendar(),
      ]);
      if (sRes.status === 'fulfilled') setSafety(sRes.value.data);
      if (vRes.status === 'fulfilled') setVault(vRes.value.data);
      if (wRes.status === 'fulfilled') setWatchdog(wRes.value.data);
      if (cRes.status === 'fulfilled') setCalendar(cRes.value.data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { loadAll(); }, []);

  const handleEncrypt = async () => {
    try {
      const res = await encryptEnvFile();
      toast.success(res.data?.message || 'Vault encryption completed');
      loadAll();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Encryption failed');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            <ShieldCheck className="w-6 h-6 text-emerald-400" />
            Security Vault &amp; Safety Locks
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Hybrid execution safety guards, Fernet AES-128-CBC + HMAC-SHA256 <code className="text-slate-200 font-mono text-xs">.env</code> encryption, system watchdog &amp; NSE market calendar.
          </p>
        </div>
        <button
          onClick={loadAll}
          disabled={loading}
          className="px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-white flex items-center gap-2"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {/* Safety Mode Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="glass rounded-xl p-4 border border-slate-800">
          <div className="text-xs text-slate-400">Execution Mode</div>
          <div className="text-xl font-bold text-emerald-400 mt-1">{safety?.execution_mode || 'PAPER'}</div>
          <div className="text-xs text-slate-500 mt-1">
            Live Lock: {safety?.live_execution_enabled ? 'UNLOCKED' : 'LOCKED (Safe)'}
          </div>
        </div>
        <div className="glass rounded-xl p-4 border border-slate-800">
          <div className="text-xs text-slate-400">Human-in-the-Loop Approval</div>
          <div className="text-xl font-bold text-blue-400 mt-1">
            {safety?.require_user_approval !== false ? 'REQUIRED' : 'AUTO'}
          </div>
          <div className="text-xs text-slate-500 mt-1">
            Quant Adapter: Read-Only
          </div>
        </div>
        <div className="glass rounded-xl p-4 border border-slate-800">
          <div className="text-xs text-slate-400 flex items-center gap-1">
            <Calendar className="w-3.5 h-3.5" /> NSE Session
          </div>
          <div className="text-xl font-bold text-white mt-1">
            {calendar?.is_open ? 'OPEN' : calendar?.session || 'CLOSED'}
          </div>
          <div className="text-xs text-slate-500 mt-1">{calendar?.reason || calendar?.date || 'IST Calendar'}</div>
        </div>
      </div>

      {/* Crypto Vault */}
      <div className="glass rounded-xl p-5 border border-slate-800 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-white flex items-center gap-2">
              <KeyRound className="w-4 h-4 text-purple-400" /> Credential Vault
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">{vault?.algorithm || 'Fernet (AES-128-CBC + HMAC-SHA256)'}</p>
          </div>
          <button
            onClick={handleEncrypt}
            className="px-4 py-2 rounded-lg bg-purple-600 hover:bg-purple-500 text-white text-xs font-semibold flex items-center gap-2"
          >
            <Lock className="w-3.5 h-3.5" />
            Encrypt Plaintext .env Keys
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {vault?.keys && Object.entries(vault.keys).map(([k, info]) => (
            <div key={k} className="p-3 rounded-lg bg-slate-900 border border-slate-800 flex items-center justify-between">
              <div className="min-w-0">
                <div className="text-xs font-mono text-slate-200 truncate">{k}</div>
                <div className="text-[11px] text-slate-500 truncate">{info.masked || (info.configured ? 'Configured' : 'Not set')}</div>
              </div>
              <span className={`px-2 py-0.5 rounded-full text-[10px] font-medium ${
                info.encrypted
                  ? 'bg-emerald-500/15 text-emerald-400'
                  : info.configured
                  ? 'bg-amber-500/15 text-amber-400'
                  : 'bg-slate-800 text-slate-500'
              }`}>
                {info.encrypted ? 'Encrypted' : info.configured ? 'Plaintext' : 'Unset'}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* Watchdog */}
      <div className="glass rounded-xl p-5 border border-slate-800">
        <h2 className="text-base font-semibold text-white mb-3 flex items-center gap-2">
          <Activity className="w-4 h-4 text-emerald-400" /> System Watchdog Heartbeat
        </h2>
        <pre className="text-xs bg-slate-950/80 border border-slate-800 rounded-lg p-3 overflow-auto max-h-56 text-slate-300 font-mono">
          {JSON.stringify(watchdog || { status: 'loading' }, null, 2)}
        </pre>
      </div>
    </div>
  );
}
