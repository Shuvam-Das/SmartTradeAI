import React, { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import {
  TrendingUp, TrendingDown, Search, Filter, X, ChevronDown,
  ShoppingCart, Tag, Clock, CheckCircle, XCircle, AlertCircle
} from 'lucide-react';
import TradingChart from '../components/TradingChart';
import { placeOrder, getOrders, getPositions, cancelOrder, searchInstruments } from '../services/api';
import { useStore } from '../store';

const EXCHANGES = ['NSE', 'BSE', 'NFO', 'CDS', 'MCX'];
const PRODUCTS  = ['CNC', 'MIS', 'NRML', 'CO', 'BO'];
const ORDER_TYPES = ['MARKET', 'LIMIT', 'SL', 'SL-M'];
const VARIETIES = ['regular', 'amo', 'bo', 'co'];

const statusColors = {
  COMPLETE: 'badge-green', OPEN: 'badge-blue', PENDING: 'badge-yellow',
  CANCELLED: 'badge-gray', REJECTED: 'badge-red', PAPER: 'badge-purple',
};

function OrderForm({ onSuccess }) {
  const { isPaperTrading } = useStore();
  const qc = useQueryClient();
  const [form, setForm] = useState({
    symbol: '', exchange: 'NSE', side: 'BUY', quantity: 1,
    product: 'CNC', order_type: 'MARKET', variety: 'regular',
    price: 0, trigger_price: 0, stop_loss: 0, take_profit: 0,
  });
  const [searchResults, setSearchResults] = useState([]);
  const [showSearch, setShowSearch] = useState(false);

  const mutation = useMutation({
    mutationFn: () => placeOrder(form),
    onSuccess: (res) => {
      toast.success(`Order placed: ${res.data.order?.order_id}`);
      qc.invalidateQueries(['orders']);
      qc.invalidateQueries(['positions']);
      if (onSuccess) onSuccess();
    },
    onError: (e) => toast.error(e.response?.data?.detail || 'Order failed'),
  });

  const handleSearch = async (q) => {
    if (q.length < 2) { setSearchResults([]); return; }
    try {
      const res = await searchInstruments(q, form.exchange);
      setSearchResults(res.data?.slice(0, 8) || []);
      setShowSearch(true);
    } catch { setSearchResults([]); }
  };

  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));

  return (
    <div className="card space-y-4">
      <h3 className="text-white font-semibold flex items-center gap-2">
        <ShoppingCart className="w-4 h-4 text-blue-400" /> Place Order
        {isPaperTrading && <span className="badge-yellow ml-auto text-xs">📄 Paper</span>}
      </h3>

      {/* Symbol search */}
      <div className="relative">
        <input
          className="input"
          placeholder="Symbol (e.g. INFY, NIFTY24JULFUT)"
          value={form.symbol}
          onChange={e => { set('symbol', e.target.value.toUpperCase()); handleSearch(e.target.value); }}
        />
        {showSearch && searchResults.length > 0 && (
          <div className="absolute z-20 w-full top-full mt-1 bg-slate-800 border border-slate-700 rounded-lg overflow-hidden shadow-xl">
            {searchResults.map((r, i) => (
              <button key={i} onClick={() => {
                set('symbol', r.tradingsymbol); set('exchange', r.exchange);
                setShowSearch(false);
              }} className="w-full text-left px-3 py-2 hover:bg-slate-700 text-sm">
                <span className="text-white">{r.tradingsymbol}</span>
                <span className="text-slate-400 ml-2 text-xs">{r.exchange} · {r.instrument_type} · {r.name}</span>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Exchange + Product */}
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Exchange</label>
          <select className="input" value={form.exchange} onChange={e => set('exchange', e.target.value)}>
            {EXCHANGES.map(v => <option key={v}>{v}</option>)}
          </select>
        </div>
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Product</label>
          <select className="input" value={form.product} onChange={e => set('product', e.target.value)}>
            {PRODUCTS.map(v => <option key={v}>{v}</option>)}
          </select>
        </div>
      </div>

      {/* Side toggle */}
      <div className="grid grid-cols-2 gap-2">
        <button
          onClick={() => set('side', 'BUY')}
          className={`py-2.5 rounded-lg font-bold text-sm transition-all ${form.side === 'BUY' ? 'bg-green-600 text-white' : 'bg-slate-700 text-slate-400 hover:bg-slate-600'}`}
        >
          ↑ BUY
        </button>
        <button
          onClick={() => set('side', 'SELL')}
          className={`py-2.5 rounded-lg font-bold text-sm transition-all ${form.side === 'SELL' ? 'bg-red-600 text-white' : 'bg-slate-700 text-slate-400 hover:bg-slate-600'}`}
        >
          ↓ SELL
        </button>
      </div>

      {/* Type + Variety */}
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Order Type</label>
          <select className="input" value={form.order_type} onChange={e => set('order_type', e.target.value)}>
            {ORDER_TYPES.map(v => <option key={v}>{v}</option>)}
          </select>
        </div>
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Variety</label>
          <select className="input" value={form.variety} onChange={e => set('variety', e.target.value)}>
            {VARIETIES.map(v => <option key={v}>{v}</option>)}
          </select>
        </div>
      </div>

      {/* Qty + Price */}
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Quantity</label>
          <input type="number" className="input" min={1} value={form.quantity} onChange={e => set('quantity', +e.target.value)} />
        </div>
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Price (0 = Market)</label>
          <input type="number" className="input" step={0.05} value={form.price} onChange={e => set('price', +e.target.value)} />
        </div>
      </div>

      {/* SL + TP */}
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Stop Loss ₹</label>
          <input type="number" className="input" step={0.05} value={form.stop_loss} onChange={e => set('stop_loss', +e.target.value)} />
        </div>
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Take Profit ₹</label>
          <input type="number" className="input" step={0.05} value={form.take_profit} onChange={e => set('take_profit', +e.target.value)} />
        </div>
      </div>

      {form.trigger_price !== undefined && ['SL', 'SL-M'].includes(form.order_type) && (
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Trigger Price ₹</label>
          <input type="number" className="input" step={0.05} value={form.trigger_price} onChange={e => set('trigger_price', +e.target.value)} />
        </div>
      )}

      <button
        onClick={() => mutation.mutate()}
        disabled={!form.symbol || mutation.isPending}
        className={`w-full font-bold py-3 rounded-lg flex items-center justify-center gap-2 transition-all disabled:opacity-50
          ${form.side === 'BUY' ? 'btn-success' : 'btn-danger'}`}
      >
        {mutation.isPending ? <div className="spinner w-4 h-4" /> : null}
        {mutation.isPending ? 'Placing…' : `${form.side} ${form.symbol || '---'}`}
      </button>
    </div>
  );
}

function OrdersTable() {
  const qc = useQueryClient();
  const { data: orders = [], isFetching } = useQuery({
    queryKey: ['orders'],
    queryFn: () => getOrders().then(r => r.data?.orders || []),
    refetchInterval: 10000,
  });

  const cancelMut = useMutation({
    mutationFn: (id) => cancelOrder(id),
    onSuccess: () => { toast.success('Order cancelled'); qc.invalidateQueries(['orders']); },
    onError: () => toast.error('Cancel failed'),
  });

  if (!orders.length) return (
    <div className="card text-center py-10 text-slate-500">
      No orders today. Market {isFetching ? 'loading…' : 'is clear.'}
    </div>
  );

  return (
    <div className="table-container">
      <table>
        <thead>
          <tr>
            <th>Symbol</th><th>Side</th><th>Qty</th><th>Type</th>
            <th>Price</th><th>Status</th><th>Time</th><th></th>
          </tr>
        </thead>
        <tbody>
          {orders.map((o, i) => (
            <tr key={o.order_id || i}>
              <td className="font-mono text-white font-medium">{o.tradingsymbol}</td>
              <td>
                <span className={o.transaction_type === 'BUY' ? 'badge-green' : 'badge-red'}>
                  {o.transaction_type}
                </span>
              </td>
              <td>{o.quantity}</td>
              <td className="text-slate-400">{o.order_type}</td>
              <td className="font-mono">₹{o.average_price || o.price || '--'}</td>
              <td><span className={statusColors[o.status] || 'badge-gray'}>{o.status}</span></td>
              <td className="text-slate-500 text-xs">{o.order_timestamp ? new Date(o.order_timestamp).toLocaleTimeString() : '--'}</td>
              <td>
                {['OPEN', 'PENDING', 'TRIGGER PENDING'].includes(o.status) && (
                  <button
                    onClick={() => cancelMut.mutate(o.order_id)}
                    className="text-red-400 hover:text-red-300 text-xs px-2 py-1 rounded hover:bg-red-500/10 transition-all"
                  >
                    Cancel
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PositionsTable() {
  const { data: positions } = useQuery({
    queryKey: ['positions'],
    queryFn: () => getPositions().then(r => r.data?.net || []),
    refetchInterval: 5000,
  });

  const active = (positions || []).filter(p => p.quantity !== 0);
  if (!active.length) return (
    <div className="card text-center py-8 text-slate-500">No open positions.</div>
  );

  return (
    <div className="table-container">
      <table>
        <thead>
          <tr>
            <th>Symbol</th><th>Product</th><th>Qty</th>
            <th>Avg Price</th><th>LTP</th><th>P&amp;L</th><th>P&amp;L%</th>
          </tr>
        </thead>
        <tbody>
          {active.map((p, i) => {
            const pnl = parseFloat(p.pnl || 0);
            const pnlPct = p.average_price ? ((p.last_price - p.average_price) / p.average_price * 100) : 0;
            return (
              <tr key={p.tradingsymbol || i}>
                <td className="font-mono text-white font-medium">{p.tradingsymbol}</td>
                <td><span className="badge-purple">{p.product}</span></td>
                <td className={p.quantity > 0 ? 'text-green-400' : 'text-red-400'}>{p.quantity}</td>
                <td className="font-mono">₹{parseFloat(p.average_price || 0).toFixed(2)}</td>
                <td className="font-mono">₹{parseFloat(p.last_price || 0).toFixed(2)}</td>
                <td className={`font-mono font-bold ${pnl >= 0 ? 'pnl-positive' : 'pnl-negative'}`}>
                  {pnl >= 0 ? '+' : ''}₹{pnl.toFixed(2)}
                </td>
                <td className={pnlPct >= 0 ? 'pnl-positive' : 'pnl-negative'}>
                  {pnlPct >= 0 ? '+' : ''}{pnlPct.toFixed(2)}%
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default function Trading() {
  const [activeTab, setActiveTab] = useState('positions');
  const [chartSymbol, setChartSymbol] = useState('INFY');

  const tabs = [
    { id: 'positions', label: 'Positions' },
    { id: 'orders', label: 'Orders' },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Trading Terminal</h1>
        <p className="text-slate-400 text-sm mt-1">Place orders, monitor positions, view order book</p>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        {/* Left: Chart */}
        <div className="xl:col-span-2 space-y-4">
          <div className="card">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-white font-semibold">{chartSymbol} · NSE</h2>
              <input
                className="input w-32 text-sm"
                placeholder="Symbol"
                value={chartSymbol}
                onChange={e => setChartSymbol(e.target.value.toUpperCase())}
              />
            </div>
            <TradingChart symbol={chartSymbol} exchange="NSE" height={320} />
          </div>

          {/* Tabs */}
          <div className="card p-0 overflow-hidden">
            <div className="flex border-b border-slate-700">
              {tabs.map(t => (
                <button key={t.id} onClick={() => setActiveTab(t.id)}
                  className={`px-5 py-3 text-sm font-medium transition-all ${activeTab === t.id ? 'text-blue-400 border-b-2 border-blue-400' : 'text-slate-400 hover:text-white'}`}>
                  {t.label}
                </button>
              ))}
            </div>
            <div className="p-4">
              {activeTab === 'positions' ? <PositionsTable /> : <OrdersTable />}
            </div>
          </div>
        </div>

        {/* Right: Order form */}
        <div>
          <OrderForm onSuccess={() => setActiveTab('orders')} />
        </div>
      </div>
    </div>
  );
}
