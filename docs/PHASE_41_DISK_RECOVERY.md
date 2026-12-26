# Phase 41 — Disk Recovery & Cleanup Proposal

**Generated (UTC):** `2026-12-26T02:40:33.507212+00:00`  
**Drive `E:` Capacity:** `97.65 GB` total | `93.11 GB` used | **`4.54 GB` free (`CRITICAL_LOW_DISK`)**

> No files were deleted in Phase 41. All cleanup actions require explicit operator approval.

## Top-Level Directory Sizes (MB)
- `backend`: `3691.2` MB (`backend/.venv`: `2988.4` MB)
- `data`: `2292.3` MB
- `frontend`: `1045.3` MB (`.next`: `594.7` MB, `node_modules`: `444.4` MB)
- `desktop`: `811.3` MB (`dist`: `451.6` MB, `node_modules`: `359.5` MB)
- `research_envs`: `743.2` MB
- `docs`: `13.9` MB | `backups`: `13.6` MB | `.git`: `11.4` MB | `logs`: `8.4` MB

## Breakdown Inside `E:\AI tool for tr\data\`
| Path | Size |
|---|---|
| `data/backups` | 1777.48 MB |
| `data/tts_models` | 241.73 MB |
| `data/sqlite` | 177.49 MB |
| `data/duckdb` | 92.26 MB |
| `data/snapshots` | 2.32 MB |
| `data/mlflow` | 0.98 MB |
| `data/reports` | 0.04 MB |
| `data/parquet` | 0.01 MB |
| `data/rag` | 0.00 MB |
| `data/trading_system.db` | 0.00 MB |

## Largest Backup Directories Inside `data/backups/` (12 entries total)
| Backup Folder | Size |
|---|---|
| `data/backups/pre_phase20_1_20261223_202003` | 211.70 MB |
| `data/backups/pre_phase19_2_20261223_132703` | 166.22 MB |
| `data/backups/pre_cf_clarity_20261225_092312` | 163.08 MB |
| `data/backups/pre_master_20261223_213023` | 150.09 MB |
| `data/backups/pre_phase20_2_3_20261223_210159` | 147.50 MB |
| `data/backups/pre_phase20_2_2_20261223_205532` | 146.52 MB |
| `data/backups/pre_phase20_2_1_20261223_204111` | 145.29 MB |
| `data/backups/pre_phase19_1_20261223_125159` | 143.04 MB |
| `data/backups/pre_phase20_2_20261223_202926` | 140.85 MB |
| `data/backups/pre_phase19_3_20261223_155124` | 137.38 MB |

## Safe Cleanup Proposal (Awaiting Operator Approval)
1. **Rebuildable Build Caches (~1,046 MB):** `frontend/.next` (`594.7 MB`) and `desktop/dist` (`451.6 MB`) can be safely regenerated on demand.
2. **Historical Pre-Phase DB Backups (~1,614 MB candidate if keeping latest 1–2):** `data/backups/` holds `1,777.48 MB` across `12` pre-phase snapshots. Archiving older snapshots off `E:` (e.g., to external drive/cloud) preserves full rollback safety while freeing ~1.4–1.6 GB.
3. **Never Delete Without Backup:** `data/sqlite/trading_system.db` (`177.49 MB`), `data/duckdb/research.duckdb` (`92.26 MB`), `data/tts_models/` (`241.73 MB`), `backend/.venv/`, and `.git/`.

## Safety Lock Verification
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
