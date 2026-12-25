# PHASE 01 — UNIVERSE DISCOVERY

Live verified output from `GET /api/v1/crypto-futures/coverage` (`binance_futures_public`):

- **Total Discovered Instruments:** **`983`** (dynamically fetched from Binance exchange metadata — NOT hardcoded).
- **Eligible USDT-M Perpetual Contracts (`TRADING`):** **`517`** (`100.0%` Stage A screened in `cf_universe_screen`).
- **Excluded Instruments:** **`466`**:
  - `TRADIFI_PERPETUAL:USDT:TRADING`: `259`
  - `PERPETUAL:USDT:SETTLING`: `141`
  - `PERPETUAL:USDC:TRADING`: `39`
  - `PERPETUAL:USDC:SETTLING`: `2`
  - `CURRENT_QUARTER:USDT:TRADING`: `2`
  - `NEXT_QUARTER:USDT:TRADING`: `2`
  - `PERPETUAL:USD1:TRADING`: `2`
  - `PERPETUAL:U:TRADING`: `2`
  - `PERPETUAL:BTC:TRADING`: `1`
  - `PERPETUAL:USDT:PENDING_TRADING`: `1`
  - `TRADIFI_PERPETUAL:USDT:SETTLING`: `1`
  - `TRADIFI_PERPETUAL:USD1:TRADING`: `1`
  - `TRADIFI_PERPETUAL:USDC:TRADING`: `13`
- **Canonical Identity Enforcement:** Implemented `canonical_instrument_id(provider, venue, market_type, native_symbol)` in [data_quality.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/data_quality.py) supporting Unicode symbols (`币安人生USDT`) and isolating Binance Futures, Binance Spot, and MT5 CFDs.
