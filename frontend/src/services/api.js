import axios from 'axios';

// Empty baseURL uses same-origin relative paths (/api/*) via Vite proxy / Nginx
// Set VITE_API_URL explicitly only when pointing at a separate remote backend host.
const API_URL = import.meta.env.VITE_API_URL || '';

export const api = axios.create({
  baseURL: API_URL,
  timeout: 30000,
});

// Auth token injection
api.interceptors.request.use(config => {
  const token = localStorage.getItem('access_token');
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// Auth error handling
api.interceptors.response.use(
  res => res,
  err => {
    const reqUrl = err.config?.url || '';
    const isLoginAttempt = reqUrl.includes('/api/auth/login');
    if (err.response?.status === 401 && !isLoginAttempt) {
      localStorage.removeItem('access_token');
      if (!window.location.hash.includes('/login')) {
        window.location.hash = '#/login';
      }
    }
    return Promise.reject(err);
  }
);

// Auth
export const login = (username, password) => {
  const form = new URLSearchParams({ username, password });
  return api.post('/api/auth/login', form, { headers: { 'Content-Type': 'application/x-www-form-urlencoded' } });
};
export const getMe = () => api.get('/api/auth/me');

// Market
export const getIndices = () => api.get('/api/market/indices');
export const getWatchlist = () => api.get('/api/market/watchlist');
export const getQuote = (exchange, symbol) => api.get(`/api/market/quote/${exchange}/${symbol}`);
export const getHistorical = (exchange, symbol, from_date, to_date, interval = 'day') =>
  api.get(`/api/market/historical/${exchange}/${symbol}`, { params: { from_date, to_date, interval } });
export const searchInstruments = (q, exchange = 'NSE') =>
  api.get('/api/market/instruments/search', { params: { q, exchange } });
export const getOptionsChain = (symbol, expiry) =>
  api.get(`/api/market/options/${symbol}`, { params: expiry ? { expiry } : {} });

// Portfolio
export const getPortfolioSummary = () => api.get('/api/portfolio/summary');
export const getPositions = () => api.get('/api/portfolio/positions');
export const getHoldings = () => api.get('/api/portfolio/holdings');
export const getDailyPnl = () => api.get('/api/portfolio/pnl');
export const getPortfolioHistory = () => api.get('/api/portfolio/history');
export const getTradeHistory = () => api.get('/api/portfolio/trade-history');

// Trading
export const placeOrder = (data) => api.post('/api/trade/order', data);
export const cancelOrder = (orderId, variety = 'regular') =>
  api.delete(`/api/trade/order/${orderId}`, { params: { variety } });
export const getOrders = () => api.get('/api/trade/orders');
export const getPositionsFromTrade = () => api.get('/api/trade/positions');
export const getHoldingsFromTrade = () => api.get('/api/trade/holdings');
export const placeGtt = (data) => api.post('/api/trade/gtt', data);
export const getGtts = () => api.get('/api/trade/gtts');
export const deleteGtt = (gttId) => api.delete(`/api/trade/gtt/${gttId}`);

// AI Agent
export const analyzeSymbol = (symbol, exchange = 'NSE') =>
  api.post('/api/ai/analyze', { symbol, exchange });
export const scanWatchlist = () => api.post('/api/ai/scan');
export const agentChat = (message, session_id = '') =>
  api.post('/api/ai/chat', { message, session_id });
export const getSignals = () => api.get('/api/ai/signals');
export const getIntradayPlan = () => api.get('/api/ai/intraday-plan');
export const generateStrategy = (market_condition) =>
  api.post('/api/ai/strategy/generate', { market_condition });

// Strategies
export const getStrategies = () => api.get('/api/strategies/');
export const createStrategy = (data) => api.post('/api/strategies/', data);
export const updateStrategy = (id, data) => api.put(`/api/strategies/${id}`, data);
export const deleteStrategy = (id) => api.delete(`/api/strategies/${id}`);

// Control
export const startTrading = () => api.post('/api/control/start');
export const pauseTrading = () => api.post('/api/control/pause');
export const stopTrading = () => api.post('/api/control/stop');
export const panicStop = () => api.post('/api/control/panic');
export const getSystemStatus = () => api.get('/api/control/status');
export const getTradingMode = () => api.get('/api/control/mode');
export const setTradingMode = (mode) => api.post('/api/control/mode', null, { params: { mode } });

// Kite
export const getKiteStatus = () => api.get('/api/kite/status');
export const refreshKiteToken = () => api.post('/api/kite/refresh');

// System
export const getHealth = () => api.get('/health');

// Backtest
export const runBacktest = (data) => api.post('/api/backtest/run', data);
export const runAgenticBacktest = (data) => api.post('/api/backtest/run-agentic', data);
export const getBacktestResults = () => api.get('/api/backtest/results');

// Auth extras
export const changePassword = (old_password, new_password) =>
  api.post('/api/auth/change-password', { old_password, new_password });
export const registerUser = (username, password, email) =>
  api.post('/api/auth/register', { username, password, email });

// ── Unified QuantPulse Engine (/api/quant/*) ──────────────────────────────────
export const getSafetyMode = () => api.get('/api/quant/safety-mode');
export const getQuantHealth = () => api.get('/api/quant/health');
export const getMarketPulse = () => api.get('/api/quant/market/pulse');
export const getNseCalendar = () => api.get('/api/quant/system/calendar');
export const getWatchdogStatus = () => api.get('/api/quant/system/watchdog');

// Security Vault (Fernet AES-128-CBC + HMAC-SHA256)
export const getSecurityStatus = () => api.get('/api/quant/security/status');
export const encryptEnvFile = () => api.post('/api/quant/security/encrypt-env');

// Multi-Factor Scanner, Strategy Lab & ML
export const getQuantScanner = (min_score = 0, timeframe = null) =>
  api.get('/api/quant/scanner', { params: { min_score, ...(timeframe ? { timeframe } : {}) } });
export const getQuantCandles = (symbol, lookback_days = 180, timeframe = '1d') =>
  api.get(`/api/quant/stock/${encodeURIComponent(symbol)}/candles`, { params: { lookback_days, timeframe } });
export const rankQuantStrategies = (symbol = 'RELIANCE.NS') =>
  api.get('/api/quant/strategies/rank', { params: { symbol } });
export const autoGenerateQuantStrategy = (symbol = 'RELIANCE.NS', lookback_days = 365) =>
  api.post('/api/quant/strategies/auto-generate', { symbol, lookback_days });
export const saveCustomQuantStrategy = (data) =>
  api.post('/api/quant/strategies/custom', data);
export const runQuantBacktest = (data) =>
  api.post('/api/quant/backtest/run', data);
export const runQuantSensitivity = (data) =>
  api.post('/api/quant/backtest/sensitivity', data);
export const trainMlEvaluator = (symbol = 'RELIANCE.NS') =>
  api.get('/api/quant/ml/train', { params: { symbol } });

// Smart Budget Allocator, Rebalancer & Risk
export const allocateCapitalPlan = (budget_inr = 10000, horizon = 'ALL', max_stocks = 4) =>
  api.post('/api/quant/portfolio/allocate', { budget_inr, horizon, max_stocks });
export const getPortfolioRebalance = (max_stock_pct = 25, max_sector_pct = 35) =>
  api.get('/api/quant/portfolio/rebalance', { params: { max_stock_pct, max_sector_pct } });
export const getQuantPortfolio = () => api.get('/api/quant/portfolio');
export const getQuantRiskAnalytics = () => api.get('/api/quant/risk/analytics');
export const getQuantRiskDashboard = () => api.get('/api/quant/risk/dashboard');

// Manual Trade Ticket & Exact Indian Brokerage Calculator
export const estimateIndianBrokerage = (data) =>
  api.post('/api/quant/brokerage/estimate', data);
export const generateTradeTicket = (data) =>
  api.post('/api/quant/trade-ticket', data);

// F&O Option Chain Greeks, News Sentiment & Briefings
export const getQuantOptionChain = (spot = 24200, volatility = 0.14, days_to_expiry = 7, step = 100) =>
  api.get('/api/quant/fno/option-chain', { params: { spot, volatility, days_to_expiry, step } });
export const getNewsSentiment = (limit = 10) =>
  api.get('/api/quant/news/sentiment', { params: { limit } });
export const getMorningBriefing = () => api.get('/api/quant/assistant/morning-briefing');
export const getEodDigest = () => api.get('/api/quant/assistant/eod-digest');
export const syncZerodhaReadonly = () => api.get('/api/quant/zerodha/sync');
export const getQuantJournal = (limit = 50) => api.get('/api/quant/journal', { params: { limit } });
export const addQuantJournal = (data) => api.post('/api/quant/journal', data);
