-- Cloudflare D1 (SQLite) Schema for $0/month Forever CineCut Store, Licensing & Admin Panel

CREATE TABLE IF NOT EXISTS admin_auth (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  current_code TEXT NOT NULL,
  rotated_at INTEGER NOT NULL,
  rotations_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS admin_sessions (
  token TEXT PRIMARY KEY,
  ip TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  exp INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  app_version TEXT NOT NULL DEFAULT '1.0.0',
  release_notes TEXT NOT NULL DEFAULT '',
  github_repo TEXT NOT NULL DEFAULT 'Danaemisdan/AI-editor',
  github_branch TEXT NOT NULL DEFAULT 'main',
  private_templates_url TEXT NOT NULL DEFAULT '',
  notify_webhook_url TEXT NOT NULL DEFAULT '',
  url_macos TEXT NOT NULL DEFAULT '',
  url_windows TEXT NOT NULL DEFAULT '',
  url_linux TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS accounts (
  account_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE,
  license_key TEXT NOT NULL UNIQUE,
  one_time_pin_10 TEXT NOT NULL,
  unlocked_templates TEXT NOT NULL, -- JSON array
  max_devices INTEGER NOT NULL DEFAULT 1,
  revoked INTEGER NOT NULL DEFAULT 0,
  usage_seconds INTEGER NOT NULL DEFAULT 0,
  render_count INTEGER NOT NULL DEFAULT 0,
  notes TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL,
  last_seen_at INTEGER,
  last_ip TEXT
);

CREATE TABLE IF NOT EXISTS devices (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  hostname TEXT NOT NULL,
  os_platform TEXT NOT NULL,
  cpu_arch TEXT NOT NULL,
  first_ip TEXT NOT NULL,
  last_ip TEXT NOT NULL,
  first_seen INTEGER NOT NULL,
  last_seen INTEGER NOT NULL,
  status TEXT NOT NULL, -- approved | pending_blocked | blocked
  UNIQUE(account_id, fingerprint)
);

CREATE TABLE IF NOT EXISTS alerts (
  alert_id TEXT PRIMARY KEY,
  severity TEXT NOT NULL,
  type TEXT NOT NULL,
  account_id TEXT NOT NULL,
  account_name TEXT NOT NULL,
  email TEXT NOT NULL,
  license_key TEXT NOT NULL,
  old_ip TEXT NOT NULL,
  known_device TEXT NOT NULL DEFAULT '-',
  new_ip TEXT NOT NULL,
  new_hostname TEXT NOT NULL,
  new_os TEXT NOT NULL,
  new_fingerprint TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  resolved INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS orders (
  order_id TEXT PRIMARY KEY,
  license_key TEXT NOT NULL,
  buyer_name TEXT NOT NULL,
  buyer_email TEXT NOT NULL,
  product_ids TEXT NOT NULL,
  currency TEXT NOT NULL,
  total_amount INTEGER NOT NULL,
  created_at INTEGER NOT NULL
);
