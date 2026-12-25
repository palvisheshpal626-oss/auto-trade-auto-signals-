export interface ServiceHealth {
  status: string;
  path?: string;
  journal_mode?: string;
  integrity_check?: string;
  migrations_applied?: number;
  outbox_pending?: number;
  version?: string;
  parquet_dir?: string;
  configured?: boolean;
  url?: string;
  latency_ms?: number;
  error?: string;
  note?: string;
  package_installed?: boolean;
  python_architecture?: string;
  terminal_installed?: boolean;
  terminal_path?: string;
  terminal?: {
    name?: string | null;
    company?: string | null;
    build?: number | null;
    connected?: boolean;
    trade_allowed?: boolean;
    path?: string | null;
  } | null;
  account?: {
    login?: number | null;
    server?: string | null;
    currency?: string | null;
    leverage?: number | null;
    trade_mode?: string;
    trade_allowed?: boolean;
    balance?: number | null;
    equity?: number | null;
    margin_free?: number | null;
  } | null;
  storage_buckets_count?: number;
}

export interface ModuleInfo {
  id: string;
  name: string;
  layer: string;
  status: string;
}

export interface SystemStatusResponse {
  status: string;
  app_name: string;
  version: string;
  environment: string;
  trading_mode: "PAPER" | "LIVE";
  timestamp_utc: string;
  runtime: {
    python_version: string;
    platform: string;
    architecture: string;
    host: string;
    port: number;
  };
  services: {
    sqlite: ServiceHealth;
    duckdb: ServiceHealth;
    redis: ServiceHealth;
    supabase: ServiceHealth;
    mt5: ServiceHealth;
  };
  modules?: ModuleInfo[];
  phase?: {
    current: string;
    live_trading_enabled: boolean;
    paper_trading_enabled: boolean;
  };
}

export interface SystemSettingsResponse {
  timestamp_utc: string;
  settings: {
    app_name: string;
    app_version: string;
    environment: string;
    trading_mode: string;
    backend_host: string;
    backend_port: number;
    log_level: string;
    mt5: {
      terminal_path: string;
      login_configured: boolean;
      password_configured: boolean;
      server: string | null;
    };
    storage: {
      redis_enabled: boolean;
      redis_url: string;
      sqlite_path: string;
      duckdb_path: string;
      parquet_dir: string;
    };
    supabase: {
      url_configured: boolean;
      service_role_key_configured: boolean;
    };
  };
}

// --- Phase 2 M01 Market Data Types ---

export interface NormalizedSymbol {
  broker_symbol: string;
  internal_symbol: string;
  category: "FOREX" | "CRYPTO" | "METALS" | "INDICES" | "OTHER";
  description: string;
  digits: number;
  point: number;
  tick_size: number;
  tick_value: number;
  contract_size: number;
  volume_min: number;
  volume_max: number;
  volume_step: number;
  spread: number;
  visible: boolean;
  bid: number | null;
  ask: number | null;
  last: number | null;
  availability_status: string;
  validity_status: string;
}

export interface NormalizedTick {
  broker_symbol: string;
  internal_symbol: string;
  bid: number | null;
  ask: number | null;
  last: number | null;
  volume: number;
  broker_timestamp_utc: string | null;
  local_receipt_utc: string;
  spread: number | null;
  mid_price: number | null;
  freshness_seconds: number | null;
  data_source: string;
  validity_status: string;
  rejection_reasons: string[];
}

export interface NormalizedCandle {
  broker_symbol: string;
  internal_symbol: string;
  timeframe: string;
  timestamp_utc: string;
  open: number;
  high: number;
  low: number;
  close: number;
  tick_volume: number;
  real_volume: number | null;
  spread: number | null;
  validity_status: string;
}

export interface CandleGap {
  symbol: string;
  timeframe: string;
  from_utc: string;
  to_utc: string;
  missing_seconds: number;
}

export interface TimeframeInfo {
  code: string;
  seconds: number;
  description: string;
}

export interface MarketDataHealthResponse {
  timestamp_utc: string;
  mt5: ServiceHealth;
  metrics: {
    ticks_received: number;
    ticks_accepted: number;
    ticks_rejected: number;
    stale_ticks: number;
    duplicate_ticks: number;
    candles_processed: number;
    candles_rejected: number;
    gaps_detected: number;
    connection_failures: number;
    symbols_discovered: number;
    last_processing_latency_ms: number;
  };
  active_ws_subscribers: number;
}

// --- Phase 3 M02 Multi-Market Scanner Types ---

export interface ScannerSnapshot {
  rank: number;
  broker_symbol: string;
  internal_symbol: string;
  category: "FOREX" | "CRYPTO" | "METALS" | "INDICES" | "OTHER";
  sub_category: string;
  bid: number | null;
  ask: number | null;
  mid_price: number | null;
  spread: number | null;
  spread_points: number | null;
  spread_condition: string;
  price_movement_pct: number;
  volatility_pct: number;
  tick_updates_count: number;
  last_tick_utc: string | null;
  freshness_seconds: number | null;
  market_session: string;
  scanner_status: string;
  is_tradable: boolean;
  rejection_reasons: string[];
  ranking_score: number;
  pinned: boolean;
  provider?: string;
  market?: string;
  data_state?: string;
  volume_type?: string;
  candle_count?: number;
  timeframes_analyzed?: string[];
  indicator_status?: string;
  indicators_summary?: Record<string, unknown>;
  mtf_agreement?: string;
  mtf_conflicting?: boolean;
  market_regime?: string;
  patterns_count?: number;
  pattern_names?: string[];
  signal_id?: string | null;
  signal_direction?: string;
  signal_lifecycle?: string | null;
  signal_rejection_reasons?: string[];
  execution_eligible?: boolean;
  last_analysis_utc?: string | null;
  analysis_error?: string | null;
}

export interface ScannerOverview {
  total_discovered: number;
  total_scanned: number;
  active_forex: number;
  active_crypto: number;
  stale_count: number;
  wide_spread_count: number;
  market_closed_count: number;
  untradeable_count: number;
  latest_scan_duration_ms: number;
  scheduler_running: boolean;
  timestamp_utc: string;
  last_scan_id?: string | null;
  selected_count?: number;
  data_ok_count?: number;
  data_failed_count?: number;
  historical_available_count?: number;
  analysis_completed_count?: number;
  ta_analyzed_count?: number;
  mtf_analyzed_count?: number;
  patterns_detected_count?: number;
  signals_generated_count?: number;
  signals_rejected_count?: number;
  ranked_opportunities_count?: number;
  unsupported_count?: number;
  failure_reasons?: Record<string, number>;
  coverage_funnel?: Record<string, number>;
  provider_summaries?: ScannerProviderSummary[];
}

export interface ScannerProviderSummary {
  provider: string;
  group: string;
  scan_id?: string | null;
  total_available: number;
  total_selected?: number;
  total_scanned: number;
  succeeded: number;
  failed: number;
  skipped: number;
  stale: number;
  market_closed?: number;
  historical_ok?: number;
  ta_analyzed?: number;
  mtf_analyzed?: number;
  patterns_detected_cycle?: number;
  patterns_persisted?: number;
  signals_generated?: number;
  signals_rejected?: number;
  signals_persisted_total?: number;
  signals_persisted_directional?: number;
  signals_persisted_rejected?: number;
  opportunity_count?: number;
  persisted_symbols?: number;
  persisted_ta_ok?: number;
  persisted_mtf_ok?: number;
  timeframes?: string[];
  duration_ms?: number;
  last_scan_end_utc?: string | null;
  last_error?: string | null;
  source?: string;
}

export interface Watchlist {
  id: string;
  name: string;
  category_filter: string | null;
  symbols: string[];
  pinned_symbols: string[];
  is_default: boolean;
}
