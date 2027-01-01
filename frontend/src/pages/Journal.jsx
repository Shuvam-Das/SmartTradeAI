import React, { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import {
  BookOpen, Plus, Trash2, Edit3, Star, TrendingUp,
  TrendingDown, Tag, Brain, BarChart2
} from 'lucide-react';
import { api } from '../services/api';

const getJournal = (symbol, tag) =>
  api.get('/api/journal/', { params: { symbol, tag, limit: 100 } });
const createEntry = (data) => api.post('/api/journal/', data);
const updateEntry = (id, data) => api.put(`/api/journal/${id}`, data);
const deleteEntry = (id) => api.delete(`/api/journal/${id}`);
const getStats = () => api.get('/api/journal/stats');

const MOODS = [
  { value: 'CONFIDENT', emoji: '😎', label: 'Confident', color: 'text-green-400' },
  { value: 'NEUTRAL', emoji: '😐', label: 'Neutral', color: 'text-slate-400' },
  { value: 'FEARFUL', emoji: '😰', label: 'Fearful', color: 'text-yellow-400' },
  { value: 'GREEDY', emoji: '🤑', label: 'Greedy', color: 'text-red-400' },
];

const TAGS_PRESETS = [
  'momentum', 'reversal', 'breakout', 'scalp', 'swing',
  'news-driven', 'options', 'futures', 'error', 'discipline'
];

const empty = {
  symbol: '', date: new Date().toISOString().split('T')[0],
  side: 'BUY', entry_price: '', exit_price: '', quantity: 1,
  pnl: '', notes: '', tags: '', lesson: '', mood: 'NEUTRAL', rating: 3,
};

function StarRating({ value, onChange }) {
  return (
    <div className="flex gap-1">
      {[1, 2, 3, 4, 5].map(s => (
        <button key={s} type="button" onClick={() => onChange(s)}>
          <Star className={`w-4 h-4 ${s <= value ? 'text-yellow-400 fill-current' : 'text-slate-600'}`} />
        </button>
      ))}
    </div>
  );
}

function EntryCard({ entry, onEdit, onDelete }) {
  const pnl = parseFloat(entry.pnl) || 0;
  const mood = MOODS.find(m => m.value === entry.mood) || MOODS[1];
  const tags = (entry.tags || '').split(',').filter(Boolean);

  return (
    <div className={`card border ${pnl > 0 ? 'border-green-500/20' : pnl < 0 ? 'border-red-500/20' : 'border-slate-700'} hover:border-slate-500 transition-all`}>
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap mb-2">
            <span className="text-white font-mono font-bold">{entry.symbol}</span>
            <span className={`badge ${entry.side === 'BUY' ? 'badge-green' : 'badge-red'}`}>{entry.side}</span>
            <span className="text-slate-500 text-xs">{entry.date}</span>
            <span className="text-sm">{mood.emoji}</span>
            {entry.rating && (
              <div className="flex gap-0.5">
                {[1,2,3,4,5].map(s => (
                  <Star key={s} className={`w-3 h-3 ${s <= entry.rating ? 'text-yellow-400 fill-current' : 'text-slate-700'}`} />
                ))}
              </div>
            )}
          </div>

          <div className="flex items-center gap-4 text-sm mb-2">
            <span className="text-slate-400">Entry: <span className="text-white font-mono">₹{entry.entry_price}</span></span>
            {entry.exit_price > 0 && (
              <span className="text-slate-400">Exit: <span className="text-white font-mono">₹{entry.exit_price}</span></span>
            )}
            <span className="text-slate-400">Qty: <span className="text-white">{entry.quantity}</span></span>
            {pnl !== 0 && (
              <span className={`font-bold ${pnl > 0 ? 'text-green-400' : 'text-red-400'}`}>
                {pnl > 0 ? '+' : ''}₹{pnl.toFixed(2)}
              </span>
            )}
          </div>

          {entry.notes && (
            <p className="text-slate-400 text-sm mb-2">{entry.notes}</p>
          )}
          {entry.lesson && (
            <div className="bg-blue-500/10 border border-blue-500/20 rounded-lg px-3 py-2 text-xs text-blue-300 mb-2">
              💡 <strong>Lesson:</strong> {entry.lesson}
            </div>
          )}

          {tags.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {tags.map((t, i) => (
                <span key={i} className="bg-slate-800 text-slate-400 text-xs px-2 py-0.5 rounded-full">{t}</span>
              ))}
            </div>
          )}
        </div>

        <div className="flex gap-1 flex-shrink-0">
          <button onClick={() => onEdit(entry)} className="p-1.5 text-slate-500 hover:text-blue-400 transition-colors rounded">
            <Edit3 className="w-3.5 h-3.5" />
          </button>
          <button onClick={() => onDelete(entry.id)} className="p-1.5 text-slate-500 hover:text-red-400 transition-colors rounded">
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}

function EntryForm({ initial = empty, onSubmit, onCancel }) {
  const [form, setForm] = useState({ ...empty, ...initial });
  const [activeTags, setActiveTags] = useState(
    (initial.tags || '').split(',').filter(Boolean)
  );

  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));

  const toggleTag = (t) =>
    setActiveTags(prev => prev.includes(t) ? prev.filter(x => x !== t) : [...prev, t]);

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!form.symbol) return toast.error('Symbol is required');
    const pnl = form.exit_price && form.entry_price
      ? (parseFloat(form.exit_price) - parseFloat(form.entry_price)) * parseInt(form.quantity) *
        (form.side === 'BUY' ? 1 : -1)
      : parseFloat(form.pnl || 0);
    onSubmit({ ...form, tags: activeTags.join(','), pnl });
  };

  return (
    <form onSubmit={handleSubmit} className="card space-y-4">
      <h3 className="text-white font-semibold">{initial.id ? 'Edit' : 'New'} Journal Entry</h3>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Symbol *</label>
          <input className="input" required value={form.symbol}
            onChange={e => set('symbol', e.target.value.toUpperCase())} placeholder="INFY" />
        </div>
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Date *</label>
          <input type="date" className="input" value={form.date} onChange={e => set('date', e.target.value)} />
        </div>
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Side</label>
          <select className="input" value={form.side} onChange={e => set('side', e.target.value)}>
            <option>BUY</option><option>SELL</option>
          </select>
        </div>
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Quantity</label>
          <input type="number" className="input" min={1} value={form.quantity} onChange={e => set('quantity', +e.target.value)} />
        </div>
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Entry Price ₹</label>
          <input type="number" step="0.05" className="input" value={form.entry_price}
            onChange={e => set('entry_price', e.target.value)} />
        </div>
        <div>
          <label className="text-slate-400 text-xs mb-1 block">Exit Price ₹</label>
          <input type="number" step="0.05" className="input" value={form.exit_price}
            onChange={e => set('exit_price', e.target.value)} />
        </div>
        <div>
          <label className="text-slate-400 text-xs mb-1 block">P&L ₹ (auto-calc)</label>
          <input type="number" className="input" value={form.pnl} onChange={e => set('pnl', e.target.value)} />
        </div>
      </div>

      <div>
        <label className="text-slate-400 text-xs mb-1 block">Tags</label>
        <div className="flex flex-wrap gap-1 mb-2">
          {TAGS_PRESETS.map(t => (
            <button key={t} type="button" onClick={() => toggleTag(t)}
              className={`text-xs px-2 py-0.5 rounded-full border transition-all ${
                activeTags.includes(t)
                  ? 'bg-blue-600/30 border-blue-500 text-blue-300'
                  : 'border-slate-700 text-slate-500 hover:text-slate-300'
              }`}>
              {t}
            </button>
          ))}
        </div>
      </div>

      <div>
        <label className="text-slate-400 text-xs mb-1 block">Notes</label>
        <textarea className="input resize-none h-20" value={form.notes}
          onChange={e => set('notes', e.target.value)} placeholder="What was your thesis? What happened?" />
      </div>
      <div>
        <label className="text-slate-400 text-xs mb-1 block">Lesson Learned</label>
        <textarea className="input resize-none h-16" value={form.lesson}
          onChange={e => set('lesson', e.target.value)} placeholder="What would you do differently?" />
      </div>

      <div className="flex items-center gap-6">
        <div>
          <label className="text-slate-400 text-xs mb-2 block">Mood</label>
          <div className="flex gap-2">
            {MOODS.map(m => (
              <button key={m.value} type="button" onClick={() => set('mood', m.value)}
                className={`text-xl transition-all ${form.mood === m.value ? 'scale-125' : 'opacity-40 hover:opacity-70'}`}
                title={m.label}>
                {m.emoji}
              </button>
            ))}
          </div>
        </div>
        <div>
          <label className="text-slate-400 text-xs mb-2 block">Rating</label>
          <StarRating value={form.rating} onChange={v => set('rating', v)} />
        </div>
      </div>

      <div className="flex gap-3">
        <button type="submit" className="btn-primary flex-1">
          {initial.id ? '💾 Update' : '➕ Add Entry'}
        </button>
        {onCancel && <button type="button" onClick={onCancel} className="btn-ghost">Cancel</button>}
      </div>
    </form>
  );
}

export default function Journal() {
  const qc = useQueryClient();
  const [showForm, setShowForm] = useState(false);
  const [editEntry, setEditEntry] = useState(null);
  const [filterSymbol, setFilterSymbol] = useState('');
  const [filterTag, setFilterTag] = useState('');

  const { data } = useQuery({
    queryKey: ['journal', filterSymbol, filterTag],
    queryFn: () => getJournal(filterSymbol || undefined, filterTag || undefined).then(r => r.data),
  });
  const { data: statsData } = useQuery({
    queryKey: ['journal_stats'],
    queryFn: () => getStats().then(r => r.data),
  });

  const entries = data?.entries || [];
  const stats = statsData || {};

  const createMut = useMutation({
    mutationFn: (d) => createEntry(d),
    onSuccess: () => { toast.success('Entry added'); qc.invalidateQueries(['journal']); setShowForm(false); },
    onError: () => toast.error('Failed to save entry'),
  });
  const updateMut = useMutation({
    mutationFn: ({ id, data }) => updateEntry(id, data),
    onSuccess: () => { toast.success('Updated'); qc.invalidateQueries(['journal']); setEditEntry(null); },
  });
  const deleteMut = useMutation({
    mutationFn: (id) => deleteEntry(id),
    onSuccess: () => qc.invalidateQueries(['journal']),
  });

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            <BookOpen className="w-6 h-6 text-purple-400" /> Trade Journal
          </h1>
          <p className="text-slate-400 text-sm mt-1">Document your trades, lessons, and mindset</p>
        </div>
        <button onClick={() => { setShowForm(true); setEditEntry(null); }} className="btn-primary flex items-center gap-2">
          <Plus className="w-4 h-4" /> New Entry
        </button>
      </div>

      {/* Stats Row */}
      {Object.keys(stats).length > 0 && (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          {[
            { label: 'Total Entries', value: stats.total_entries || 0, color: 'blue' },
            { label: 'Win Rate', value: stats.total_entries ? `${((stats.winning / stats.total_entries) * 100).toFixed(0)}%` : '—', color: 'green' },
            { label: 'Avg Rating', value: stats.avg_rating ? `${parseFloat(stats.avg_rating).toFixed(1)}⭐` : '—', color: 'yellow' },
            { label: 'Avg Win', value: stats.avg_win ? `₹${parseFloat(stats.avg_win).toFixed(0)}` : '—', color: 'green' },
            { label: 'Avg Loss', value: stats.avg_loss ? `₹${parseFloat(stats.avg_loss).toFixed(0)}` : '—', color: 'red' },
          ].map((s, i) => (
            <div key={i} className="card text-center py-3">
              <div className={`text-xl font-bold text-${s.color}-400`}>{s.value}</div>
              <div className="text-slate-400 text-xs mt-0.5">{s.label}</div>
            </div>
          ))}
        </div>
      )}

      {/* Tag stats */}
      {stats.tag_counts && Object.keys(stats.tag_counts).length > 0 && (
        <div className="card py-3 px-4">
          <div className="flex flex-wrap gap-2 items-center">
            <Tag className="w-4 h-4 text-slate-500" />
            {Object.entries(stats.tag_counts)
              .sort((a, b) => b[1] - a[1])
              .map(([tag, count]) => (
                <button key={tag} onClick={() => setFilterTag(filterTag === tag ? '' : tag)}
                  className={`text-xs px-2 py-0.5 rounded-full border transition-all ${
                    filterTag === tag
                      ? 'bg-purple-600/30 border-purple-500 text-purple-300'
                      : 'border-slate-700 text-slate-400'
                  }`}>
                  {tag} × {count}
                </button>
              ))}
          </div>
        </div>
      )}

      {/* Form */}
      {(showForm || editEntry) && (
        <EntryForm
          initial={editEntry || empty}
          onSubmit={editEntry
            ? (d) => updateMut.mutate({ id: editEntry.id, data: d })
            : (d) => createMut.mutate(d)
          }
          onCancel={() => { setShowForm(false); setEditEntry(null); }}
        />
      )}

      {/* Filters */}
      <div className="flex gap-3">
        <input className="input max-w-[160px]" placeholder="Filter symbol"
          value={filterSymbol} onChange={e => setFilterSymbol(e.target.value.toUpperCase())} />
        {(filterSymbol || filterTag) && (
          <button onClick={() => { setFilterSymbol(''); setFilterTag(''); }} className="btn-ghost text-sm">
            Clear filters
          </button>
        )}
      </div>

      {/* Entries */}
      <div className="space-y-3">
        {entries.length === 0 ? (
          <div className="card text-center py-16">
            <BookOpen className="w-12 h-12 text-slate-700 mx-auto mb-4" />
            <p className="text-slate-400 mb-2">No journal entries yet</p>
            <p className="text-slate-600 text-sm">
              Start documenting your trades to track patterns and improve discipline
            </p>
          </div>
        ) : (
          entries.map(entry => (
            <EntryCard
              key={entry.id} entry={entry}
              onEdit={setEditEntry}
              onDelete={(id) => { if (confirm('Delete this entry?')) deleteMut.mutate(id); }}
            />
          ))
        )}
      </div>
    </div>
  );
}
