"""Isolated Evidently 0.7.23 worker script (runs under backend/.venv_evidently with pandas 2.3.x)."""

from __future__ import annotations

import json
import sys
from typing import Any


def run_drift(payload: dict[str, Any]) -> dict[str, Any]:
    import pandas as pd
    import evidently
    from evidently import Report
    from evidently.presets import DataDriftPreset

    ref_rows = payload.get("reference") or []
    cur_rows = payload.get("current") or []
    if len(ref_rows) < 5 or len(cur_rows) < 5:
        return {
            "library": "evidently",
            "version": evidently.__version__,
            "status": "INSUFFICIENT_DATA",
            "drift_detected": False,
            "drifted_columns": 0,
            "total_columns": 0,
            "share_drifted": 0.0,
            "columns": {},
            "data_quality": {
                "reference_rows": len(ref_rows),
                "current_rows": len(cur_rows),
            },
        }

    ref_df = pd.DataFrame(ref_rows)
    cur_df = pd.DataFrame(cur_rows)
    common_cols = [c for c in ref_df.columns if c in cur_df.columns]
    ref_df = ref_df[common_cols]
    cur_df = cur_df[common_cols]

    missing_cur = int(cur_df.isna().sum().sum())
    missing_ref = int(ref_df.isna().sum().sum())

    report = Report([DataDriftPreset()])
    snapshot = report.run(current_data=cur_df, reference_data=ref_df)
    res_dict = snapshot.dict()

    drifted_cols = 0
    total_cols = len(common_cols)
    share_drifted = 0.0
    col_details: dict[str, Any] = {}

    for m in res_dict.get("metrics", []):
        val = m.get("value")
        m_cfg = m.get("config") or {}
        m_type = str(m_cfg.get("type", ""))
        if "DriftedColumnsCount" in m_type and isinstance(val, dict):
            drifted_cols = int(val.get("count", 0) or 0)
            share_drifted = round(float(val.get("share", 0.0) or 0.0), 4)
        elif "ValueDrift" in m_type:
            col_name = str(m_cfg.get("column", "unknown"))
            col_details[col_name] = {
                "drift_score": round(float(val), 6) if isinstance(val, (int, float)) else None,
                "threshold": m_cfg.get("threshold"),
                "method": m_cfg.get("method"),
            }

    return {
        "library": "evidently",
        "version": evidently.__version__,
        "pandas_version": pd.__version__,
        "status": "DRIFT_DETECTED" if drifted_cols > 0 else "STABLE",
        "drift_detected": drifted_cols > 0,
        "drifted_columns": drifted_cols,
        "total_columns": total_cols,
        "share_drifted": share_drifted,
        "columns": col_details,
        "data_quality": {
            "reference_rows": len(ref_df),
            "current_rows": len(cur_df),
            "reference_missing": missing_ref,
            "current_missing": missing_cur,
        },
    }


if __name__ == "__main__":
    raw = sys.stdin.read()
    data = json.loads(raw) if raw.strip() else {}
    out = run_drift(data)
    sys.stdout.write(json.dumps(out))
