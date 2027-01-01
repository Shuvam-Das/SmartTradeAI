# Zerodha Kite Read-Only Setup

## 1. Create a Kite Connect App
1. Register your app in the Zerodha Kite Connect developer portal.
2. Set the Redirect URL to:
   `http://127.0.0.1:8501/api/zerodha/callback`
3. Add `KITE_API_KEY` and `KITE_API_SECRET` to `.env`.

## 2. Daily Login & Automatic Token Encryption
1. Open **Portfolio → Zerodha Account & Holdings Sync (Read-Only)** and click **Login Kite**.
2. Complete Zerodha's 2FA login in the browser.
3. The callback exchanges `request_token` for `access_token` using SHA-256 checksum, **encrypts `KITE_ACCESS_TOKEN` into `ENC[fernet:...]`**, and saves it to `.env`.

## 3. What Syncs Automatically (Every 15s)
- **Live Holdings & Net Open Positions**: Shows `Current State` (`DEMAT HOLDING`, `OPEN (LONG)`, `OPEN (SHORT)`, `FLAT (CLOSED)`), `Action Signal` (`BUY / ADD`, `SELL / BOOK PROFIT`, `SELL / STOP-LOSS`, `HOLD`), `Best Price / Target & SL (₹)`, and a 1-click **Ticket** button.
- **Live Order History (`GET /orders`)**: Today's Kite order book with `COMPLETE`, `OPEN`, `TRIGGER PENDING`, `REJECTED`, and `CANCELLED` statuses.
- **Executed Trade History (`GET /trades`)**: Today's post-execution fills with fill time, qty, executed price, and order ID.
- **WebSocket Tick Stream**: Click **Live Stream: OFF** to toggle real-time binary ticks via `KiteTickStreamManager`.
