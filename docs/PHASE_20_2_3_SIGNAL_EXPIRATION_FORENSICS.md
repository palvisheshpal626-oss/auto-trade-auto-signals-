# Phase 20.2.3 — Signal Expiration Forensics (`190` Expired Directionals)
**Timestamp (UTC):** 2026-12-23T15:33Z | **Backup:** `pre_phase20_2_3_20261223_210159` (`154,660,864` B)
- **`185`** `LONG/SHORT | EXPIRED | EXPIRED`: ALL `185` transitioned `DETECTED → ANALYSING → VALIDATED → ACTIVE → EXPIRED` on `M15` (`4-hour` TTL). **`NOT_TRIGGERED = 0`**.
- **`5`** `LONG/SHORT | EXPIRED | WIN_TP1`: hit `TP1` (`3 LONG`, `2 SHORT`), then timed out before `TP2`/`SL` (already counted in `30` resolved outcomes).
- Top expiring strategies (`71.6%` of all expirations): `CF_TREND_FOLLOWING (63)`, `CF_MTF_CONFLUENCE (38)`, `CF_PULLBACK_CONTINUATION (35)`.
- All `190` were `M15` signals; 4-hour TTL is too tight relative to typical Crypto M15 excursion time.
