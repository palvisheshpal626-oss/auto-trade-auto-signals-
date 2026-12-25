# PHASE 01 — WEBSOCKET AND REST REPAIR

## Verified Repairs in [data_engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/data_engine.py)

- **Jittered Exponential Backoff:** Added `random.uniform(0.75, 1.25)` jitter on reconnect backoff (up to `60.0s`) to eliminate synchronized reconnect bursts.
- **Widened Keepalive Ping Timeout:** Increased `ping_interval=30, ping_timeout=30` (from `20 / 10`) after observing repeated `1011 keepalive ping timeout` disconnects in `task-12717`.
- **Live Socket Health:** All 3 latest cycles (`cf-55816cde3d`, `cf-8524698967`, `cf-51c61d1333`) recorded **`ws_connected = 1`** and **`scanned_failed = 0`**.
- **REST Rate Limit Discipline:** `circuit_open = false`, `consecutive_errors = 0`, `rate_limit_soft_cap = 1800`.
- **Honest Separation:** A connected WebSocket (`WS_LIVE` on 12 priority symbols) never marks unsubscribed or unanalyzed instruments as fresh.
