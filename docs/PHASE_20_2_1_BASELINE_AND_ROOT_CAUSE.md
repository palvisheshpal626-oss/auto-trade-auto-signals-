# Phase 20.2.1 — Baseline and Root-Cause Report
**Timestamp (UTC):** 2026-12-23T15:12Z | **Backup:** `pre_phase20_2_1_20261223_204111` (`152,342,528` B)
- `cf_scan_cycles=100`, `cf_signals=1020`, `cf_symbol_analyses=340`, `resolved_signals=30` (`12W/18L`, `40.0%` WR, `-0.1051R`, `PF 0.845`, `DD 15.578R`), `cf_loss_reflexions=18`.
- Stage A: `517/517` (`100%`) | Stage B: `341` historical / `132` fresh 6h window (`1` failed, `208` stale).
- Historical untouched: `mt5_synced_deals=27`, `m19_trades=16`, `m19_orders=28`, `exch_orders=0`.
- Root cause repaired: `MODEL_G_RIVER` concurrent-label immediate-update leakage (`0.6468*` → leak-free **`0.5351`**).
