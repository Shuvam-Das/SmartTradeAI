import React from 'react';

export default function Footer() {
  return (
    <footer className="flex-shrink-0 px-6 py-3 bg-slate-900/80 border-t border-slate-800 text-xs text-slate-500">
      <div className="flex flex-col sm:flex-row justify-between items-center gap-2 max-w-screen-2xl mx-auto">
        <span>© 2025–2027 Shuvam Das — SmartTrade AI v3.0 (Paper &amp; HITL safe defaults)</span>
        <div className="flex items-center gap-3">
          <span>Not SEBI-registered investment advice</span>
          <span className="text-slate-700">|</span>
          <span>Local-first SQLite &amp; Fernet Vault</span>
        </div>
      </div>
    </footer>
  );
}
