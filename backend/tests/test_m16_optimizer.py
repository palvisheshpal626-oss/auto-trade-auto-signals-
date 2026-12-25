"""Automated verification suite for Phase 11: M16 Optuna Parameter Optimizer."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app
from app.research.optimizer.evaluator import split_chronological_windows
from app.research.optimizer.models import (
    OptimizationObjective,
    OptunaSamplerType,
    ParameterSpec,
    ParamType,
    SearchSpaceSchema,
    StudyStatus,
)
from app.research.optimizer.search_space import SearchSpaceManager
from tests.test_m15_backtesting import _make_candles


def test_search_space_validation_and_chronological_split() -> None:
    mgr = SearchSpaceManager()
    schema = SearchSpaceSchema(
        strategy_id="TF_01",
        strategy_version="1.0.0",
        category="TREND_FOLLOWING",
        parameters=[
            ParameterSpec(name="sl_atr_mult", param_type=ParamType.FLOAT, low=0.8, high=3.0),
            ParameterSpec(name="tp_atr_mult", param_type=ParamType.FLOAT, low=1.5, high=5.0),
            ParameterSpec(name="stop_loss_pips", param_type=ParamType.INT, low=15, high=60),
            ParameterSpec(name="take_profit_pips", param_type=ParamType.INT, low=30, high=120),
            ParameterSpec(name="fast_ema", param_type=ParamType.INT, low=5, high=30),
            ParameterSpec(name="slow_ema", param_type=ParamType.INT, low=20, high=100),
        ],
    )
    ok, reasons = mgr.validate_params(
        {
            "sl_atr_mult": 1.5,
            "tp_atr_mult": 3.0,
            "stop_loss_pips": 25,
            "take_profit_pips": 50,
            "fast_ema": 9,
            "slow_ema": 21,
        },
        schema,
        bar_count=300,
    )
    assert ok is True
    assert reasons == []

    # Invalid dependency: tp_atr_mult <= sl_atr_mult and fast_ema >= slow_ema
    bad_ok, bad_reasons = mgr.validate_params(
        {
            "sl_atr_mult": 2.5,
            "tp_atr_mult": 2.0,
            "stop_loss_pips": 40,
            "take_profit_pips": 30,
            "fast_ema": 30,
            "slow_ema": 20,
        },
        schema,
        bar_count=300,
    )
    assert bad_ok is False
    assert len(bad_reasons) >= 3

    # Strict chronological split
    candles = _make_candles(240)
    tr, va, oos = split_chronological_windows(candles)
    assert len(tr) + len(va) + len(oos) == 240
    assert tr[-1]["timestamp_utc"] < va[0]["timestamp_utc"]
    assert va[-1]["timestamp_utc"] < oos[0]["timestamp_utc"]


def test_m16_optuna_tpe_multi_objective_resume_and_apis() -> None:
    app = create_app()
    with TestClient(app) as client:
        candles = _make_candles(count=320, symbol="EURUSD", timeframe="H1", seed=99)

        # 1. Inspect strategy search space
        sp_res = client.get("/api/v1/optimizer/strategies/TF_01/parameters")
        assert sp_res.status_code == 200
        sp = sp_res.json()
        assert sp["strategy_id"] == "TF_01"
        assert len(sp["parameters"]) >= 4

        # Snapshot original default parameters to verify immutability
        strat_obj = client.app.state.services.strategies.registry.get("TF_01")
        assert strat_obj is not None
        orig_defaults = dict(strat_obj.get_metadata().default_parameters)

        # 2. Multi-objective study (auto-selects NSGA-II)
        mo_resp = client.post(
            "/api/v1/optimizer/studies",
            json={
                "run_sync": True,
                "candles": candles,
                "config": {
                    "strategy_id": "TF_01",
                    "symbol": "EURUSD",
                    "timeframe": "H1",
                    "sampler": OptunaSamplerType.TPE.value,
                    "objectives": [
                        OptimizationObjective.SHARPE_RATIO.value,
                        OptimizationObjective.MIN_MAX_DRAWDOWN.value,
                    ],
                    "n_trials": 5,
                    "bar_count": 320,
                    "walk_forward_enabled": True,
                    "wf_folds": 2,
                    "monte_carlo_enabled": True,
                    "mc_simulations": 60,
                },
            },
        )
        assert mo_resp.status_code == 200
        st = mo_resp.json()
        assert st["status"] == StudyStatus.COMPLETED.value
        assert st["sampler_used"] == OptunaSamplerType.NSGA_II.value
        assert st["completed_trials"] >= 1
        assert len(st["pareto_trial_ids"]) >= 1
        assert st["best_candidate"] is not None
        assert st["best_candidate"]["live_eligible"] is False

        # Original M12 defaults remain untouched
        assert dict(strat_obj.get_metadata().default_parameters) == orig_defaults

        study_id = st["study_id"]
        cand_id = st["best_candidate"]["candidate_id"]

        # 3. Resume study with +2 additional trials
        res_resp = client.post(
            f"/api/v1/optimizer/studies/{study_id}/resume",
            json={"additional_trials": 2, "candles": candles},
        )
        assert res_resp.status_code == 200
        assert res_resp.json()["status"] == StudyStatus.COMPLETED.value

        # 4. Verify all REST endpoints
        assert client.get("/api/v1/optimizer/overview").status_code == 200
        assert client.get("/api/v1/optimizer/studies").status_code == 200
        assert client.get(f"/api/v1/optimizer/studies/{study_id}").status_code == 200
        assert client.get(f"/api/v1/optimizer/studies/{study_id}/trials").status_code == 200
        assert client.get(f"/api/v1/optimizer/studies/{study_id}/best-trials").status_code == 200
        assert client.get(f"/api/v1/optimizer/studies/{study_id}/pareto").status_code == 200
        assert client.get(f"/api/v1/optimizer/studies/{study_id}/walk-forward").status_code == 200
        assert client.get(f"/api/v1/optimizer/studies/{study_id}/stability").status_code == 200
        assert client.get(f"/api/v1/optimizer/studies/{study_id}/robustness").status_code == 200
        csv_res = client.get(f"/api/v1/optimizer/studies/{study_id}/export/csv")
        assert csv_res.status_code == 200
        assert "trial_id,trial_number" in csv_res.text

        assert (
            client.post("/api/v1/optimizer/compare", json={"study_ids": [study_id]}).status_code
            == 200
        )
        assert client.get("/api/v1/optimizer/strategies/TF_01/versions").status_code == 200
        assert client.get(f"/api/v1/optimizer/candidates/{cand_id}").status_code == 200

        val_cand = client.post(
            f"/api/v1/optimizer/candidates/{cand_id}/validate",
            json={"action": "APPROVE_FOR_PAPER"},
        )
        assert val_cand.status_code == 200
        assert val_cand.json()["live_eligible"] is False

        # 5. Create + cancel study cleanly
        c_resp = client.post(
            "/api/v1/optimizer/studies",
            json={
                "run_sync": False,
                "config": {"strategy_id": "TF_07", "symbol": "GBPUSD", "timeframe": "H1"},
            },
        )
        assert c_resp.status_code == 200
        cid = c_resp.json()["study_id"]
        cancel_res = client.post(f"/api/v1/optimizer/studies/{cid}/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == StudyStatus.CANCELLED.value
