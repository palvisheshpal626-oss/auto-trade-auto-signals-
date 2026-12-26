# Runtime Resource Stability Report

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Root cause identified for `Insufficient system resources` / paging-file errors:** **Windows has 0 MB active pagefile** (`Win32_PageFileUsage` empty).

## System Resource Measurements

| Metric | Measured Value |
|---|---:|
| Physical RAM (`TotalVisibleMemorySize`) | `15,599.4 MB` |
| Free Physical RAM (`FreePhysicalMemory`) | `5,955.0 MB` (`61.8%` used) |
| **Virtual Commit Total (`TotalVirtualMemorySize`)** | **`15,599.4 MB`** |
| **Virtual Commit Free (`FreeVirtualMemory`)** | **`2,239.3 MB`** |
| Disk `C:` free / total | `105.31 GB` / `345.01 GB` |
| Disk `E:` free / total | `36.88 GB` / `130.94 GB` |
| SQLite DB size (`trading_system.db`) | `177.66 MB` (`PRAGMA quick_check = ok`) |
| Microstructure Zstd Parquet archive | **`138` files, `2.20 MB` total** |

## Live Shadow Runtime Footprint

| Process | PID | Working Set | Private Memory | Handles | Threads |
|---|---:|---:|---:|---:|---:|
| `shadow_live_worker.py` | `17144` | `14.8 MB` | `351.0 MB` | `573` | `16` |
| `shadow_ws_monitor.py` | `17108` | `33.6 MB` | `89.3 MB` | `231` | `4` |
| `shadow_supervisor.py` | `15712` | `0.9 MB` | `9.7 MB` | `119` | `1` |

## Operator Action

Enable a system-managed pagefile on `C:` (Windows System Properties → Performance → Virtual Memory) so heavy research workloads cannot hit the hard `15.6 GB` commit ceiling while live shadow monitoring runs.
