CREATE TABLE IF NOT EXISTS daily_publish_state (
  day TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  reserved_count INTEGER NOT NULL,
  baseline_count INTEGER NOT NULL,
  utc_day TEXT NOT NULL,
  published_day TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_ledger (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  day TEXT NOT NULL,
  catalog_id TEXT NOT NULL UNIQUE,
  product_id TEXT,
  source TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS seo_telemetry (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_at TEXT NOT NULL,
  engine TEXT NOT NULL,
  indexed_count INTEGER DEFAULT 0,
  submitted_count INTEGER DEFAULT 0,
  status TEXT NOT NULL,
  payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS studio_generations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id TEXT NOT NULL,
  view_name TEXT NOT NULL,
  model TEXT NOT NULL,
  status TEXT NOT NULL,
  width INTEGER NOT NULL,
  height INTEGER NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS redirects (
  source_path TEXT PRIMARY KEY,
  target_path TEXT NOT NULL,
  status_code INTEGER NOT NULL DEFAULT 301
);

CREATE TABLE IF NOT EXISTS cron_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cron TEXT NOT NULL,
  action TEXT NOT NULL,
  status TEXT NOT NULL,
  details_json TEXT NOT NULL,
  ran_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_daily_ledger_day ON daily_ledger(day);
CREATE INDEX IF NOT EXISTS idx_seo_telemetry_run_at ON seo_telemetry(run_at);
CREATE INDEX IF NOT EXISTS idx_studio_generations_product ON studio_generations(product_id, created_at);
CREATE INDEX IF NOT EXISTS idx_cron_runs_ran_at ON cron_runs(ran_at);

CREATE TABLE IF NOT EXISTS affiliate_clicks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id TEXT NOT NULL,
  lang TEXT NOT NULL,
  world TEXT NOT NULL,
  page_path TEXT NOT NULL,
  target_host TEXT NOT NULL,
  country TEXT NOT NULL,
  referrer_host TEXT NOT NULL,
  clicked_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_affiliate_clicks_at ON affiliate_clicks(clicked_at);
CREATE INDEX IF NOT EXISTS idx_affiliate_clicks_product ON affiliate_clicks(product_id, clicked_at);

CREATE TABLE IF NOT EXISTS social_posts (
  platform TEXT NOT NULL,
  item_key TEXT NOT NULL,
  source_url TEXT NOT NULL,
  remote_id TEXT,
  remote_url TEXT,
  published_day TEXT NOT NULL,
  published_at TEXT NOT NULL,
  PRIMARY KEY (platform, item_key)
);

CREATE INDEX IF NOT EXISTS idx_social_posts_platform_day ON social_posts(platform, published_day);

CREATE TABLE IF NOT EXISTS social_tokens (
  platform TEXT PRIMARY KEY,
  access_token TEXT NOT NULL,
  expires_at TEXT,
  refreshed_at TEXT NOT NULL
);
