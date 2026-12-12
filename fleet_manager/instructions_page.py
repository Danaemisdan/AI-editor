"""
SlumArt Studio - Mobile Provisioning & Onboarding Guide
Matches the SlumArt obsidian-and-amber website aesthetic with two clear tracks:
1. Video Contributors (Install & Upload in seconds)
2. Publishing Volunteers (Accessibility, Background Sync, Account Readiness)
Zero emojis.
"""


def get_volunteer_guide_html(download_url: str, ws_url: str) -> str:
    safe_dl = (download_url or "").replace('"', "&quot;").replace("<", "&lt;")
    safe_ws = (ws_url or "").replace('"', "&quot;").replace("<", "&lt;")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>SlumArt Studio - Mobile Setup &amp; Permissions Guide</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
  <style>
    :root {{
      --canvas: #03050a;
      --bg-dark: #060911;
      --bg-card: #0c1220;
      --bg-inset: #070b14;
      --border: rgba(148, 163, 184, 0.14);
      --border-amber: rgba(245, 158, 11, 0.42);
      --amber: #f59e0b;
      --amber-light: #fbbf24;
      --terracotta: #e06927;
      --emerald: #059669;
      --emerald-light: #34d399;
      --crimson: #ef4444;
      --text: #f8fafc;
      --muted: #94a3b8;
      --dim: #64748b;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      background: radial-gradient(ellipse at top, #121a30 0%, var(--canvas) 70%);
      color: var(--text);
      font-family: "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      line-height: 1.55;
      padding: 24px 16px 56px;
      -webkit-font-smoothing: antialiased;
    }}
    .wrap {{
      max-width: 780px;
      margin: 0 auto;
    }}
    .nav-row {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 28px;
      flex-wrap: wrap;
    }}
    .logo {{ height: 38px; width: auto; object-fit: contain; }}
    .nav-links {{ display: flex; gap: 8px; flex-wrap: wrap; }}
    .nav-pill {{
      background: rgba(255, 255, 255, 0.04);
      border: 1px solid var(--border);
      color: #e2e8f0;
      text-decoration: none;
      font-size: 12px;
      font-weight: 600;
      padding: 8px 13px;
      border-radius: 10px;
    }}
    .nav-pill:hover {{ border-color: var(--border-amber); color: var(--amber-light); }}

    .hero {{
      background: linear-gradient(145deg, rgba(20, 29, 50, 0.92) 0%, rgba(12, 18, 32, 0.96) 70%, rgba(28, 22, 18, 0.95) 100%);
      border: 1px solid var(--border-amber);
      border-radius: 24px;
      padding: 28px 24px;
      margin-bottom: 22px;
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45);
    }}
    .eyebrow {{
      display: inline-block;
      font-size: 10px;
      font-weight: 800;
      letter-spacing: 0.09em;
      text-transform: uppercase;
      color: var(--amber-light);
      background: rgba(245, 158, 11, 0.14);
      border: 1px solid rgba(245, 158, 11, 0.35);
      padding: 4px 10px;
      border-radius: 999px;
      margin-bottom: 12px;
    }}
    h1 {{
      font-size: 26px;
      font-weight: 800;
      letter-spacing: -0.02em;
      margin-bottom: 8px;
    }}
    .hero-sub {{
      font-size: 14px;
      color: var(--muted);
      margin-bottom: 20px;
    }}
    .cta-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
    }}
    .btn {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      border-radius: 12px;
      padding: 12px 18px;
      font-size: 13px;
      font-weight: 700;
      text-decoration: none;
      cursor: pointer;
      border: none;
    }}
    .btn-amber {{
      background: linear-gradient(135deg, var(--terracotta), var(--amber));
      color: #fff;
      box-shadow: 0 10px 26px rgba(224, 105, 39, 0.25);
    }}
    .btn-emerald {{
      background: var(--emerald);
      color: #fff;
    }}
    .btn-outline {{
      background: rgba(255, 255, 255, 0.04);
      border: 1px solid var(--border);
      color: #e2e8f0;
    }}

    /* Two-Track Choice Grid */
    .tracks {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 14px;
      margin-bottom: 24px;
    }}
    .track-card {{
      background: var(--bg-card);
      border: 1px solid var(--border);
      border-radius: 20px;
      padding: 20px;
    }}
    .track-card.highlight {{
      border-color: rgba(52, 211, 153, 0.4);
      background: linear-gradient(180deg, rgba(6, 40, 30, 0.35), rgba(12, 18, 32, 0.96));
    }}
    .track-tag {{
      font-size: 10px;
      font-weight: 800;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      margin-bottom: 6px;
    }}
    .track-title {{ font-size: 16px; font-weight: 700; margin-bottom: 6px; }}
    .track-desc {{ font-size: 13px; color: var(--muted); }}

    .section-head {{
      font-size: 12px;
      font-weight: 800;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--amber);
      margin: 26px 0 12px;
    }}

    .step-card {{
      background: var(--bg-card);
      border: 1px solid var(--border);
      border-radius: 20px;
      padding: 20px;
      margin-bottom: 14px;
    }}
    .step-head {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 10px;
    }}
    .step-left {{
      display: flex;
      align-items: center;
      gap: 12px;
    }}
    .step-num {{
      width: 30px;
      height: 30px;
      border-radius: 10px;
      background: rgba(245, 158, 11, 0.16);
      border: 1px solid rgba(245, 158, 11, 0.4);
      color: var(--amber-light);
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 13px;
      font-weight: 800;
      flex-shrink: 0;
    }}
    .step-title {{ font-size: 16px; font-weight: 700; }}
    .step-badge {{
      font-size: 10px;
      font-weight: 800;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      padding: 4px 9px;
      border-radius: 999px;
      background: rgba(148, 163, 184, 0.12);
      color: var(--muted);
    }}
    .step-badge.req {{
      background: rgba(245, 158, 11, 0.14);
      color: var(--amber-light);
      border: 1px solid rgba(245, 158, 11, 0.35);
    }}
    .step-body {{
      font-size: 13px;
      color: var(--muted);
      margin-bottom: 14px;
    }}
    .flow-box {{
      background: var(--bg-inset);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 12px 14px;
      margin-bottom: 14px;
    }}
    .flow-row {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      font-size: 12px;
      padding: 7px 0;
      border-top: 1px solid rgba(255, 255, 255, 0.05);
      color: #e2e8f0;
    }}
    .flow-row:first-child {{ border-top: none; padding-top: 0; }}
    .flow-row:last-child {{ padding-bottom: 0; }}
    .flow-pill {{
      font-size: 10px;
      font-weight: 800;
      padding: 3px 8px;
      border-radius: 6px;
      background: rgba(5, 150, 105, 0.18);
      color: var(--emerald-light);
      white-space: nowrap;
    }}
    .flow-pill.warn {{
      background: rgba(245, 158, 11, 0.18);
      color: var(--amber-light);
    }}
    .mono {{
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12px;
      color: #e2e8f0;
      background: var(--bg-inset);
      border: 1px solid var(--border);
      padding: 8px 12px;
      border-radius: 10px;
      word-break: break-all;
      margin-bottom: 12px;
    }}
    .actions {{ display: flex; flex-wrap: wrap; gap: 8px; }}
    footer {{
      text-align: center;
      margin-top: 28px;
      font-size: 11px;
      color: var(--dim);
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="nav-row">
      <img class="logo" src="/branding/slum-art-logo.png" alt="SlumArt Logo" />
      <div class="nav-links">
        <a class="nav-pill" href="/mobile-preview">Mobile App Preview</a>
        <a class="nav-pill" href="/">Open Web Studio</a>
      </div>
    </div>

    <div class="hero">
      <div class="eyebrow">Mobile Provisioning &amp; Setup Guide</div>
      <h1>Get Started with SlumArt Studio</h1>
      <div class="hero-sub">Every volunteer phone both uploads raw footage to the laptop Studio and executes queued social automations hands-free. Complete these steps once on setup.</div>
      <div class="cta-row">
        <a class="btn btn-amber" href="{safe_dl}" download>Download SlumArt Studio APK</a>
        <a class="btn btn-outline" href="/mobile-preview">Preview App UI</a>
      </div>
    </div>

    <div class="section-head">Step-by-Step Phone Setup (Required Once)</div>

    <!-- Step 1: APK Install & Play Protect -->
    <div class="step-card">
      <div class="step-head">
        <div class="step-left">
          <div class="step-num">1</div>
          <div class="step-title">Install APK (Bypass Play Protect Prompt)</div>
        </div>
        <span class="step-badge req">Everyone</span>
      </div>
      <div class="step-body">Because SlumArt Studio is distributed directly to contributors outside the Play Store, Android may ask you to confirm sideloading.</div>
      <div class="flow-box">
        <div class="flow-row">
          <span>When "Blocked by Play Protect" appears, tap <b>More details</b></span>
          <span class="flow-pill warn">Tap More details</span>
        </div>
        <div class="flow-row">
          <span>Tap <b>Install anyway</b> and confirm</span>
          <span class="flow-pill">Installed</span>
        </div>
        <div class="flow-row">
          <span>If blocked on Xiaomi/Samsung/Pixel, turn off Play Protect scan in Play Store</span>
          <span class="flow-pill warn">Settings -&gt; Play Protect</span>
        </div>
      </div>
      <div class="actions">
        <a class="btn btn-amber" href="{safe_dl}" download>Download APK Now</a>
        <a class="btn btn-outline" href="intent://#Intent;package=com.android.vending;action=android.intent.action.VIEW;end">Open Play Store</a>
      </div>
    </div>

    <!-- Step 2: Android 13+ Restricted Settings -->
    <div class="step-card">
      <div class="step-head">
        <div class="step-left">
          <div class="step-num">2</div>
          <div class="step-title">Allow Restricted Settings (Android 13 / 14 / 15)</div>
        </div>
        <span class="step-badge">For Automations</span>
      </div>
      <div class="step-body">Modern Android greys out Accessibility switches for sideloaded apps until you unlock Restricted Settings once in App Info.</div>
      <div class="flow-box">
        <div class="flow-row">
          <span>1. Open App Info for <b>SlumArt Studio</b></span>
          <span class="flow-pill warn">App Info</span>
        </div>
        <div class="flow-row">
          <span>2. Tap the <b>3 dots (top-right corner)</b></span>
          <span class="flow-pill warn">Menu</span>
        </div>
        <div class="flow-row">
          <span>3. Tap <b>Allow restricted settings</b> and unlock with PIN/Fingerprint</span>
          <span class="flow-pill">Unlocked</span>
        </div>
      </div>
      <div class="actions">
        <a class="btn btn-outline" href="intent:#Intent;action=android.settings.APPLICATION_DETAILS_SETTINGS;data=package:com.slumart.fleetagent;end">Open App Info Settings</a>
      </div>
    </div>

    <!-- Step 3: Accessibility Service -->
    <div class="step-card">
      <div class="step-head">
        <div class="step-left">
          <div class="step-num">3</div>
          <div class="step-title">Turn ON SlumArt Accessibility Engine</div>
        </div>
        <span class="step-badge">For Automations</span>
      </div>
      <div class="step-body">Enables the phone to navigate Instagram, WhatsApp, YouTube, X, TikTok, or LinkedIn hands-free once you tap Start on a queued task.</div>
      <div class="flow-box">
        <div class="flow-row">
          <span>1. Open phone <b>Accessibility</b> -&gt; <b>Installed apps</b></span>
          <span class="flow-pill warn">Settings</span>
        </div>
        <div class="flow-row">
          <span>2. Select <b>SlumArt Fleet Agent</b> and switch ON</span>
          <span class="flow-pill">Active</span>
        </div>
      </div>
      <div class="actions">
        <a class="btn btn-emerald" href="intent:#Intent;action=android.settings.ACCESSIBILITY_SETTINGS;end">Open Accessibility Settings</a>
      </div>
    </div>

    <!-- Step 4: Background Battery & Alerts -->
    <div class="step-card">
      <div class="step-head">
        <div class="step-left">
          <div class="step-num">4</div>
          <div class="step-title">Allow Background Battery &amp; Notifications</div>
        </div>
        <span class="step-badge req">Recommended</span>
      </div>
      <div class="step-body">Prevents Android from pausing multi-clip video uploads or suppressing push alerts when tasks are queued from the laptop Hub.</div>
      <div class="flow-box">
        <div class="flow-row">
          <span>Battery optimization -&gt; Set SlumArt Studio to <b>Unrestricted</b></span>
          <span class="flow-pill">Unrestricted</span>
        </div>
        <div class="flow-row">
          <span>Notifications -&gt; Keep <b>Allowed</b> for queued automation alerts</span>
          <span class="flow-pill">Alerts ON</span>
        </div>
      </div>
      <div class="actions">
        <a class="btn btn-outline" href="intent:#Intent;action=android.settings.IGNORE_BATTERY_OPTIMIZATION_SETTINGS;end">Open Battery Settings</a>
      </div>
    </div>

    <!-- Step 5: Social Apps Ready & Hub Link -->
    <div class="step-card">
      <div class="step-head">
        <div class="step-left">
          <div class="step-num">5</div>
          <div class="step-title">Social Logins &amp; Hub Connection</div>
        </div>
        <span class="step-badge">Verify</span>
      </div>
      <div class="step-body">Stay signed into any target social apps and disable per-app biometric locks (such as WhatsApp Fingerprint Lock) on dedicated automation phones. Your current Hub link is pre-baked into the APK:</div>
      <div class="mono">{safe_ws}</div>
      <div class="actions">
        <a class="btn btn-outline" href="intent:#Intent;package=com.instagram.android;action=android.intent.action.MAIN;end">Check Instagram</a>
        <a class="btn btn-outline" href="whatsapp://send">Check WhatsApp</a>
      </div>
    </div>

    <footer>SlumArt Foundation  |  Mobile Studio &amp; Fleet Onboarding Guide</footer>
  </div>
</body>
</html>
"""
