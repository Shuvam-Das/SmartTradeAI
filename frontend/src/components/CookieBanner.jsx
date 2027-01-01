import React, { useState } from 'react';

export default function CookieBanner({ onAccept, onDecline }) {
  const [visible, setVisible] = useState(true);
  if (!visible) return null;

  return (
    <div className="fixed bottom-0 inset-x-0 pb-3 px-4 z-50">
      <div className="max-w-6xl mx-auto p-4 rounded-xl bg-slate-900/95 backdrop-blur-md shadow-2xl border border-slate-700/80 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="text-sm text-slate-300">
          <span className="font-semibold text-white mr-2">Cookies &amp; Local Storage</span>
          SmartTrade AI uses local storage strictly for authentication tokens and UI preferences. No third-party tracking.
        </div>
        <div className="flex items-center gap-2 flex-shrink-0">
          <button
            onClick={() => { onDecline(); setVisible(false); }}
            className="px-3 py-1.5 text-xs font-medium rounded-lg text-slate-300 hover:bg-slate-800 border border-slate-700 transition-colors"
          >
            Decline
          </button>
          <button
            onClick={() => { onAccept(); setVisible(false); }}
            className="px-3 py-1.5 text-xs font-semibold rounded-lg text-white bg-blue-600 hover:bg-blue-500 transition-colors"
          >
            Accept
          </button>
        </div>
      </div>
    </div>
  );
}
