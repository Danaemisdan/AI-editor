"""
CineCut Studio Production Admin Panel (`/admin`) — 21st.dev Monochrome Theme
Gated by single-use rotating 10-digit passcode.
"""


def get_admin_panel_html() -> str:
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>CineCut Admin &amp; Anti-Leak Licensing</title>
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='15' fill='%23fafafa'/%3E%3Cpath d='M29 19H18a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z' fill='%2309090b'/%3E%3Cpath d='M51 19H40a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z' fill='%2309090b'/%3E%3Cpolygon points='44,28.5 52,32 44,35.5' fill='%2309090b'/%3E%3C/svg%3E" />
  <style>
    :root {
      --bg: #09090b; --surface: #111114; --surface-2: #18181b;
      --border: #27272a; --border-hi: #3f3f46;
      --text: #fafafa; --muted: #a1a1aa; --dim: #71717a;
      --red: #ef4444; --green: #22c55e;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, 'Inter', 'Segoe UI', sans-serif;
      background: var(--bg); color: var(--text); line-height: 1.45;
      background-image: radial-gradient(rgba(255,255,255,0.04) 1px, transparent 1px);
      background-size: 24px 24px;
    }
    .container { max-width: 1280px; margin: 0 auto; padding: 0 24px; }
    .topbar { border-bottom: 1px solid var(--border); background: rgba(17,17,20,0.92); backdrop-filter: blur(12px); }
    .nav { height: 60px; display: flex; align-items: center; justify-content: space-between; gap: 16px; }
    .brand { font-weight: 600; font-size: 15px; display: flex; align-items: center; gap: 10px; letter-spacing: -0.02em; }
    .mark { width: 26px; height: 26px; border-radius: 6px; background: var(--text); color: var(--bg); display: grid; place-items: center; font-weight: 800; font-size: 12px; }
    .btn {
      display: inline-flex; align-items: center; justify-content: center; gap: 6px;
      padding: 8px 14px; border-radius: 7px; border: 1px solid var(--border);
      background: var(--surface-2); color: var(--text); font-size: 12.5px; font-weight: 500; cursor: pointer; text-decoration: none;
    }
    .btn:hover { border-color: var(--border-hi); background: #202024; }
    .btn-sm { padding: 5px 9px; font-size: 11.5px; }
    .btn-primary { background: var(--text); color: var(--bg); border-color: var(--text); font-weight: 600; }
    .btn-primary:hover { background: #e4e4e7; }
    .btn-danger { background: rgba(239,68,68,0.14); color: #fca5a5; border-color: rgba(239,68,68,0.35); }
    .btn-green { background: rgba(34,197,94,0.14); color: #86efac; border-color: rgba(34,197,94,0.35); }

    .login-wrap { min-height: calc(100vh - 60px); display: grid; place-items: center; padding: 24px; }
    .login-card { width: 100%; max-width: 420px; background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 28px; }
    .input { width: 100%; padding: 10px 12px; border-radius: 7px; border: 1px solid var(--border); background: var(--bg); color: var(--text); font-size: 14px; }
    .input:focus { outline: none; border-color: var(--text); }
    label { display: block; font-size: 12px; font-weight: 500; color: var(--muted); margin-bottom: 6px; }

    .dash { display: none; padding: 28px 0 60px; }
    .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-bottom: 20px; }
    .card { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 20px; margin-bottom: 20px; }
    .card h2 { font-size: 16px; font-weight: 600; margin-bottom: 4px; }
    .sub { font-size: 12.5px; color: var(--muted); margin-bottom: 14px; }
    .code-pill {
      display: inline-flex; align-items: center; gap: 12px; padding: 10px 16px; border-radius: 8px;
      background: var(--bg); border: 1px dashed var(--border-hi); font-family: monospace; font-size: 20px; font-weight: 700; color: var(--text); letter-spacing: 2px;
    }

    table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    th, td { text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--border); vertical-align: top; }
    th { color: var(--muted); font-weight: 500; font-size: 11.5px; text-transform: uppercase; letter-spacing: 0.04em; }
    .badge { display: inline-block; padding: 2px 7px; border-radius: 5px; font-size: 11px; font-weight: 600; border: 1px solid var(--border); color: var(--muted); }
    .b-crit { background: rgba(239,68,68,0.16); color: #fca5a5; border-color: rgba(239,68,68,0.35); }
    .b-ok { background: rgba(34,197,94,0.14); color: #86efac; border-color: rgba(34,197,94,0.35); }
    .mono { font-family: monospace; font-size: 11.5px; color: #d4d4d8; }

    .tpl-toolbar { display: grid; grid-template-columns: 2fr 1fr 1fr auto auto; gap: 10px; margin-bottom: 12px; align-items: center; }
    .tpl-catalog-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 10px; max-height: 290px; overflow-y: auto; padding-right: 4px; }
    .tpl-card-opt {
      text-align: left; padding: 12px; border-radius: 8px; border: 1px solid var(--border);
      background: var(--bg); color: var(--text); cursor: pointer; display: flex; flex-direction: column; gap: 6px;
    }
    .tpl-card-opt:hover { border-color: var(--border-hi); }
    .tpl-card-opt.selected { border-color: var(--text); background: var(--surface-2); }

    @media (max-width: 900px) { .grid-2, .tpl-toolbar { grid-template-columns: 1fr; } }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="container nav">
      <div class="brand"><svg width="26" height="26" viewBox="0 0 64 64" style="border-radius:6px;display:block;"><rect width="64" height="64" rx="15" fill="#fafafa"/><path d="M29 19H18a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><path d="M51 19H40a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><polygon points="44,28.5 52,32 44,35.5" fill="#09090b"/></svg><span>CineCut Owner Admin</span></div>
      <div style="display:flex; gap:10px; align-items:center;">
        <span class="badge" id="adminSyncBadge">Isolated Owner Console</span>
        <button class="btn btn-sm" id="btnSyncCloud" onclick="refreshDashboard(true)" style="display:none;">Sync Cloud</button>
        <button class="btn btn-sm" id="btnAdminLogout" onclick="adminSignOut()" style="display:none;">Sign Out</button>
      </div>
    </div>
  </header>

  <section class="login-wrap" id="loginGate">
    <div class="login-card">
      <h1 style="font-size:20px; margin-bottom:6px; font-weight:600;">Admin Verification</h1>
      <p style="font-size:13px; color:var(--muted); margin-bottom:18px;">
        Enter the current single-use <strong>10-digit Admin Code</strong> from <code>admin/admin_current_code.txt</code>.
        It automatically rotates to a new 10-digit code after every login.
      </p>
      <div style="margin-bottom:14px;">
        <label for="adminCodeInput">10-Digit Rotating Code</label>
        <input id="adminCodeInput" class="input" type="password" maxlength="10" placeholder="0000000000" style="font-family:monospace; letter-spacing:2px;" />
      </div>
      <button class="btn btn-primary" style="width:100%;" onclick="adminLogin()">Verify &amp; Unlock Admin</button>
      <div id="loginErr" style="margin-top:12px; font-size:12.5px; color:var(--red);"></div>
    </div>
  </section>

  <main class="container dash" id="adminDash">
    <div class="grid-2">
      <div class="card" style="margin-bottom:0;">
        <h2>Next Single-Use 10-Digit Code</h2>
        <p class="sub">Auto-rotates immediately after every login (<code>admin/admin_current_code.txt</code>).</p>
        <div style="display:flex; align-items:center; gap:12px; flex-wrap:wrap;">
          <div class="code-pill" id="nextCodeBox">----------</div>
          <button class="btn" onclick="rotateAdminCode()">Rotate Now</button>
        </div>
        <div id="rotInfo" style="margin-top:10px; font-size:12px; color:var(--muted);"></div>
      </div>

      <div class="card" style="margin-bottom:0;">
        <h2>Generate User Name &amp; License Key</h2>
        <p class="sub">Issues Name + hardware-bound License Key + rotating 10-digit PIN (email optional).</p>
        <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-bottom:10px;">
          <div><label>Buyer Name</label><input id="accName" class="input" placeholder="e.g. Rahul Sharma" /></div>
          <div><label>Email (Optional)</label><input id="accEmail" class="input" placeholder="Optional buyer@email.com" /></div>
        </div>
        <div style="margin-bottom:10px;">
          <label>Custom License Key (Leave blank to auto-generate)</label>
          <input id="accKey" class="input" placeholder="Auto-generated: CCUT-XXXX-XXXX-XXXX" style="font-family:monospace;" />
        </div>
        <div style="display:flex; gap:12px; align-items:center; justify-content:space-between; margin-bottom:12px; flex-wrap:wrap; font-size:12.5px;">
          <span style="color:var(--muted);">Assigned Templates: <strong id="createTplCount" style="color:var(--text);">2 selected</strong> (configure below)</span>
          <div style="display:flex; align-items:center; gap:6px;">
            <span style="font-size:12px; color:var(--muted);">Max Laptops:</span>
            <input id="accMaxDev" class="input" type="number" value="1" min="1" max="10" style="width:68px; padding:6px 8px;" />
          </div>
        </div>
        <div style="display:flex; gap:8px; flex-wrap:wrap;">
          <button class="btn btn-primary" onclick="createAccount()">Generate Name &amp; License Key</button>
          <button class="btn" onclick="quickRandomAccount()">Auto-Fill Name &amp; Generate</button>
        </div>
        <div id="accErr" style="margin-top:8px; font-size:12px; color:var(--red);"></div>
        <div id="issuedCredBox" style="display:none; margin-top:12px; padding:12px; border-radius:8px; background:var(--bg); border:1px solid var(--border-hi); font-size:12.5px;">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
            <div>
              <div style="font-weight:600; color:var(--green); margin-bottom:4px;">Credentials Issued</div>
              <div class="mono" id="issuedCredText"></div>
            </div>
            <button class="btn" onclick="copyIssuedCreds()">Copy</button>
          </div>
        </div>
      </div>
    </div>

    <div class="card" id="templateAccessSection">
      <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:12px; flex-wrap:wrap; margin-bottom:12px;">
        <div>
          <h2>Template Access Assignment (<span id="tplTotalBadge">0</span> available &bull; <span id="tplSelBadge">0 selected</span>)</h2>
          <p class="sub" style="margin-bottom:0;">Search and filter across all templates. Apply selections to New Account creation or update any existing buyer.</p>
        </div>
        <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
          <select id="tplTargetAccount" class="input" style="width:auto; min-width:230px; padding:7px 10px; font-size:12.5px;" onchange="onTargetAccountChange()">
            <option value="__new__">Apply to: New Account (Above)</option>
          </select>
          <div id="existingTplActions" style="display:none; gap:6px; flex-wrap:wrap;">
            <button class="btn btn-primary btn-sm" onclick="saveTemplatesForExistingAccount('add')">Grant Selected (+ Add)</button>
            <button class="btn btn-sm" onclick="saveTemplatesForExistingAccount('replace')">Replace All</button>
            <button class="btn btn-danger btn-sm" onclick="saveTemplatesForExistingAccount('remove')">Remove (-)</button>
          </div>
        </div>
      </div>
      <div class="tpl-toolbar">
        <input id="tplSearchInput" class="input" placeholder="Search templates by name, language, or ID..." oninput="renderTemplateCatalog()" />
        <select id="tplTypeFilter" class="input" onchange="renderTemplateCatalog()">
          <option value="all">All Types</option>
          <option value="movie_recap">Movie Recap</option>
          <option value="movie_review">Movie Review / Trolls</option>
          <option value="qwen_svg">Qwen-SVG Motion</option>
          <option value="custom">Custom / Other</option>
        </select>
        <select id="tplLangFilter" class="input" onchange="renderTemplateCatalog()">
          <option value="all">All Languages</option>
          <option value="te">Telugu</option>
          <option value="hi">Hindi</option>
          <option value="ta">Tamil</option>
          <option value="en">English</option>
        </select>
        <button class="btn" onclick="selectFilteredTemplates()">Select Filtered</button>
        <button class="btn" onclick="clearSelectedTemplates()">Clear</button>
      </div>
      <div class="tpl-catalog-grid" id="tplCatalogGrid"></div>
      <div id="tplSaveMsg" style="margin-top:10px; font-size:12.5px; color:var(--green);"></div>
    </div>

    <div class="card">
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <div>
          <h2>New-Device &amp; Leak Alerts (<span id="alertCount">0</span>)</h2>
          <p class="sub">Fires whenever an account opens on a new laptop fingerprint or new IP.</p>
        </div>
        <button class="btn" onclick="refreshDashboard()">Refresh</button>
      </div>
      <div style="overflow-x:auto;">
        <table>
          <thead><tr><th>Type</th><th>User</th><th>License</th><th>Known Device / IP</th><th>New Laptop / IP &amp; Fingerprint</th><th>Actions</th></tr></thead>
          <tbody id="alertsBody"></tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:12px; flex-wrap:wrap; margin-bottom:12px;">
        <div>
          <h2>User Accounts, Usage Telemetry &amp; Access (<span id="userMatchCount">0</span>)</h2>
          <p class="sub" style="margin-bottom:0;">Search users, filter by issue date/time or active status, inspect usage duration, and grant/revoke templates manually.</p>
        </div>
        <button class="btn btn-sm" onclick="clearUserFilters()">Reset Filters</button>
      </div>
      <div style="display:grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap:8px; margin-bottom:14px;">
        <input id="userSearchInput" class="input" placeholder="Search name, email, key, PIN, IP, laptop..." oninput="renderAccountsTable()" />
        <select id="userStatusFilter" class="input" onchange="renderAccountsTable()">
          <option value="all">All Statuses</option>
          <option value="active">Active (Paid)</option>
          <option value="online">Online Now (&lt;15m)</option>
          <option value="activated">Device Bound</option>
          <option value="unactivated">Not Activated</option>
          <option value="revoked">Revoked</option>
        </select>
        <select id="userDatePreset" class="input" onchange="onDatePresetChange()">
          <option value="all">Any Issue Date</option>
          <option value="today">Issued Today</option>
          <option value="7d">Last 7 Days</option>
          <option value="30d">Last 30 Days</option>
        </select>
        <input id="userDateFrom" class="input" type="date" title="Issued From Date" onchange="renderAccountsTable()" />
        <input id="userDateTo" class="input" type="date" title="Issued To Date" onchange="renderAccountsTable()" />
        <select id="userSortBy" class="input" onchange="renderAccountsTable()">
          <option value="newest">Newest Issued</option>
          <option value="oldest">Oldest Issued</option>
          <option value="most_used">Most Used Time</option>
          <option value="recent_active">Recently Active</option>
          <option value="most_renders">Most Renders</option>
        </select>
      </div>
      <div style="overflow-x:auto;">
        <table>
          <thead><tr><th>User &amp; Issued</th><th>License &amp; 10-Digit PIN</th><th>Templates</th><th>Laptops &amp; IP Addresses</th><th>Activity &amp; Usage</th><th>Actions</th></tr></thead>
          <tbody id="accountsBody"></tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <h2>GitHub Auto-Update &amp; Leak Webhook</h2>
      <p class="sub">Push code (<code>git push</code>) or publish a GitHub Release — desktop apps automatically pull &amp; apply updates on restart, even if this Admin server is offline.</p>
      <div style="display:grid; grid-template-columns:2fr 1fr; gap:12px; margin-bottom:12px;">
        <div><label>GitHub Repository (<code>owner/repo</code>)</label><input id="setGhRepo" class="input" placeholder="e.g. Danaemisdan/AI-editor" /></div>
        <div><label>Branch (Auto-pull on push)</label><input id="setGhBranch" class="input" placeholder="main" /></div>
        <div style="grid-column:span 2;"><label>Private Templates JSON URL (Server-Only / Optional GitHub Raw)</label><input id="setPrivateTpls" class="input" placeholder="https://raw.githubusercontent.com/<user>/<private-templates-repo>/main/templates.json" /></div>
        <div style="grid-column:span 2;"><label>Alert Webhook URL (Discord / Slack / Telegram Relay)</label><input id="setWebhook" class="input" placeholder="https://discord.com/api/webhooks/..." /></div>
      </div>
      <details style="margin-bottom:14px; font-size:12.5px; color:var(--muted);">
        <summary style="cursor:pointer; margin-bottom:10px;">Optional Manual Version &amp; Custom Installer CDN Overrides</summary>
        <div style="display:grid; grid-template-columns:1fr 2fr; gap:12px; padding-top:6px;">
          <div><label>Manual App Version Tag</label><input id="setAppVer" class="input" placeholder="1.0.0" /></div>
          <div><label>Release Notes</label><input id="setRelNotes" class="input" placeholder="Bug fixes and performance updates" /></div>
          <div><label>macOS Update URL</label><input id="setUrlMac" class="input" placeholder="https://github.com/.../CineCut-Studio-macOS.zip" /></div>
          <div><label>Windows Update URL</label><input id="setUrlWin" class="input" placeholder="https://github.com/.../CineCut-Studio-Windows.zip" /></div>
          <div style="grid-column:span 2;"><label>Linux Update URL</label><input id="setUrlLin" class="input" placeholder="https://github.com/.../CineCut-Studio-Linux.tar.gz" /></div>
        </div>
      </details>
      <button class="btn btn-primary" onclick="saveSettings()">Save Settings</button>
      <span id="setMsg" style="margin-left:12px; font-size:12.5px; color:var(--green);"></span>
    </div>
  </main>

  <script>
    let adminToken = sessionStorage.getItem('cc_admin_token') || '';

    async function adminLogin() {
      const code = document.getElementById('adminCodeInput').value.trim();
      const res = await fetch('/api/admin/login', {
        method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({ code })
      });
      const data = await res.json();
      if (!res.ok) {
        document.getElementById('loginErr').textContent = data.detail || 'Invalid 10-digit passcode';
        return;
      }
      adminToken = data.token;
      sessionStorage.setItem('cc_admin_token', adminToken);
      document.getElementById('loginGate').style.display = 'none';
      document.getElementById('adminDash').style.display = 'block';
      document.getElementById('btnSyncCloud').style.display = 'inline-flex';
      document.getElementById('btnAdminLogout').style.display = 'inline-flex';
      await refreshDashboard(false);
    }

    function adminSignOut() {
      sessionStorage.removeItem('cc_admin_token');
      adminToken = '';
      document.getElementById('loginGate').style.display = 'grid';
      document.getElementById('adminDash').style.display = 'none';
      document.getElementById('btnSyncCloud').style.display = 'none';
      document.getElementById('btnAdminLogout').style.display = 'none';
      document.getElementById('adminSyncBadge').textContent = 'Isolated Owner Console';
    }

    async function apiAdmin(path, opts = {}) {
      const headers = { ...(opts.headers || {}), 'X-Admin-Token': adminToken };
      const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
      const timer = ctrl ? setTimeout(() => ctrl.abort(), 18000) : null;
      let res;
      try {
        res = await fetch(path, { ...opts, headers, signal: ctrl ? ctrl.signal : undefined });
      } finally {
        if (timer) clearTimeout(timer);
      }
      if (res.status === 401) {
        adminSignOut();
        throw new Error('Admin session expired — enter your 10-digit code.');
      }
      return res;
    }

    let _bgSyncTimer = null;
    async function refreshDashboard(forceSync = false) {
      const syncBadge = document.getElementById('adminSyncBadge');
      const syncBtn = document.getElementById('btnSyncCloud');
      if (syncBadge) syncBadge.textContent = forceSync ? 'Syncing Cloudflare D1...' : 'Loading telemetry...';
      if (syncBtn && forceSync) { syncBtn.disabled = true; syncBtn.textContent = 'Syncing...'; }
      try {
        const res = await apiAdmin('/api/admin/dashboard' + (forceSync ? '?sync=1' : ''));
        if (!res.ok) {
          const errD = await res.json().catch(() => ({}));
          throw new Error(errD.detail || ('HTTP ' + res.status));
        }
        const data = await res.json();
        document.getElementById('nextCodeBox').textContent = data.admin_auth.current_code;
        document.getElementById('rotInfo').textContent = `Rotations performed: ${data.admin_auth.rotations_count}` +
          (data.admin_auth.cloud_synced
            ? ` • Cloudflare D1 Sync: Active${data.admin_auth.cloud_admin_code ? ' • Web /admin Code: ' + data.admin_auth.cloud_admin_code : ''}`
            : (data.admin_auth.cloud_syncing ? ' • Cloudflare D1 Syncing in background...' : ' • Local Snapshot Active'));
        if (syncBadge) {
          syncBadge.textContent = data.admin_auth.cloud_synced ? 'D1 Synced' : (data.admin_auth.cloud_syncing ? 'Syncing D1...' : 'Local Ready');
        }
        if (data.admin_auth.cloud_syncing && !_bgSyncTimer) {
          _bgSyncTimer = setTimeout(() => { _bgSyncTimer = null; refreshDashboard(false); }, 2400);
        }

      const st = data.settings || {};
      const ru = st.release_urls || {};
      document.getElementById('setGhRepo').value = st.github_repo || '';
      document.getElementById('setGhBranch').value = st.github_branch || 'main';
      document.getElementById('setPrivateTpls').value = st.private_templates_url || '';
      document.getElementById('setAppVer').value = st.app_version || '1.0.0';
      document.getElementById('setRelNotes').value = st.release_notes || '';
      document.getElementById('setWebhook').value = st.notify_webhook_url || '';
      document.getElementById('setUrlMac').value = ru.macos || '';
      document.getElementById('setUrlWin').value = ru.windows || '';
      document.getElementById('setUrlLin').value = ru.linux || '';

      catalogTemplates = data.available_templates || [];
      if (!tplInitialized && catalogTemplates.length) {
        selectedTemplateIds = new Set(catalogTemplates.map(t => t.id));
        tplInitialized = true;
      }
      renderTemplateCatalog();

      const alerts = data.alerts || [];
      document.getElementById('alertCount').textContent = String(alerts.filter(a => !a.resolved).length);
      document.getElementById('alertsBody').innerHTML = alerts.length ? alerts.map(a => `
        <tr>
          <td><span class="badge ${a.severity === 'critical' ? 'b-crit' : ''}">${a.type}</span></td>
          <td><strong>${a.account_name}</strong><br><span style="color:var(--muted);">${a.email}</span></td>
          <td class="mono">${a.license_key}</td>
          <td>${a.known_device || '-'}<br><span class="mono">IP: ${a.old_ip || '-'}</span></td>
          <td><strong>${a.new_hostname}</strong> (${a.new_os})<br><span class="mono">IP: ${a.new_ip} | FP: ${String(a.new_fingerprint).slice(0,14)}...</span></td>
          <td>
            ${!a.resolved && a.severity === 'critical'
              ? `<button class="btn btn-green" onclick="deviceAction('${a.account_id}','${a.new_fingerprint}','approve')">Approve</button>
                 <button class="btn btn-danger" onclick="deviceAction('${a.account_id}','${a.new_fingerprint}','block')">Block</button>`
              : '<span style="color:var(--dim);">Logged</span>'}
          </td>
        </tr>
      `).join('') : '<tr><td colspan="6" style="color:var(--muted);">No security alerts recorded yet.</td></tr>';

      cachedAccounts = data.accounts || [];
      const accs = cachedAccounts;
      const selEl = document.getElementById('tplTargetAccount');
      const prevTarget = selEl.value || '__new__';
      selEl.innerHTML = '<option value="__new__">Apply to: New Account (Above)</option>' +
        accs.map(a => `<option value="${a.account_id}">${a.name} — ${a.license_key}</option>`).join('');
      if ([...selEl.options].some(o => o.value === prevTarget)) selEl.value = prevTarget;

      renderAccountsTable();
      } catch (err) {
        if (syncBadge) syncBadge.textContent = 'Load Failed: ' + (err && err.message ? err.message : err);
        document.getElementById('rotInfo').textContent = 'Could not load dashboard: ' + (err && err.message ? err.message : err);
      } finally {
        if (syncBtn) { syncBtn.disabled = false; syncBtn.textContent = 'Sync Cloud'; }
      }
    }

    function fmtTs(unixSec) {
      if (!unixSec) return '—';
      const d = new Date(Number(unixSec) * 1000);
      return d.toLocaleString(undefined, { year:'numeric', month:'short', day:'2-digit', hour:'2-digit', minute:'2-digit' });
    }

    function fmtDuration(sec) {
      const s = Math.max(0, Number(sec || 0));
      const h = Math.floor(s / 3600);
      const m = Math.floor((s % 3600) / 60);
      if (h > 0) return `${h}h ${m}m`;
      if (m > 0) return `${m}m`;
      return `${s}s`;
    }

    function onDatePresetChange() {
      const p = document.getElementById('userDatePreset').value;
      const now = new Date();
      const toStr = d => d.toISOString().slice(0, 10);
      if (p === 'all') {
        document.getElementById('userDateFrom').value = '';
        document.getElementById('userDateTo').value = '';
      } else if (p === 'today') {
        document.getElementById('userDateFrom').value = toStr(now);
        document.getElementById('userDateTo').value = toStr(now);
      } else if (p === '7d') {
        const d = new Date(now.getTime() - 7 * 86400 * 1000);
        document.getElementById('userDateFrom').value = toStr(d);
        document.getElementById('userDateTo').value = toStr(now);
      } else if (p === '30d') {
        const d = new Date(now.getTime() - 30 * 86400 * 1000);
        document.getElementById('userDateFrom').value = toStr(d);
        document.getElementById('userDateTo').value = toStr(now);
      }
      renderAccountsTable();
    }

    function clearUserFilters() {
      document.getElementById('userSearchInput').value = '';
      document.getElementById('userStatusFilter').value = 'all';
      document.getElementById('userDatePreset').value = 'all';
      document.getElementById('userDateFrom').value = '';
      document.getElementById('userDateTo').value = '';
      document.getElementById('userSortBy').value = 'newest';
      renderAccountsTable();
    }

    function getFilteredSortedAccounts() {
      const q = (document.getElementById('userSearchInput').value || '').trim().toLowerCase();
      const stFilter = document.getElementById('userStatusFilter').value || 'all';
      const dFrom = document.getElementById('userDateFrom').value;
      const dTo = document.getElementById('userDateTo').value;
      const sortBy = document.getElementById('userSortBy').value || 'newest';
      const nowSec = Math.floor(Date.now() / 1000);

      const fromSec = dFrom ? Math.floor(new Date(dFrom + 'T00:00:00').getTime() / 1000) : null;
      const toSec = dTo ? Math.floor(new Date(dTo + 'T23:59:59').getTime() / 1000) : null;

      let list = cachedAccounts.filter(acc => {
        const devs = acc.devices || [];
        const isOnline = Boolean(acc.last_seen_at && (nowSec - Number(acc.last_seen_at)) < 900 && !acc.revoked);
        if (stFilter === 'active' && acc.revoked) return false;
        if (stFilter === 'revoked' && !acc.revoked) return false;
        if (stFilter === 'online' && !isOnline) return false;
        if (stFilter === 'activated' && !devs.length) return false;
        if (stFilter === 'unactivated' && devs.length) return false;

        const ca = Number(acc.created_at || 0);
        if (fromSec !== null && ca < fromSec) return false;
        if (toSec !== null && ca > toSec) return false;

        if (q) {
          const devHay = devs.map(d => `${d.hostname} ${d.os_platform} ${d.last_ip} ${d.fingerprint}`).join(' ');
          const hay = `${acc.name} ${acc.email} ${acc.license_key} ${acc.one_time_pin_10} ${acc.last_ip || ''} ${(acc.unlocked_templates||[]).join(' ')} ${devHay}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });

      list.sort((a, b) => {
        if (sortBy === 'oldest') return Number(a.created_at || 0) - Number(b.created_at || 0);
        if (sortBy === 'most_used') return Number(b.usage_seconds || 0) - Number(a.usage_seconds || 0);
        if (sortBy === 'recent_active') return Number(b.last_seen_at || 0) - Number(a.last_seen_at || 0);
        if (sortBy === 'most_renders') return Number(b.render_count || 0) - Number(a.render_count || 0);
        return Number(b.created_at || 0) - Number(a.created_at || 0);
      });
      return list;
    }

    function renderAccountsTable() {
      const accs = getFilteredSortedAccounts();
      const nowSec = Math.floor(Date.now() / 1000);
      document.getElementById('userMatchCount').textContent = String(accs.length);
      document.getElementById('accountsBody').innerHTML = accs.length ? accs.map(acc => {
        const isOnline = Boolean(acc.last_seen_at && (nowSec - Number(acc.last_seen_at)) < 900 && !acc.revoked);
        return `
        <tr>
          <td>
            <strong>${acc.name}</strong><br>
            <span style="color:var(--muted);">${acc.email}</span><br>
            <span class="mono" style="font-size:10.5px; color:var(--dim);">Issued: ${fmtTs(acc.created_at)}</span>
          </td>
          <td class="mono">${acc.license_key}<br><span style="color:var(--muted);">PIN: ${acc.one_time_pin_10}</span></td>
          <td>
            <strong>${(acc.unlocked_templates || []).length}</strong> template(s)<br>
            <span style="color:var(--muted); font-size:11px;">${(acc.unlocked_templates || []).join(', ') || 'None'}</span>
          </td>
          <td>
            ${(acc.devices || []).length ? acc.devices.map(d => `
              <div style="margin-bottom:4px;">
                <span class="badge ${d.status === 'approved' ? 'b-ok' : 'b-crit'}">${d.status}</span>
                <strong>${d.hostname}</strong> (${d.os_platform})<br>
                <span class="mono">IP: ${d.last_ip} | FP: ${String(d.fingerprint).slice(0,14)}</span>
              </div>
            `).join('') : '<span style="color:var(--dim);">Not activated yet</span>'}
          </td>
          <td>
            <div style="display:flex; gap:5px; flex-wrap:wrap; margin-bottom:4px;">
              <span class="badge ${acc.revoked ? 'b-crit' : 'b-ok'}">${acc.revoked ? 'REVOKED' : 'ACTIVE'}</span>
              ${isOnline ? '<span class="badge b-ok">ONLINE NOW</span>' : ''}
            </div>
            <div style="font-size:11.5px; color:var(--text);">Used: <strong>${fmtDuration(acc.usage_seconds)}</strong> &bull; ${Number(acc.render_count || 0)} render(s)</div>
            <div class="mono" style="font-size:10.5px; color:var(--dim);">Last Active: ${fmtTs(acc.last_seen_at)}</div>
          </td>
          <td>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <button class="btn btn-sm" onclick="copyText('Name: ${String(acc.name||'').replace(/'/g,'')} | License Key: ${acc.license_key} | PIN: ${acc.one_time_pin_10}')">Copy</button>
              <button class="btn btn-sm" onclick="editUserTemplates('${acc.account_id}')">Grant Tpls</button>
              <button class="btn btn-sm ${acc.revoked ? 'btn-green' : 'btn-danger'}" onclick="toggleRevoke('${acc.account_id}', ${!acc.revoked})">
                ${acc.revoked ? 'Restore' : 'Revoke'}
              </button>
            </div>
          </td>
        </tr>`;
      }).join('') : '<tr><td colspan="6" style="color:var(--muted);">No accounts match current filters.</td></tr>';
    }

    async function rotateAdminCode() {
      const res = await apiAdmin('/api/admin/rotate-code', { method: 'POST' });
      const data = await res.json();
      document.getElementById('nextCodeBox').textContent = data.next_admin_code;
      await refreshDashboard();
    }

    let lastIssuedCopy = '';
    let catalogTemplates = [];
    let cachedAccounts = [];
    let selectedTemplateIds = new Set();
    let tplInitialized = false;

    function getFilteredTemplates() {
      const q = (document.getElementById('tplSearchInput').value || '').trim().toLowerCase();
      const ty = document.getElementById('tplTypeFilter').value || 'all';
      const la = document.getElementById('tplLangFilter').value || 'all';
      return catalogTemplates.filter(t => {
        if (ty !== 'all' && String(t.template_type || 'custom') !== ty) return false;
        if (la !== 'all' && String(t.language || 'te') !== la) return false;
        if (q) {
          const hay = `${t.id} ${t.name} ${t.description || ''} ${t.language || ''} ${t.template_type || ''}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
    }

    function renderTemplateCatalog() {
      const list = getFilteredTemplates();
      document.getElementById('tplTotalBadge').textContent = String(catalogTemplates.length);
      document.getElementById('tplSelBadge').textContent = `${selectedTemplateIds.size} selected`;
      document.getElementById('createTplCount').textContent = `${selectedTemplateIds.size} selected`;
      const grid = document.getElementById('tplCatalogGrid');
      if (!list.length) {
        grid.innerHTML = '<div style="color:var(--muted); font-size:12.5px;">No templates match your search or filter criteria.</div>';
        return;
      }
      grid.innerHTML = list.map(t => {
        const on = selectedTemplateIds.has(t.id);
        return `
          <button type="button" class="tpl-card-opt ${on ? 'selected' : ''}" onclick="toggleTplAccess('${t.id}')">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
              <strong style="font-size:13px;">${t.name}</strong>
              <span class="badge ${on ? 'b-ok' : ''}">${on ? 'GRANTED' : 'OFF'}</span>
            </div>
            <div style="font-size:11.5px; color:var(--muted);">${t.description || t.id}</div>
            <div style="display:flex; gap:6px; flex-wrap:wrap; margin-top:2px;">
              <span class="badge">${t.template_type || 'custom'}</span>
              <span class="badge">${String(t.language || 'te').toUpperCase()}</span>
              <span class="mono" style="font-size:10.5px; color:var(--dim);">${t.id}</span>
            </div>
          </button>
        `;
      }).join('');
    }

    function toggleTplAccess(tid) {
      if (selectedTemplateIds.has(tid)) selectedTemplateIds.delete(tid);
      else selectedTemplateIds.add(tid);
      renderTemplateCatalog();
    }

    function selectFilteredTemplates() {
      getFilteredTemplates().forEach(t => selectedTemplateIds.add(t.id));
      renderTemplateCatalog();
    }

    function clearSelectedTemplates() {
      selectedTemplateIds.clear();
      renderTemplateCatalog();
    }

    function onTargetAccountChange() {
      const target = document.getElementById('tplTargetAccount').value;
      const actWrap = document.getElementById('existingTplActions');
      if (target === '__new__') {
        actWrap.style.display = 'none';
      } else {
        actWrap.style.display = 'flex';
        const acc = cachedAccounts.find(a => a.account_id === target);
        if (acc) selectedTemplateIds = new Set(acc.unlocked_templates || []);
      }
      renderTemplateCatalog();
    }

    function editUserTemplates(account_id) {
      const sel = document.getElementById('tplTargetAccount');
      sel.value = account_id;
      onTargetAccountChange();
      document.getElementById('templateAccessSection').scrollIntoView({ behavior: 'smooth' });
    }

    async function saveTemplatesForExistingAccount(mode = 'add') {
      const account_id = document.getElementById('tplTargetAccount').value;
      if (!account_id || account_id === '__new__') return;
      const res = await apiAdmin('/api/admin/account-templates', {
        method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({ account_id, unlocked_templates: Array.from(selectedTemplateIds), mode })
      });
      if (res.ok) {
        const verb = mode === 'add' ? 'Granted selected templates' : (mode === 'remove' ? 'Removed selected templates' : 'Replaced template list');
        document.getElementById('tplSaveMsg').textContent = `${verb} cleanly.`;
        setTimeout(() => document.getElementById('tplSaveMsg').textContent = '', 3000);
        await refreshDashboard();
      }
    }

    function copyText(txt) {
      if (navigator.clipboard) navigator.clipboard.writeText(txt).catch(() => {});
    }

    function copyIssuedCreds() {
      copyText(lastIssuedCopy);
    }

    async function quickRandomAccount() {
      const code = Math.random().toString(36).slice(2, 6).toUpperCase();
      document.getElementById('accName').value = `Creator ${code}`;
      document.getElementById('accEmail').value = '';
      document.getElementById('accKey').value = '';
      await createAccount();
    }

    async function createAccount() {
      const errEl = document.getElementById('accErr');
      const boxEl = document.getElementById('issuedCredBox');
      errEl.textContent = '';
      const name = document.getElementById('accName').value.trim();
      const email = document.getElementById('accEmail').value.trim();
      const license_key = document.getElementById('accKey').value.trim();
      if (!name) {
        errEl.textContent = 'Enter a buyer Name or click Auto-Fill Name & Generate.';
        return;
      }
      const max_devices = parseInt(document.getElementById('accMaxDev').value || '1', 10);
      const unlocked_templates = Array.from(selectedTemplateIds);
      if (!unlocked_templates.length) {
        errEl.textContent = 'Select at least 1 template in Template Access Assignment below.';
        return;
      }
      const res = await apiAdmin('/api/admin/accounts', {
        method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({ name, email, license_key, unlocked_templates, max_devices })
      });
      const data = await res.json();
      if (!res.ok) {
        errEl.textContent = data.detail || 'Could not generate license.';
        return;
      }
      const acc = data.account || {};
      lastIssuedCopy = `Name: ${acc.name} | License Key: ${acc.license_key} | 10-Digit PIN: ${acc.one_time_pin_10}`;
      document.getElementById('issuedCredText').textContent = lastIssuedCopy;
      boxEl.style.display = 'block';
      document.getElementById('accName').value = '';
      document.getElementById('accEmail').value = '';
      document.getElementById('accKey').value = '';
      await refreshDashboard();
    }

    async function deviceAction(account_id, fingerprint, action) {
      await apiAdmin('/api/admin/device-action', {
        method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({ account_id, fingerprint, action })
      });
      await refreshDashboard();
    }

    async function toggleRevoke(account_id, revoked) {
      await apiAdmin('/api/admin/revoke', {
        method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({ account_id, revoked })
      });
      await refreshDashboard();
    }

    async function saveSettings() {
      const res = await apiAdmin('/api/admin/settings', {
        method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({
          github_repo: document.getElementById('setGhRepo').value.trim(),
          github_branch: document.getElementById('setGhBranch').value.trim() || 'main',
          private_templates_url: document.getElementById('setPrivateTpls').value.trim(),
          app_version: document.getElementById('setAppVer').value.trim(),
          release_notes: document.getElementById('setRelNotes').value.trim(),
          notify_webhook_url: document.getElementById('setWebhook').value.trim(),
          release_urls: {
            macos: document.getElementById('setUrlMac').value.trim(),
            windows: document.getElementById('setUrlWin').value.trim(),
            linux: document.getElementById('setUrlLin').value.trim(),
          }
        })
      });
      if (res.ok) {
        document.getElementById('setMsg').textContent = 'Saved.';
        setTimeout(() => document.getElementById('setMsg').textContent = '', 2500);
      }
    }

    if (adminToken) {
      document.getElementById('loginGate').style.display = 'none';
      document.getElementById('adminDash').style.display = 'block';
      document.getElementById('btnSyncCloud').style.display = 'inline-flex';
      document.getElementById('btnAdminLogout').style.display = 'inline-flex';
      refreshDashboard(false);
    }
  </script>
</body>
</html>
"""
