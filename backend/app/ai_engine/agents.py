"""M11 15 Specialist AI Analyst Agents, LangGraph Workflow & Ollama/LiteLLM Gateway."""

import asyncio
import json
import time
from datetime import UTC, datetime
from typing import Any, TypedDict
from uuid import uuid4

import httpx
from pydantic import BaseModel, ValidationError

from app.ai_engine.models import (
    AgentExecutionStatus,
    AgentResponse,
    AnomalyEvent,
    CalibratedProbabilityReport,
    DriftReport,
    FeatureSnapshot,
    FinalIntelligenceReport,
    RAGChunkCitation,
    RegimePrediction,
    TrendForecast,
    VolatilityForecast,
)
from app.ai_engine.rag_store import LocalRAGStore

AGENT_SPECS: list[dict[str, str]] = [
    {
        "agent_id": "AGENT_01",
        "name": "Market Analyst",
        "role": "Overall market & MTF context (M01-M02)",
    },
    {
        "agent_id": "AGENT_02",
        "name": "Technical Analyst",
        "role": "Indicators, patterns & S/R (M03-M04)",
    },
    {
        "agent_id": "AGENT_03",
        "name": "Price Action Analyst",
        "role": "Swings, BOS, CHoCH, MSS (M05-M06)",
    },
    {
        "agent_id": "AGENT_04",
        "name": "SMC Analyst",
        "role": "Order Blocks, FVG, Liquidity (M05-M06)",
    },
    {
        "agent_id": "AGENT_05",
        "name": "Buyer/Seller Analyst",
        "role": "Aggressor pressure, Delta, CVD (M07-M08)",
    },
    {
        "agent_id": "AGENT_06",
        "name": "Order Flow Analyst",
        "role": "Footprint, Volume Profile, DOM (M07-M08)",
    },
    {"agent_id": "AGENT_07", "name": "News Analyst", "role": "News credibility & sentiment (M09)"},
    {
        "agent_id": "AGENT_08",
        "name": "Macroeconomic Analyst",
        "role": "Economic calendar & lockouts (M09-M10)",
    },
    {
        "agent_id": "AGENT_09",
        "name": "Quant Analyst",
        "role": "Statistical features & anomalies (M03-M10)",
    },
    {
        "agent_id": "AGENT_10",
        "name": "ML Prediction Analyst",
        "role": "Regime, forecasts, calibration & drift (M11)",
    },
    {
        "agent_id": "AGENT_11",
        "name": "Strategy Selection Analyst",
        "role": "Advisory strategy-category suitability",
    },
    {
        "agent_id": "AGENT_12",
        "name": "Risk Analyst",
        "role": "Advisory market/volatility/lockout risk",
    },
    {
        "agent_id": "AGENT_13",
        "name": "Execution Monitor Analyst",
        "role": "MT5 connection & feed quality monitor",
    },
    {
        "agent_id": "AGENT_14",
        "name": "Portfolio Analyst",
        "role": "Position concentration & correlation monitor",
    },
    {
        "agent_id": "AGENT_15",
        "name": "Performance Analyst",
        "role": "Model/calibration performance audit",
    },
]


class _LLMComment(BaseModel):
    summary: str
    caution: str | None = None


class LocalLLMGateway:
    """Detects local Ollama runtime and optionally enriches narratives with strict JSON checks."""

    def __init__(
        self, base_url: str = "http://127.0.0.1:11434", default_model: str = "llama3.2:3b"
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.default_model = default_model
        self.available = False
        self.models: list[str] = []

    async def probe(self) -> tuple[bool, list[str]]:
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
                if resp.status_code == 200:
                    data = resp.json()
                    self.models = [
                        m.get("name", "") for m in data.get("models", []) if m.get("name")
                    ]
                    self.available = True
                    return True, self.models
        except Exception:
            pass
        self.available = False
        self.models = []
        return False, []

    async def structured_comment(
        self, prompt: str, timeout_seconds: float = 2.0
    ) -> _LLMComment | None:
        if not self.available or not self.models:
            return None
        model = self.default_model if self.default_model in self.models else self.models[0]
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                resp = await client.post(
                    f"{self.base_url}/api/generate",
                    json={
                        "model": model,
                        "prompt": (
                            f"{prompt}\nRespond ONLY as valid JSON matching "
                            '{"summary": "...", "caution": "..."}.'
                        ),
                        "stream": False,
                        "format": "json",
                    },
                )
                resp.raise_for_status()
                raw = resp.json().get("response", "{}")
                return _LLMComment.model_validate(json.loads(raw))
        except (ValidationError, json.JSONDecodeError, Exception):
            return None


class AgentGraphState(TypedDict):
    symbol: str
    timeframe: str
    context: dict[str, Any]
    reports: dict[str, AgentResponse]


class LangGraphAgentOrchestrator:
    """Executes all 15 specialist analyst agents via LangGraph with strict fallback."""

    def __init__(self, rag: LocalRAGStore, llm_gateway: LocalLLMGateway) -> None:
        self.rag = rag
        self.llm = llm_gateway
        self.latest_runs: dict[str, FinalIntelligenceReport] = {}

    def _run_single_agent(
        self,
        spec: dict[str, str],
        symbol: str,
        timeframe: str,
        ctx: dict[str, Any],
    ) -> AgentResponse:
        t0 = time.perf_counter()
        now = datetime.now(UTC)
        aid = spec["agent_id"]
        name = spec["name"]
        role = spec["role"]

        feat: FeatureSnapshot = ctx["feature_snapshot"]
        f = feat.features
        regime: RegimePrediction = ctx["regime"]
        trend: TrendForecast = ctx["trend_forecast"]
        vol: VolatilityForecast = ctx["volatility_forecast"]
        cal: CalibratedProbabilityReport = ctx["calibrated_probability"]
        anomalies: list[AnomalyEvent] = ctx["anomalies"]
        drift: DriftReport | None = ctx.get("drift_status")
        rag_cites: list[RAGChunkCitation] = ctx.get("rag_citations", [])

        status = AgentExecutionStatus.OK
        dq = (
            "VALID"
            if feat.data_quality_score >= 0.7
            else ("PARTIAL" if feat.data_quality_score > 0 else "UNAVAILABLE")
        )
        findings: dict[str, Any] = {}
        supporting: list[str] = []
        conflicting: list[str] = []
        limitations: list[str] = []
        refs: list[str] = [feat.snapshot_id]
        conf: float | None = None

        if aid == "AGENT_01":  # Market Analyst
            snap = ctx.get("scanner_snapshot")
            if not snap:
                status = AgentExecutionStatus.DATA_UNAVAILABLE
                dq = "UNAVAILABLE"
                limitations.append("No M02 scanner snapshot available for symbol.")
            else:
                s_status = snap.get("scanner_status") or snap.get("status")
                r_score = snap.get("ranking_score") or snap.get("rank_score")
                findings = {
                    "scanner_status": s_status,
                    "spread_points": snap.get("spread_points"),
                    "ranking_score": r_score,
                }
                if str(s_status) == "STALE":
                    status = AgentExecutionStatus.STALE
                    dq = "STALE"
                supporting.append(f"M02 status={s_status}, score={r_score}")
                conf = 0.75

        elif aid == "AGENT_02":  # Technical Analyst
            rsi = f.get("ta_rsi_14")
            adx = f.get("ta_adx_14")
            macd_h = f.get("ta_macd_hist")
            if rsi is None and adx is None:
                status = AgentExecutionStatus.DATA_UNAVAILABLE
                dq = "UNAVAILABLE"
                limitations.append("M03/M04 technical indicator values unavailable.")
            else:
                findings = {
                    "rsi_14": rsi,
                    "adx_14": adx,
                    "macd_hist": macd_h,
                    "confluence": f.get("ta_confluence_score"),
                }
                if (
                    rsi is not None
                    and macd_h is not None
                    and ((rsi > 60 and macd_h < 0) or (rsi < 40 and macd_h > 0))
                ):
                    status = AgentExecutionStatus.CONFLICTING_EVIDENCE
                    conflicting.append(f"RSI ({rsi:.1f}) and MACD hist ({macd_h:.5f}) diverge.")
                supporting.append(f"TA confluence={f.get('ta_confluence_score')}")
                conf = 0.72

        elif aid == "AGENT_03":  # Price Action Analyst
            bos = f.get("smc_bos_count")
            choch = f.get("smc_choch_count")
            if bos is None:
                status = AgentExecutionStatus.DATA_UNAVAILABLE
                dq = "UNAVAILABLE"
                limitations.append("M05 price action structure unavailable.")
            else:
                findings = {
                    "bos_count": bos,
                    "choch_count": choch,
                    "external_bias": f.get("smc_bias_num"),
                }
                if (bos or 0) > 0 and (choch or 0) > 0:
                    status = AgentExecutionStatus.CONFLICTING_EVIDENCE
                    conflicting.append("Both BOS and CHoCH events present in recent structure.")
                supporting.append(f"Structure BOS={bos}, CHoCH={choch}")
                conf = 0.7

        elif aid == "AGENT_04":  # SMC Analyst
            ob = f.get("smc_active_ob_count")
            fvg = f.get("smc_active_fvg_count")
            if ob is None:
                status = AgentExecutionStatus.DATA_UNAVAILABLE
                dq = "UNAVAILABLE"
                limitations.append("M06 SMC zone data unavailable.")
            else:
                findings = {
                    "active_order_blocks": ob,
                    "active_fvg": fvg,
                    "liquidity_sweeps": f.get("smc_liquidity_sweeps"),
                }
                supporting.append(f"Active OB={ob}, FVG={fvg}")
                conf = 0.7

        elif aid == "AGENT_05":  # Buyer/Seller Analyst
            delta = f.get("of_net_delta")
            cvd_slope = f.get("of_cvd_slope")
            if delta is None:
                status = AgentExecutionStatus.DATA_UNAVAILABLE
                dq = "UNAVAILABLE"
                limitations.append("M07 buyer/seller delta unavailable.")
            else:
                findings = {
                    "net_delta": delta,
                    "delta_pct": f.get("of_delta_pct"),
                    "cvd_slope": cvd_slope,
                    "provenance": feat.provenance.get("m07_m08"),
                }
                if delta is not None and cvd_slope is not None and delta * cvd_slope < 0:
                    status = AgentExecutionStatus.CONFLICTING_EVIDENCE
                    conflicting.append("Latest bar delta opposes cumulative CVD slope.")
                supporting.append(
                    f"Delta={delta}, CVD slope={cvd_slope} ({feat.provenance.get('m07_m08')})"
                )
                conf = 0.68

        elif aid == "AGENT_06":  # Order Flow Analyst
            dom_imb = f.get("of_dom_imbalance")
            findings = {"dom_imbalance": dom_imb, "provenance": feat.provenance.get("m07_m08")}
            if dom_imb is None:
                limitations.append(
                    "Broker DOM unavailable; relying on ESTIMATED_TICK_FLOW provenance only."
                )
                dq = "PARTIAL"
            else:
                supporting.append(f"Broker DOM imbalance={dom_imb:.3f}")
            conf = 0.65

        elif aid == "AGENT_07":  # News Analyst
            cnt = f.get("news_article_count", 0.0) or 0.0
            sent = f.get("news_sentiment_mean")
            if cnt == 0:
                status = AgentExecutionStatus.DATA_UNAVAILABLE
                dq = "UNAVAILABLE"
                limitations.append(f"No M09 news articles mapped to {symbol}.")
            else:
                findings = {"article_count": cnt, "sentiment_mean": sent}
                supporting.append(f"{int(cnt)} mapped news articles, mean sentiment={sent}")
                conf = 0.7

        elif aid == "AGENT_08":  # Macroeconomic Analyst
            lock_active = bool(f.get("macro_lockout_active", 0.0))
            findings = {
                "macro_lockout_active": lock_active,
                "upcoming_events": ctx.get("upcoming_events_count", 0),
            }
            if lock_active:
                conflicting.append("Active M10 high-impact macro event restriction window.")
            supporting.append(f"Macro lockout active={lock_active}")
            conf = 0.8

        elif aid == "AGENT_09":  # Quant Analyst
            findings = {
                "ret_5": f.get("ret_5"),
                "ret_20": f.get("ret_20"),
                "realized_vol_20": f.get("realized_vol_20"),
                "anomaly_count": len(anomalies),
            }
            if f.get("ret_20") is None:
                status = AgentExecutionStatus.DATA_UNAVAILABLE
                dq = "UNAVAILABLE"
            else:
                if anomalies:
                    conflicting.append(f"{len(anomalies)} PyOD anomaly alert(s) detected.")
                supporting.append(f"20-bar realized vol={f.get('realized_vol_20')}")
                conf = 0.78

        elif aid == "AGENT_10":  # ML Prediction Analyst
            findings = {
                "regime": regime.current_regime.value,
                "regime_prob": regime.regime_probability,
                "bullish_prob": trend.bullish_prob,
                "bearish_prob": trend.bearish_prob,
                "forecast_volatility": vol.forecast_volatility,
                "calibration_method": cal.calibration_method,
                "brier_score": cal.brier_score,
            }
            if not trend.is_calibrated:
                limitations.append(
                    "Model probability is uncalibrated or sample count insufficient."
                )
            supporting.append(
                f"Regime={regime.current_regime.value}, "
                f"P(up)={trend.bullish_prob:.3f} ({cal.calibration_method})"
            )
            conf = trend.confidence

        elif aid == "AGENT_11":  # Strategy Selection Analyst (Advisory Only)
            reg = regime.current_regime.value
            if "UPTREND" in reg or "DOWNTREND" in reg or reg == "EXPANSION":
                cats = ["Trend Following", "Momentum", "Pullback / SMC Continuation"]
            elif reg in {"SIDEWAYS", "RANGE_BOUND", "COMPRESSION"}:
                cats = ["Mean Reversion", "Range Breakout Watch"]
            else:
                cats = ["Defensive / Low-Exposure Watch"]
            findings = {"suitable_categories": cats, "advisory_only": True, "regime_basis": reg}
            supporting.append(f"Regime {reg} aligns with {', '.join(cats)}.")
            limitations.append("Advisory only: M12 Strategy Registry owns strategy execution.")
            conf = regime.confidence

        elif aid == "AGENT_12":  # Risk Analyst (Advisory Only)
            risk_flags: list[str] = []
            if f.get("macro_lockout_active"):
                risk_flags.append("MACRO_EVENT_LOCKOUT")
            if vol.volatility_regime in {"ELEVATED", "EXTREME"}:
                risk_flags.append(f"VOLATILITY_{vol.volatility_regime}")
            if anomalies:
                risk_flags.append("PYOD_ANOMALY_PRESENT")
            findings = {
                "risk_flags": risk_flags,
                "advisory_only": True,
                "volatility_regime": vol.volatility_regime,
            }
            if risk_flags:
                conflicting.extend(risk_flags)
            supporting.append(f"Volatility regime={vol.volatility_regime}, flags={len(risk_flags)}")
            limitations.append("Advisory only: does not replace M18 Independent Risk Engine.")
            conf = 0.85

        elif aid == "AGENT_13":  # Execution Monitor Analyst (Read-only)
            mt5_h = ctx.get("mt5_health", {})
            if not mt5_h or mt5_h.get("status") != "connected":
                status = AgentExecutionStatus.DATA_UNAVAILABLE
                dq = "UNAVAILABLE"
                findings = {"mt5_status": mt5_h.get("status", "unknown")}
                limitations.append(
                    "MT5 terminal session not connected; execution monitoring unavailable."
                )
            else:
                findings = {"mt5_status": "connected", "trade_allowed": mt5_h.get("trade_allowed")}
                supporting.append("MT5 terminal connected.")
                conf = 0.9

        elif aid == "AGENT_14":  # Portfolio Analyst (Read-only)
            positions = ctx.get("open_positions")
            if positions is None:
                status = AgentExecutionStatus.DATA_UNAVAILABLE
                dq = "UNAVAILABLE"
                limitations.append("No live portfolio positions supplied in current phase.")
            else:
                findings = {"open_positions_count": len(positions)}
                conf = 0.8

        elif aid == "AGENT_15":  # Performance Analyst
            findings = {
                "brier_score": cal.brier_score,
                "roc_auc": cal.roc_auc,
                "ece": cal.ece,
                "sample_count": cal.sample_count,
                "drift_severity": drift.severity if drift else "UNKNOWN",
            }
            if drift and drift.challenger_recommended:
                conflicting.append(
                    f"Drift detected ({drift.severity}); Challenger review recommended."
                )
            supporting.append(f"OOS Brier={cal.brier_score}, ECE={cal.ece}, N={cal.sample_count}")
            conf = 0.82

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        return AgentResponse(
            agent_id=aid,
            agent_name=name,
            role=role,
            symbol=symbol,
            timeframe=timeframe,
            analysis_timestamp_utc=now,
            data_timestamp_utc=feat.timestamp_utc,
            input_references=refs,
            findings=findings,
            supporting_evidence=supporting,
            conflicting_evidence=conflicting,
            confidence=conf,
            data_quality=dq,
            limitations=limitations,
            execution_status=status,
            duration_ms=elapsed_ms,
            rag_citations=rag_cites[:2],
        )

    async def run_analysis(
        self,
        symbol: str,
        timeframe: str,
        context: dict[str, Any],
        timeout_seconds: float = 5.0,
    ) -> FinalIntelligenceReport:
        """Execute all 15 specialist agents inside a LangGraph StateGraph."""
        from langgraph.graph import END, START, StateGraph

        now = datetime.now(UTC)
        rag_cites = self.rag.search(f"{symbol} {timeframe} market regime SMC risk", top_k=3)
        context["rag_citations"] = rag_cites

        def make_node(spec: dict[str, str]):
            def _node(state: AgentGraphState) -> dict[str, Any]:
                try:
                    resp = self._run_single_agent(
                        spec, state["symbol"], state["timeframe"], state["context"]
                    )
                except Exception as exc:
                    resp = AgentResponse(
                        agent_id=spec["agent_id"],
                        agent_name=spec["name"],
                        role=spec["role"],
                        symbol=state["symbol"],
                        timeframe=state["timeframe"],
                        analysis_timestamp_utc=datetime.now(UTC),
                        data_quality="UNAVAILABLE",
                        limitations=[f"Agent failure isolated: {exc}"],
                        execution_status=AgentExecutionStatus.FAILED,
                    )
                updated = dict(state["reports"])
                updated[spec["agent_id"]] = resp
                return {"reports": updated}

            return _node

        graph = StateGraph(AgentGraphState)
        prev_node: str | None = None
        for spec in AGENT_SPECS:
            node_name = spec["agent_id"]
            graph.add_node(node_name, make_node(spec))
            if prev_node is None:
                graph.add_edge(START, node_name)
            else:
                graph.add_edge(prev_node, node_name)
            prev_node = node_name
        if prev_node is not None:
            graph.add_edge(prev_node, END)

        compiled = graph.compile()
        init_state: AgentGraphState = {
            "symbol": symbol,
            "timeframe": timeframe,
            "context": context,
            "reports": {},
        }

        final_state = await asyncio.wait_for(
            asyncio.to_thread(compiled.invoke, init_state),
            timeout=timeout_seconds,
        )
        reports: dict[str, AgentResponse] = final_state["reports"]

        agreements: list[str] = []
        disagreements: list[str] = []
        missing_data: list[str] = list(context["feature_snapshot"].missing_features)
        uncertainty_notes: list[str] = []

        for resp in reports.values():
            if resp.execution_status == AgentExecutionStatus.DATA_UNAVAILABLE:
                missing_data.append(f"{resp.agent_id} ({resp.agent_name}): unavailable")
            elif resp.execution_status == AgentExecutionStatus.CONFLICTING_EVIDENCE:
                disagreements.extend(resp.conflicting_evidence)
            elif resp.supporting_evidence:
                agreements.append(f"{resp.agent_id}: {resp.supporting_evidence[0]}")
            uncertainty_notes.extend(resp.limitations)

        report = FinalIntelligenceReport(
            report_id=f"REP-{uuid4().hex[:10]}",
            symbol=symbol,
            timeframe=timeframe,
            generated_at_utc=now,
            feature_snapshot=context["feature_snapshot"],
            regime=context["regime"],
            trend_forecast=context["trend_forecast"],
            volatility_forecast=context["volatility_forecast"],
            calibrated_probability=context["calibrated_probability"],
            anomalies=context["anomalies"],
            drift_status=context.get("drift_status"),
            explainability=context.get("explainability"),
            agent_reports=reports,
            agreements=agreements[:10],
            disagreements=sorted(set(disagreements)),
            missing_data=sorted(set(missing_data)),
            uncertainty_notes=sorted(set(uncertainty_notes)),
            rag_citations=rag_cites,
            executable_order=False,
        )
        self.latest_runs[report.report_id] = report
        return report
