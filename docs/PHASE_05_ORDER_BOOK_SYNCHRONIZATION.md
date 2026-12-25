# PHASE 05 — ORDER BOOK SYNCHRONIZATION

- `compute_orderbook_metrics()` removes zero-quantity levels, sorts bids/asks strictly, and rejects empty (`INVALID_EMPTY_BOOK`) or crossed (`INVALID_CROSSED_BOOK`) books before computing spread, microprice, or depth bands.
