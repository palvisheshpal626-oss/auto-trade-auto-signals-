# PHASE 05 — WEBSOCKET AND TRADE DATA

- `normalize_binance_agg_trade()` in [orderflow_intelligence.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/orderflow_intelligence.py) enforces exact Binance `m` (`buyer_is_maker`) semantics (`m=True` ⇒ aggressor `SELL`, `m=False` ⇒ aggressor `BUY`).
- Verified live on `200` recent `aggTrades` per major (`BTC/ETH/SOL/BNB/XRP`, `scratch/phase05_live_orderflow.json`).
