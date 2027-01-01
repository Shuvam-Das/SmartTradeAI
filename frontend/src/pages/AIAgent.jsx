import React, { useState, useRef, useEffect } from 'react';
import { useQuery, useMutation } from '@tanstack/react-query';
import { Bot, Send, Zap, Search, TrendingUp, RefreshCw, ChevronRight, Brain, Cpu, UserCheck } from 'lucide-react';
import toast from 'react-hot-toast';
import {
  analyzeSymbol, agentChat, scanWatchlist,
  getSignals, getIntradayPlan, generateStrategy,
  getTradingMode, setTradingMode,
} from '../services/api';
import { useStore } from '../store';

const SignalCard = ({ s }) => {
  const colors = { BUY: 'border-green-500/40 bg-green-500/5', SELL: 'border-red-500/40 bg-red-500/5', HOLD: 'border-yellow-500/40 bg-yellow-500/5' };
  const badges = { BUY: 'badge-green', SELL: 'badge-red', HOLD: 'badge-yellow', EXIT: 'badge-red' };
  return (
    <div className={`rounded-lg border p-3 ${colors[s.action] || 'border-slate-700 bg-slate-800/40'}`}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-white font-bold text-sm">{s.symbol}</span>
            <span className={badges[s.action] || 'badge-gray'}>{s.action}</span>
            {s.confidence && <span className="text-slate-400 text-xs">{(s.confidence * 100).toFixed(0)}%</span>}
            {s.validation_status && (
              <span className={`text-[10px] px-1.5 py-0.5 rounded border ${
                s.validation_status === 'APPROVED' ? 'border-green-500/50 text-green-400 bg-green-500/5' :
                s.validation_status === 'REJECTED' ? 'border-red-500/50 text-red-400 bg-red-500/5' :
                'border-slate-600 text-slate-400 bg-slate-800'
              }`}>
                {s.validation_status}
              </span>
            )}
          </div>
          {s.reasoning && <p className="text-slate-400 text-xs mt-1 leading-relaxed">{s.reasoning?.slice(0, 100)}…</p>}
          {s.auditor_reasoning && (
            <div className="mt-2 p-1.5 bg-purple-500/5 border border-purple-500/20 rounded text-[10px] text-purple-300 italic">
              Auditor: {s.auditor_reasoning.slice(0, 80)}…
            </div>
          )}
        </div>
        <div className="text-right flex-shrink-0">
          {s.is_executed && <div className="text-green-400 text-xs">✓ Executed</div>}
          <div className="text-slate-500 text-xs mt-0.5">{s.source}</div>
        </div>
      </div>
    </div>
  );
};

function ChatPanel() {
  const { chatMessages, addChatMessage } = useStore();
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const bottomRef = useRef(null);

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [chatMessages]);

  const send = async () => {
    if (!input.trim() || loading) return;
    const userMsg = { role: 'user', content: input, ts: new Date() };
    addChatMessage(userMsg);
    setInput('');
    setLoading(true);
    try {
      const res = await agentChat(input);
      addChatMessage({ role: 'agent', content: res.data.response, ts: new Date() });
    } catch (e) {
      addChatMessage({ role: 'agent', content: '⚠️ Agent unavailable. Check backend connection.', ts: new Date() });
    } finally {
      setLoading(false);
    }
  };

  const suggestions = [
    'Analyze INFY for today',
    'Should I buy or sell RELIANCE?',
    'What is today\'s market outlook?',
    'Give me the intraday plan',
    'Which stocks are oversold right now?',
  ];

  return (
    <div className="card flex flex-col h-[600px]">
      <div className="flex items-center gap-2 mb-4">
        <Brain className="w-4 h-4 text-purple-400" />
        <h3 className="text-white font-semibold">AI Agent Chat</h3>
        <span className="badge-blue ml-auto text-xs">Gemini 1.5 + Gemma 4 Audit</span>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto space-y-3 mb-4 pr-1">
        {chatMessages.length === 0 && (
          <div className="space-y-2">
            <p className="text-slate-400 text-sm text-center py-4">
              Ask the trading agent anything about markets, stocks, or strategies.
            </p>
            <div className="grid grid-cols-1 gap-2">
              {suggestions.map((s, i) => (
                <button key={i} onClick={() => setInput(s)}
                  className="text-left text-xs text-blue-400 bg-blue-500/5 border border-blue-500/20 rounded-lg px-3 py-2 hover:bg-blue-500/10 transition-all">
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}
        {chatMessages.map((m, i) => (
          <div key={i} className={`flex gap-2 animate-fade-in ${m.role === 'user' ? 'justify-end' : ''}`}>
            {m.role === 'agent' && (
              <div className="w-7 h-7 rounded-full bg-gradient-to-br from-blue-500 to-purple-600 flex items-center justify-center flex-shrink-0 mt-0.5">
                <Bot className="w-3.5 h-3.5 text-white" />
              </div>
            )}
            <div className={`max-w-[85%] rounded-xl px-4 py-2.5 text-sm leading-relaxed ${
              m.role === 'user'
                ? 'bg-blue-600 text-white rounded-tr-sm'
                : 'bg-slate-800 text-slate-200 rounded-tl-sm border border-slate-700'
            }`}>
              <p className="whitespace-pre-wrap">{m.content}</p>
              <p className="text-xs opacity-50 mt-1">{m.ts?.toLocaleTimeString()}</p>
            </div>
          </div>
        ))}
        {loading && (
          <div className="flex gap-2 items-center">
            <div className="w-7 h-7 rounded-full bg-gradient-to-br from-blue-500 to-purple-600 flex items-center justify-center flex-shrink-0">
              <Bot className="w-3.5 h-3.5 text-white" />
            </div>
            <div className="bg-slate-800 border border-slate-700 rounded-xl px-4 py-3">
              <div className="flex gap-1">
                {[0, 1, 2].map(i => (
                  <div key={i} className="w-1.5 h-1.5 rounded-full bg-slate-400 animate-bounce" style={{ animationDelay: `${i * 0.15}s` }} />
                ))}
              </div>
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div className="flex gap-2">
        <input
          className="input flex-1"
          placeholder="Ask the agent…"
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && !e.shiftKey && send()}
        />
        <button onClick={send} disabled={!input.trim() || loading} className="btn-primary px-3">
          <Send className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
}

export default function AIAgent() {
  const [scanning, setScanning] = useState(false);
  const [scanResults, setScanResults] = useState([]);
  const [analyzeSymbol_, setAnalyzeSymbol] = useState('INFY');
  const [analyzing, setAnalyzing] = useState(false);
  const [analysisResult, setAnalysisResult] = useState(null);
  const [plan, setPlan] = useState(null);
  const [planLoading, setPlanLoading] = useState(false);
  
  const [tradingMode, _setTradingMode] = useState('COLLABORATIVE');
  const [modeLoading, setModeLoading] = useState(false);

  const { data: modeData } = useQuery({
    queryKey: ['trading_mode'],
    queryFn: () => getTradingMode().then(r => r.data),
  });

  useEffect(() => { if (modeData?.mode) _setTradingMode(modeData.mode); }, [modeData]);

  const toggleMode = async () => {
    setModeLoading(true);
    const newMode = tradingMode === 'AUTONOMOUS' ? 'COLLABORATIVE' : 'AUTONOMOUS';
    try {
      await setTradingMode(newMode);
      _setTradingMode(newMode);
      toast.success(`Switched to ${newMode} Mode`);
    } catch {
      toast.error('Failed to switch mode');
    } finally {
      setModeLoading(false);
    }
  };

  const { data: signals = [] } = useQuery({
    queryKey: ['signals'],
    queryFn: () => getSignals().then(r => r.data?.signals || []),
    refetchInterval: 30000,
  });

  const handleScan = async () => {
    setScanning(true);
    try {
      const res = await scanWatchlist();
      setScanResults(res.data?.decisions || []);
      toast.success(`Scan complete: ${res.data?.count || 0} signals`);
    } catch (e) {
      toast.error('Scan failed — check backend');
    } finally {
      setScanning(false);
    }
  };

  const handleAnalyze = async () => {
    if (!analyzeSymbol_) return;
    setAnalyzing(true);
    try {
      const res = await analyzeSymbol(analyzeSymbol_);
      setAnalysisResult(res.data);
    } catch (e) {
      toast.error('Analysis failed');
    } finally {
      setAnalyzing(false);
    }
  };

  const handlePlan = async () => {
    setPlanLoading(true);
    try {
      const res = await getIntradayPlan();
      setPlan(res.data);
    } catch { toast.error('Plan generation failed'); }
    finally { setPlanLoading(false); }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            <Bot className="w-6 h-6 text-purple-400" /> AI Trading Agent
          </h1>
          <p className="text-slate-400 text-sm mt-1">Gemini 1.5 Flash · RAG · MCP Tools</p>
        </div>
        <div className="flex gap-3 items-center">
          {/* Mission Control Toggle */}
          <div className={`flex items-center gap-2 p-1 rounded-xl border backdrop-blur-md transition-all ${
            tradingMode === 'AUTONOMOUS' 
              ? 'bg-green-500/10 border-green-500/30' 
              : 'bg-blue-500/10 border-blue-500/30'
          }`}>
            <button 
              onClick={toggleMode}
              disabled={modeLoading}
              className={`flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-bold transition-all shadow-md ${
                tradingMode === 'AUTONOMOUS'
                  ? 'bg-green-600 text-white shadow-green-500/20'
                  : 'bg-blue-600 text-white shadow-blue-500/20'
              }`}
            >
              {modeLoading ? <div className="spinner w-3 h-3 border-white" /> : (
                tradingMode === 'AUTONOMOUS' ? <Cpu className="w-3 h-3" /> : <UserCheck className="w-3 h-3" />
              )}
              {tradingMode === 'AUTONOMOUS' ? 'AI PILOT' : 'CO-PILOT'}
            </button>
          </div>

          <button onClick={handlePlan} disabled={planLoading} className="btn-ghost flex items-center gap-2">
            {planLoading ? <div className="spinner w-4 h-4" /> : <Brain className="w-4 h-4" />}
            Day Plan
          </button>
          <button onClick={handleScan} disabled={scanning} className="btn-primary flex items-center gap-2">
            {scanning ? <div className="spinner w-4 h-4" /> : <Search className="w-4 h-4" />}
            {scanning ? 'Scanning…' : 'Scan Watchlist'}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        {/* Left: Chat */}
        <div className="xl:col-span-2">
          <ChatPanel />
        </div>

        {/* Right: Analysis + signals */}
        <div className="space-y-4">
          {/* Quick analyze */}
          <div className="card">
            <h3 className="text-white font-semibold mb-3 flex items-center gap-2">
              <Zap className="w-4 h-4 text-yellow-400" /> Quick Analyze
            </h3>
            <div className="flex gap-2">
              <input className="input flex-1" placeholder="Symbol" value={analyzeSymbol_}
                onChange={e => setAnalyzeSymbol(e.target.value.toUpperCase())} />
              <button onClick={handleAnalyze} disabled={analyzing} className="btn-primary px-3">
                {analyzing ? <div className="spinner w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
              </button>
            </div>
            {analysisResult && (
              <div className="mt-3 space-y-2">
                <div className="flex items-center gap-2">
                  <span className={`font-bold text-lg ${analysisResult.action === 'BUY' ? 'text-green-400' : analysisResult.action === 'SELL' ? 'text-red-400' : 'text-yellow-400'}`}>
                    {analysisResult.action}
                  </span>
                  <span className="text-slate-400 text-sm">{((analysisResult.confidence || 0) * 100).toFixed(0)}% confidence</span>
                </div>
                {analysisResult.entry_price > 0 && (
                  <div className="text-xs text-slate-400 space-y-0.5">
                    <div>Entry: <span className="text-white">₹{analysisResult.entry_price}</span></div>
                    <div>SL: <span className="text-red-400">₹{analysisResult.stop_loss}</span></div>
                    <div>TP: <span className="text-green-400">₹{analysisResult.take_profit}</span></div>
                  </div>
                )}
                {analysisResult.reasoning && (
                  <p className="text-slate-500 text-xs leading-relaxed">{analysisResult.reasoning?.slice(0, 150)}…</p>
                )}
                {analysisResult.auditor_reasoning && (
                  <div className="mt-3 p-2 bg-purple-500/10 border border-purple-500/30 rounded-lg">
                    <div className="text-[10px] font-bold text-purple-400 uppercase tracking-wider mb-2 flex justify-between">
                      <span>Consensus Committee Report</span>
                      <span>Score: {(analysisResult.consensus_score * 100).toFixed(0)}%</span>
                    </div>
                    <div className="grid grid-cols-3 gap-1 mb-2">
                       <div className="text-center p-1 bg-slate-800 rounded">
                         <div className="text-[8px] text-slate-500 uppercase">Sentiment</div>
                         <div className={`text-[10px] font-bold ${analysisResult.sentiment_consensus > 0.7 ? 'text-green-400' : 'text-red-400'}`}>{ (analysisResult.sentiment_consensus * 100).toFixed(0)}%</div>
                       </div>
                       <div className="text-center p-1 bg-slate-800 rounded">
                         <div className="text-[8px] text-slate-500 uppercase">Value</div>
                         <div className={`text-[10px] font-bold ${analysisResult.value_consensus > 0.7 ? 'text-green-400' : 'text-red-400'}`}>{ (analysisResult.value_consensus * 100).toFixed(0)}%</div>
                       </div>
                       <div className="text-center p-1 bg-slate-800 rounded">
                         <div className="text-[8px] text-slate-500 uppercase">Risk</div>
                         <div className={`text-[10px] font-bold ${analysisResult.risk_consensus > 0.7 ? 'text-green-400' : 'text-red-400'}`}>{ (analysisResult.risk_consensus * 100).toFixed(0)}%</div>
                       </div>
                    </div>
                    <p className="text-purple-200 text-xs italic">"{analysisResult.auditor_reasoning}"</p>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Day plan */}
          {plan && (
            <div className="card">
              <h3 className="text-white font-semibold mb-2 flex items-center gap-2">
                <TrendingUp className="w-4 h-4 text-blue-400" /> Today's Plan
              </h3>
              <p className="text-slate-400 text-xs leading-relaxed whitespace-pre-wrap">{JSON.stringify(plan.plan, null, 2)?.slice(0, 400)}</p>
            </div>
          )}

          {/* Signals */}
          <div className="card">
            <h3 className="text-white font-semibold mb-3">Recent Signals</h3>
            <div className="space-y-2 max-h-96 overflow-y-auto">
              {(scanResults.length > 0 ? scanResults : signals).slice(0, 10).map((s, i) => (
                <SignalCard key={i} s={s} />
              ))}
              {signals.length === 0 && scanResults.length === 0 && (
                <p className="text-slate-500 text-sm text-center py-4">No signals yet. Click "Scan Watchlist".</p>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
