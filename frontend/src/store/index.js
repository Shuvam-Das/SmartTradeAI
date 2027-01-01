import { create } from 'zustand';
import { getSystemStatus, getPortfolioSummary, getWatchlist } from '../services/api';

export const useStore = create((set, get) => ({
  // Auth
  user: null,
  token: localStorage.getItem('access_token'),
  setAuth: (user, token) => {
    localStorage.setItem('access_token', token);
    set({ user, token });
  },
  logout: () => {
    localStorage.removeItem('access_token');
    set({ user: null, token: null });
  },

  // Portfolio
  portfolio: null,
  setPortfolio: (portfolio) => set({ portfolio }),

  // System
  systemStatus: null,
  isMarketOpen: false,
  isPaperTrading: true,
  isTradingRunning: false,
  setSystemStatus: (status) => set({
    systemStatus: status,
    isMarketOpen: status?.is_market_open || false,
    isPaperTrading: status?.paper_trading || true,
    isTradingRunning: status?.is_running || false,
  }),

  // Watchlist
  watchlistPrices: {},
  setWatchlistPrices: (prices) => set({ watchlistPrices: prices }),

  // Real-time ticks from WebSocket
  liveTicks: {},
  updateTick: (ticks) => {
    const updated = {};
    ticks.forEach(t => { updated[t.instrument_token] = t; });
    set(state => ({ liveTicks: { ...state.liveTicks, ...updated } }));
  },

  // Signals
  latestSignals: [],
  setSignals: (signals) => set({ latestSignals: signals }),

  // Agent chat
  chatMessages: [],
  addChatMessage: (msg) => set(state => ({
    chatMessages: [...state.chatMessages, msg].slice(-100),
  })),

  // Refresh data
  refreshAll: async () => {
    try {
      const [status, portfolio] = await Promise.allSettled([
        getSystemStatus(), getPortfolioSummary(),
      ]);
      if (status.status === 'fulfilled') get().setSystemStatus(status.value.data);
      if (portfolio.status === 'fulfilled') get().setPortfolio(portfolio.value.data);
    } catch (e) { /* silent */ }
  },
}));
