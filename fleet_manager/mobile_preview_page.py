"""
Interactive web preview for SlumArt Mobile v4.6:
- Refined consumer-grade 3-step guided onboarding (no skip, since all phones upload + run automations)
- Sleek grouped Settings sheet with collapsible Hub editor
- Queued Automations card + push alert simulator
- Minimal video gallery uploader
Zero emojis.
"""


def get_mobile_preview_html(ws_url: str, http_url: str) -> str:
    safe_ws = (ws_url or "").replace('"', "&quot;").replace("<", "&lt;")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>SlumArt Studio - Mobile Preview</title>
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
      --border-amber: rgba(245, 158, 11, 0.45);
      --amber: #f59e0b;
      --amber-light: #fbbf24;
      --terracotta: #e06927;
      --emerald: #059669;
      --emerald-light: #34d399;
      --text: #f8fafc;
      --muted: #94a3b8;
      --dim: #64748b;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      background: radial-gradient(ellipse at top, #121a30 0%, var(--canvas) 68%);
      color: var(--text);
      font-family: "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
      align-items: center;
      padding: 20px 16px 40px;
      -webkit-font-smoothing: antialiased;
    }}
    .top-bar {{
      width: 100%;
      max-width: 980px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 22px;
      padding: 12px 16px;
      background: rgba(12, 18, 32, 0.85);
      border: 1px solid var(--border);
      border-radius: 16px;
      backdrop-filter: blur(12px);
    }}
    .top-bar-title {{ font-size: 14px; font-weight: 700; color: var(--text); }}
    .top-bar-sub {{ font-size: 12px; color: var(--muted); }}
    .top-controls {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
    .bar-btn {{
      background: rgba(255, 255, 255, 0.04);
      color: #e2e8f0;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 8px 13px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      text-decoration: none;
      transition: all 0.15s ease;
    }}
    .bar-btn:hover {{ background: rgba(255, 255, 255, 0.08); }}
    .bar-btn.active {{ border-color: var(--amber); color: var(--amber-light); background: rgba(245, 158, 11, 0.12); }}
    .bar-btn.primary {{
      background: linear-gradient(135deg, var(--terracotta), var(--amber));
      border-color: transparent;
      color: #fff;
    }}

    .phone-frame {{
      width: 392px;
      max-width: 100%;
      background: #020307;
      border: 5px solid #1b2436;
      border-radius: 44px;
      padding: 12px 10px 14px;
      box-shadow:
        0 35px 90px rgba(0, 0, 0, 0.78),
        0 0 0 1px rgba(255, 255, 255, 0.06),
        0 0 60px rgba(245, 158, 11, 0.08);
    }}
    .phone-island {{
      width: 96px;
      height: 20px;
      background: #000;
      border-radius: 999px;
      margin: 2px auto 10px;
      border: 1px solid rgba(255, 255, 255, 0.07);
    }}
    .phone-screen {{
      background: var(--bg-dark);
      border-radius: 30px;
      height: 752px;
      overflow-y: auto;
      padding: 18px 20px 24px;
      display: flex;
      flex-direction: column;
    }}
    .phone-screen::-webkit-scrollbar {{ width: 0px; }}

    .push-banner {{
      background: #131c31;
      border: 1px solid rgba(245, 158, 11, 0.55);
      border-radius: 16px;
      padding: 12px 14px;
      margin-bottom: 16px;
      cursor: pointer;
      box-shadow: 0 12px 30px rgba(0, 0, 0, 0.5);
    }}
    .push-title {{ font-size: 12px; font-weight: 800; color: var(--amber-light); margin-bottom: 2px; }}
    .push-sub {{ font-size: 11px; color: #cbd5e1; line-height: 1.35; }}

    .app-header {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 24px;
    }}
    .app-logo {{ height: 36px; width: auto; object-fit: contain; }}
    .header-right {{ display: flex; align-items: center; gap: 8px; }}
    .status-pill {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 6px 11px;
      border-radius: 999px;
      font-size: 10px;
      font-weight: 800;
      letter-spacing: 0.06em;
      background: rgba(5, 150, 105, 0.16);
      border: 1px solid rgba(52, 211, 153, 0.35);
      color: var(--emerald-light);
    }}
    .status-dot {{
      width: 6px;
      height: 6px;
      border-radius: 50%;
      background: var(--emerald-light);
      box-shadow: 0 0 8px var(--emerald-light);
    }}
    .icon-btn {{
      width: 34px;
      height: 34px;
      border-radius: 10px;
      background: rgba(255, 255, 255, 0.04);
      border: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      color: var(--muted);
    }}
    .icon-btn:hover {{ border-color: var(--border-amber); color: var(--amber-light); }}

    /* Grouped Modern Settings Sheet */
    .settings-sheet {{
      background: var(--bg-card);
      border: 1px solid var(--border);
      border-radius: 22px;
      padding: 18px;
      margin-bottom: 20px;
    }}
    .setting-row {{
      background: var(--bg-inset);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 13px 14px;
      margin-bottom: 10px;
    }}
    .setting-row-top {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }}
    .setting-label {{ font-size: 13px; font-weight: 700; color: var(--text); }}
    .setting-sub {{ font-size: 11px; color: var(--muted); margin-top: 2px; }}
    .mini-pill-btn {{
      background: rgba(255, 255, 255, 0.05);
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 7px 12px;
      font-size: 11px;
      font-weight: 700;
      color: var(--amber-light);
      cursor: pointer;
      white-space: nowrap;
    }}

    /* 3-Segment Stepper Progress */
    .step-bars {{
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 6px;
      margin-bottom: 10px;
    }}
    .step-bar {{
      height: 4px;
      border-radius: 999px;
      background: #1e293b;
      transition: background 0.2s ease;
    }}
    .step-bar.active {{ background: var(--amber); }}

    .glass-card {{
      background: linear-gradient(180deg, rgba(16, 24, 41, 0.92) 0%, rgba(11, 17, 30, 0.98) 100%);
      border: 1px solid var(--border);
      border-radius: 24px;
      padding: 24px;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.35);
    }}
    .step-card-top {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 18px;
    }}
    .icon-circle {{
      width: 50px;
      height: 50px;
      border-radius: 50%;
      background: rgba(245, 158, 11, 0.14);
      border: 1px solid rgba(245, 158, 11, 0.35);
      display: flex;
      align-items: center;
      justify-content: center;
      color: var(--amber);
    }}
    .icon-circle.emerald {{
      background: rgba(5, 150, 105, 0.16);
      border-color: rgba(52, 211, 153, 0.45);
      color: var(--emerald-light);
    }}
    .pill-amber {{
      background: rgba(245, 158, 11, 0.16);
      border: 1px solid rgba(245, 158, 11, 0.45);
      color: var(--amber-light);
      border-radius: 999px;
      padding: 4px 10px;
      font-size: 10px;
      font-weight: 800;
      letter-spacing: 0.06em;
    }}
    .pill-emerald {{
      background: rgba(5, 150, 105, 0.18);
      border: 1px solid rgba(52, 211, 153, 0.45);
      color: var(--emerald-light);
      border-radius: 999px;
      padding: 4px 10px;
      font-size: 10px;
      font-weight: 800;
      letter-spacing: 0.06em;
    }}
    .help-link {{
      display: block;
      width: 100%;
      background: none;
      border: none;
      text-align: center;
      font-size: 12px;
      color: var(--muted);
      padding: 8px 0;
      cursor: pointer;
    }}
    .help-link:hover {{ color: var(--text); }}

    .label-caps {{
      font-size: 10px;
      font-weight: 800;
      letter-spacing: 0.08em;
      color: var(--amber);
      text-transform: uppercase;
      margin-bottom: 12px;
    }}
    .mono {{
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11px;
      color: var(--muted);
      word-break: break-all;
    }}
    .input-box {{
      width: 100%;
      background: var(--bg-inset);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 10px 12px;
      color: var(--text);
      font-size: 12px;
      outline: none;
      margin: 8px 0;
    }}
    .queue-card {{
      background: linear-gradient(180deg, rgba(22, 28, 46, 0.96) 0%, rgba(12, 18, 32, 0.98) 100%);
      border: 1px solid var(--border-amber);
      border-radius: 22px;
      padding: 18px;
      margin-bottom: 20px;
    }}
    .queue-item {{
      background: var(--bg-inset);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 10px 12px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 8px;
    }}
    .run-mini-btn {{
      background: linear-gradient(135deg, var(--terracotta), var(--amber));
      color: #fff;
      border: none;
      border-radius: 8px;
      padding: 7px 14px;
      font-size: 11px;
      font-weight: 700;
      cursor: pointer;
    }}

    .hero-title {{ font-size: 24px; font-weight: 800; letter-spacing: -0.02em; margin-bottom: 6px; }}
    .hero-desc {{ font-size: 13px; line-height: 1.5; color: var(--muted); margin-bottom: 20px; }}
    .dropzone {{
      background: var(--bg-inset);
      border: 1.5px dashed rgba(148, 163, 184, 0.28);
      border-radius: 18px;
      padding: 34px 18px;
      display: flex;
      flex-direction: column;
      align-items: center;
      text-align: center;
      cursor: pointer;
      margin-bottom: 16px;
    }}
    .dropzone.has-files {{ border-style: solid; border-color: var(--border-amber); background: rgba(245, 158, 11, 0.07); }}
    .drop-title {{ font-size: 16px; font-weight: 700; color: var(--text); margin-bottom: 4px; }}
    .drop-sub {{ font-size: 12px; color: var(--dim); }}
    .files-box {{
      background: var(--bg-inset);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 12px 14px;
      margin-bottom: 14px;
    }}
    .file-row {{ display: flex; justify-content: space-between; font-size: 12px; padding: 4px 0; }}
    .btn {{
      width: 100%;
      border: none;
      border-radius: 14px;
      padding: 14px 16px;
      font-size: 14px;
      font-weight: 700;
      cursor: pointer;
      color: #fff;
      font-family: inherit;
    }}
    .btn-amber {{
      background: linear-gradient(135deg, var(--terracotta) 0%, var(--amber) 100%);
      box-shadow: 0 10px 26px rgba(224, 105, 39, 0.28);
    }}
    .btn-emerald {{ background: var(--emerald); }}
    .btn-outline {{
      background: rgba(255, 255, 255, 0.04);
      border: 1px solid var(--border);
      color: #e2e8f0;
      padding: 11px 12px;
      font-size: 12px;
      border-radius: 12px;
    }}
    .row {{ display: flex; gap: 8px; }}
    .progress-wrap {{ margin-top: 16px; }}
    .progress-track {{
      width: 100%;
      height: 7px;
      background: var(--bg-inset);
      border-radius: 999px;
      overflow: hidden;
      border: 1px solid var(--border);
      margin-bottom: 8px;
    }}
    .progress-fill {{ height: 100%; width: 0%; background: linear-gradient(90deg, var(--terracotta), var(--amber)); transition: width 0.2s ease; }}
    .result-card {{
      margin-top: 16px;
      background: rgba(6, 40, 30, 0.72);
      border: 1px solid rgba(52, 211, 153, 0.45);
      border-radius: 16px;
      padding: 16px;
    }}
    .footer-brand {{ margin-top: auto; padding-top: 20px; text-align: center; font-size: 11px; color: #475569; }}
    .hidden {{ display: none !important; }}
  </style>
</head>
<body>
  <div class="top-bar">
    <div>
      <div class="top-bar-title">SlumArt Mobile v4.6 — Guided Setup, Settings &amp; Uploader Preview</div>
      <div class="top-bar-sub">Clean 3-step volunteer setup (all volunteers both upload clips and run automations) + refined Settings sheet.</div>
    </div>
    <div class="top-controls">
      <button id="tabMain" class="bar-btn active" onclick="showScreen('main')">Main Screen</button>
      <button id="tabSetup" class="bar-btn" onclick="showScreen('setup')">Guided Setup</button>
      <button id="btnSimPush" class="bar-btn" onclick="simulateQueuedPush()">Simulate Queued Automation</button>
      <a class="bar-btn" href="/instructions">Setup Guide</a>
      <a class="bar-btn" href="/">Open Studio</a>
      <a class="bar-btn primary" href="/download/SlumArtFleetAgent.apk">Download Signed APK</a>
    </div>
  </div>

  <div class="phone-frame">
    <div class="phone-island"></div>
    <div class="phone-screen">

      <div id="pushBanner" class="push-banner hidden" onclick="runAllQueued()">
        <div class="push-title">SlumArt: Automations Queued</div>
        <div class="push-sub">Tap notification or card below to start hands-free posting and leave phone to work.</div>
      </div>

      <div class="app-header">
        <img class="app-logo" src="/branding/slum-art-logo.png" alt="SlumArt Logo" />
        <div class="header-right">
          <div class="status-pill">
            <span class="status-dot"></span>
            <span>STUDIO READY</span>
          </div>
          <button class="icon-btn" title="Node Settings" onclick="toggleSettings()">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <line x1="4" y1="21" x2="4" y2="14"></line>
              <line x1="4" y1="10" x2="4" y2="3"></line>
              <line x1="12" y1="21" x2="12" y2="12"></line>
              <line x1="12" y1="8" x2="12" y2="3"></line>
              <line x1="20" y1="21" x2="20" y2="16"></line>
              <line x1="20" y1="12" x2="20" y2="3"></line>
              <line x1="1" y1="14" x2="7" y2="14"></line>
              <line x1="9" y1="8" x2="15" y2="8"></line>
              <line x1="17" y1="16" x2="23" y2="16"></line>
            </svg>
          </button>
        </div>
      </div>

      <!-- Refined Settings Sheet -->
      <div id="settingsDrawer" class="settings-sheet hidden">
        <div class="label-caps">Node Settings</div>

        <div class="setting-row">
          <div class="setting-row-top">
            <div>
              <div class="setting-label">Automation Permissions</div>
              <div class="setting-sub" style="color: var(--emerald-light);">Auto-Post Engine Active</div>
            </div>
            <button class="mini-pill-btn" onclick="toggleSettings(); showScreen('setup');">Setup Guide</button>
          </div>
        </div>

        <div class="setting-row">
          <div class="setting-row-top">
            <div style="min-width: 0;">
              <div class="setting-label">Laptop Hub Link</div>
              <div id="hubDisplayLabel" class="setting-sub">Cloudflare Studio Tunnel</div>
            </div>
            <button id="btnHubEditToggle" class="mini-pill-btn" style="color: #e2e8f0;" onclick="toggleHubEditor()">Edit</button>
          </div>

          <div id="hubEditorBox" class="hidden" style="margin-top: 10px;">
            <input id="hubInput" class="input-box mono" value="{safe_ws}" style="margin-top: 0;" />
            <div class="row" style="margin-bottom: 8px;">
              <button class="btn btn-outline" style="padding: 8px;" onclick="pasteHub()">Paste</button>
              <button class="btn btn-outline" style="padding: 8px; color: var(--amber-light);" onclick="pingHub()">Ping</button>
              <button class="btn btn-outline" style="padding: 8px;" onclick="resetHub()">Default</button>
            </div>
            <div id="pingResult" class="hidden" style="font-size: 11px; margin-bottom: 8px;"></div>
            <button class="btn btn-amber" style="padding: 10px; font-size: 12px;" onclick="saveHub()">Save &amp; Reconnect</button>
          </div>
        </div>

        <div style="display: flex; justify-content: space-between; align-items: center; padding-top: 4px;">
          <div>
            <div style="font-size: 11px; color: var(--dim);">Device: Android Volunteer Node</div>
            <div class="mono" style="font-size: 10px; color: #475569;">ID: mobile_preview</div>
          </div>
          <button class="mini-pill-btn" style="color: var(--muted);" onclick="alert('Accessibility Touch Marker displayed!')">Test Touch</button>
        </div>
      </div>

      <!-- Guided 3-Step Onboarding Flow (Single Focused Card per Step, No Skip) -->
      <div id="viewSetup" class="hidden">
        <div class="step-bars">
          <div id="bar1" class="step-bar active"></div>
          <div id="bar2" class="step-bar"></div>
          <div id="bar3" class="step-bar"></div>
        </div>
        <div id="stepCaption" class="label-caps">STEP 1 OF 3  |  AUTO-POST ENGINE</div>

        <!-- Step 1 -->
        <div id="stepCard1" class="glass-card">
          <div class="step-card-top">
            <div class="icon-circle">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path>
                <polyline points="9 12 11 14 15 10"></polyline>
              </svg>
            </div>
            <span id="badgeStep1" class="pill-amber">REQUIRED</span>
          </div>
          <div style="font-size: 21px; font-weight: 800; margin-bottom: 8px;">Enable Auto-Post Engine</div>
          <div style="font-size: 13px; color: var(--muted); line-height: 1.5; margin-bottom: 20px;">Lets SlumArt open Instagram, WhatsApp, and YouTube to run queued automations after you tap Start.</div>
          <button class="btn btn-amber" style="margin-bottom: 10px;" onclick="togglePermStep1()">Turn On Accessibility</button>
          <button class="help-link" onclick="document.getElementById('help13Box').classList.toggle('hidden')">Greyed out on Android 13+? View unlock steps</button>
          <div id="help13Box" class="files-box hidden" style="margin-top: 6px; margin-bottom: 10px;">
            <div style="font-size: 12px; color: #cbd5e1; line-height: 1.5; margin-bottom: 8px;">
              1. Tap Open App Info below.<br/>
              2. Tap the 3 dots in the top-right corner.<br/>
              3. Tap Allow restricted settings and confirm.
            </div>
            <button class="btn btn-outline" style="color: var(--amber-light); padding: 9px;" onclick="alert('Opens Android App Info')">Open App Info Settings</button>
          </div>
          <button id="btnWizNext1" class="btn btn-outline" style="margin-top: 8px; font-size: 14px; font-weight: 700;" onclick="setWizardStep(2)">Continue</button>
        </div>

        <!-- Step 2 -->
        <div id="stepCard2" class="glass-card hidden">
          <div class="step-card-top">
            <div class="icon-circle">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon>
              </svg>
            </div>
            <span id="badgeStep2" class="pill-amber">RECOMMENDED</span>
          </div>
          <div style="font-size: 21px; font-weight: 800; margin-bottom: 8px;">Allow Background Sync</div>
          <div style="font-size: 13px; color: var(--muted); line-height: 1.5; margin-bottom: 20px;">Keeps large video uploads running smoothly and ensures push notifications wake your queue when dispatches arrive.</div>
          <button class="btn btn-amber" style="margin-bottom: 10px;" onclick="togglePermStep2()">Allow Unrestricted Battery</button>
          <button class="btn btn-outline" style="margin-bottom: 12px;" onclick="alert('Requests Notification Permission')">Allow Queue Notifications</button>
          <button class="btn btn-emerald" onclick="setWizardStep(3)">Continue</button>
        </div>

        <!-- Step 3 -->
        <div id="stepCard3" class="glass-card hidden">
          <div class="step-card-top">
            <div class="icon-circle emerald">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"></path>
                <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"></path>
              </svg>
            </div>
            <span class="pill-emerald">PRE-CONFIGURED</span>
          </div>
          <div style="font-size: 21px; font-weight: 800; margin-bottom: 8px;">Ready for SlumArt Studio</div>
          <div style="font-size: 13px; color: var(--muted); line-height: 1.5; margin-bottom: 14px;">Your phone is paired with the SlumArt Studio Hub to upload raw footage and execute queued automations.</div>
          <button class="help-link" style="text-align: left; color: var(--amber); font-weight: 700; margin-bottom: 8px;" onclick="document.getElementById('wizCustomHub').classList.toggle('hidden')">Use a custom Hub URL or LAN IP</button>
          <div id="wizCustomHub" class="hidden" style="margin-bottom: 14px;">
            <input class="input-box mono" value="{safe_ws}" style="margin-top: 0;" />
          </div>
          <button class="btn btn-amber" onclick="showScreen('main')">Start Using SlumArt Studio</button>
        </div>
      </div>

      <!-- Main Workspace -->
      <div id="viewMain">
        <div id="queueCard" class="queue-card hidden">
          <div class="setting-row-top" style="margin-bottom: 6px;">
            <span class="label-caps" style="margin: 0;">Queued Automations</span>
            <span id="badgeQueued" class="pill-amber">2 READY</span>
          </div>
          <div style="font-size: 16px; font-weight: 700; margin-bottom: 4px;">Tap to Execute &amp; Leave Phone</div>
          <div style="font-size: 12px; color: var(--muted); margin-bottom: 12px;">Sent while phone was locked or busy. Tap Start to run automatically.</div>
          <div id="queueItems"></div>
          <button id="btnRunAll" class="btn btn-emerald" style="padding: 12px; font-size: 13px;" onclick="runAllQueued()">Start Automation Now</button>
        </div>

        <div id="execBanner" class="result-card hidden" style="margin-top: 0; margin-bottom: 18px;">
          <div class="label-caps" style="color: var(--emerald-light); margin-bottom: 4px;">Running Hands-Free</div>
          <div id="execMsg" style="font-size: 12px; line-height: 1.45;"></div>
        </div>

        <div class="hero-title">Send Clips to Studio</div>
        <div class="hero-desc">Pick your raw videos below. Editing, captions, and social publishing are managed cleanly on the web studio.</div>

        <div class="glass-card" style="padding: 20px;">
          <input id="fileInput" type="file" accept="video/*" multiple class="hidden" onchange="onFilesPicked()" />

          <div id="dropzone" class="dropzone" onclick="document.getElementById('fileInput').click()">
            <div class="icon-circle" style="margin-bottom: 14px;">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
                <polyline points="17 8 12 3 7 8"></polyline>
                <line x1="12" y1="3" x2="12" y2="15"></line>
              </svg>
            </div>
            <div id="dropTitle" class="drop-title">Tap to Select Videos</div>
            <div id="dropSub" class="drop-sub">MP4, MOV, or multiple clips from your gallery</div>
          </div>

          <div id="filesBox" class="files-box hidden">
            <div class="setting-row-top" style="margin-bottom: 8px;">
              <span id="filesCount" class="label-caps" style="margin: 0;">1 CLIP SELECTED</span>
              <button style="background:none;border:none;color:var(--muted);font-size:11px;font-weight:700;cursor:pointer;" onclick="clearFiles()">Clear</button>
            </div>
            <div id="filesList"></div>
          </div>

          <button id="btnUpload" class="btn btn-amber" onclick="uploadFiles()">Upload to Studio</button>

          <div id="progressWrap" class="progress-wrap hidden">
            <div class="progress-track"><div id="progressFill" class="progress-fill"></div></div>
            <div id="progressText" style="font-size: 12px; font-weight: 600; color: var(--amber-light);">Uploading...</div>
          </div>

          <div id="resultCard" class="result-card hidden">
            <div class="label-caps" style="color: var(--emerald-light); margin-bottom: 4px;">Sent to Studio</div>
            <div id="resultSummary" style="font-size: 13px; line-height: 1.45; margin-bottom: 12px;"></div>
            <button class="btn btn-emerald" style="padding: 12px; font-size: 13px;" onclick="resetBatch()">Send Another Batch</button>
          </div>
        </div>
      </div>

      <div class="footer-brand">SlumArt Foundation</div>
    </div>
  </div>

  <script>
    const DEFAULT_WS = "{safe_ws}";
    let pickedFiles = [];
    let queuedTasks = [];
    let currentStep = 1;

    function showScreen(name) {{
      const isSetup = name === "setup";
      document.getElementById("viewSetup").classList.toggle("hidden", !isSetup);
      document.getElementById("viewMain").classList.toggle("hidden", isSetup);
      document.getElementById("tabMain").classList.toggle("active", !isSetup);
      document.getElementById("tabSetup").classList.toggle("active", isSetup);
      if (isSetup) setWizardStep(1);
    }}

    function setWizardStep(n) {{
      currentStep = n;
      document.getElementById("bar2").classList.toggle("active", n >= 2);
      document.getElementById("bar3").classList.toggle("active", n >= 3);
      document.getElementById("stepCaption").textContent =
        n === 1 ? "STEP 1 OF 3  |  AUTO-POST ENGINE" : (n === 2 ? "STEP 2 OF 3  |  BACKGROUND SYNC" : "STEP 3 OF 3  |  READY TO PAIR");
      document.getElementById("stepCard1").classList.toggle("hidden", n !== 1);
      document.getElementById("stepCard2").classList.toggle("hidden", n !== 2);
      document.getElementById("stepCard3").classList.toggle("hidden", n !== 3);
    }}

    function togglePermStep1() {{
      const b = document.getElementById("badgeStep1");
      b.className = "pill-emerald";
      b.textContent = "ACTIVE";
      const nextBtn = document.getElementById("btnWizNext1");
      nextBtn.style.background = "linear-gradient(135deg, var(--terracotta), var(--amber))";
      nextBtn.style.borderColor = "transparent";
    }}

    function togglePermStep2() {{
      const b = document.getElementById("badgeStep2");
      b.className = "pill-emerald";
      b.textContent = "ACTIVE";
    }}

    function toggleSettings() {{
      document.getElementById("settingsDrawer").classList.toggle("hidden");
    }}

    function toggleHubEditor() {{
      const box = document.getElementById("hubEditorBox");
      const open = !box.classList.contains("hidden");
      box.classList.toggle("hidden", open);
      document.getElementById("btnHubEditToggle").textContent = open ? "Edit" : "Close";
    }}

    function simulateQueuedPush() {{
      showScreen("main");
      queuedTasks = [
        {{ id: "q1", platform: "Instagram", action: "Post Reel", text: "Community youth painting mural in Lagos..." }},
        {{ id: "q2", platform: "WhatsApp", action: "Share Status", text: "Support a child through street art." }}
      ];
      document.getElementById("pushBanner").classList.remove("hidden");
      document.getElementById("execBanner").classList.add("hidden");
      renderQueue();
    }}

    function renderQueue() {{
      const card = document.getElementById("queueCard");
      const list = document.getElementById("queueItems");
      if (!queuedTasks.length) {{
        card.classList.add("hidden");
        document.getElementById("pushBanner").classList.add("hidden");
        return;
      }}
      card.classList.remove("hidden");
      document.getElementById("badgeQueued").textContent = queuedTasks.length + " READY";
      document.getElementById("btnRunAll").textContent = queuedTasks.length === 1 ? "Start Automation Now" : ("Run All " + queuedTasks.length + " Automations");
      list.innerHTML = queuedTasks.map((t, idx) =>
        '<div class="queue-item">' +
          '<div style="min-width:0;">' +
            '<div style="font-size:12px;font-weight:700;">' + t.platform + ' - ' + t.action + '</div>' +
            '<div style="font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:200px;">' + t.text + '</div>' +
          '</div>' +
          '<button class="run-mini-btn" onclick="runSingle(' + idx + ')">Run</button>' +
        '</div>'
      ).join("");
    }}

    function runSingle(idx) {{
      const item = queuedTasks.splice(idx, 1)[0];
      renderQueue();
      document.getElementById("execBanner").classList.remove("hidden");
      document.getElementById("execMsg").textContent = "Executing " + item.platform + " (" + item.action + ") hands-free. Leave phone to finish.";
    }}

    function runAllQueued() {{
      if (!queuedTasks.length) return;
      const count = queuedTasks.length;
      const summary = queuedTasks.map(t => t.platform).join(" -> ");
      queuedTasks = [];
      renderQueue();
      document.getElementById("execBanner").classList.remove("hidden");
      document.getElementById("execMsg").textContent = "Started " + count + " automation(s) (" + summary + "). Phone is working autonomously.";
    }}

    function normalizeUrls(raw) {{
      let c = (raw || "").trim() || DEFAULT_WS;
      c = c.replace(/\\/ws\\/device\\/.*$/, "").replace(/\\/api\\/.*$/, "").replace(/\\/+$/, "");
      const isLocal = c.includes("192.168.") || c.includes("10.") || c.includes("127.0.0.1") || c.includes("localhost") || c.startsWith("http://") || c.startsWith("ws://");
      let ws = c;
      if (!c.startsWith("wss://") && !c.startsWith("ws://")) {{
        if (c.startsWith("https://")) ws = "wss://" + c.slice(8);
        else if (c.startsWith("http://")) ws = "ws://" + c.slice(7);
        else ws = (isLocal ? "ws://" : "wss://") + c;
      }}
      const http = ws.replace(/^wss:\\/\\//, "https://").replace(/^ws:\\/\\//, "http://");
      return {{ ws, http }};
    }}

    async function pasteHub() {{
      try {{
        const t = (await navigator.clipboard.readText()).trim();
        if (t) document.getElementById("hubInput").value = t;
      }} catch (e) {{
        alert("Paste directly into the field.");
      }}
    }}

    async function pingHub() {{
      const out = document.getElementById("pingResult");
      const {{ http }} = normalizeUrls(document.getElementById("hubInput").value);
      out.classList.remove("hidden");
      out.style.color = "#fbbf24";
      out.textContent = "Testing " + http + " ...";
      const t0 = performance.now();
      try {{
        const r = await fetch(http + "/api/editor/watermarks");
        const ms = Math.round(performance.now() - t0);
        out.style.color = r.ok ? "#34d399" : "#fca5a5";
        out.textContent = r.ok ? ("Connected (HTTP " + r.status + ", " + ms + " ms)") : ("HTTP " + r.status);
      }} catch (e) {{
        out.style.color = "#fca5a5";
        out.textContent = "Unreachable: " + e.message;
      }}
    }}

    function saveHub() {{
      const {{ ws }} = normalizeUrls(document.getElementById("hubInput").value);
      document.getElementById("hubInput").value = ws;
      document.getElementById("hubDisplayLabel").textContent = ws.includes("trycloudflare.com") ? "Cloudflare Studio Tunnel" : ws.replace(/^wss?:\\/\\//, "");
      toggleHubEditor();
    }}

    function resetHub() {{
      document.getElementById("hubInput").value = DEFAULT_WS;
      saveHub();
    }}

    function onFilesPicked() {{
      const input = document.getElementById("fileInput");
      pickedFiles = Array.from(input.files || []);
      renderPickedFiles();
    }}

    function clearFiles() {{
      pickedFiles = [];
      document.getElementById("fileInput").value = "";
      renderPickedFiles();
    }}

    function resetBatch() {{
      document.getElementById("resultCard").classList.add("hidden");
      clearFiles();
    }}

    function renderPickedFiles() {{
      const dz = document.getElementById("dropzone");
      const box = document.getElementById("filesBox");
      const list = document.getElementById("filesList");
      const btn = document.getElementById("btnUpload");
      document.getElementById("resultCard").classList.add("hidden");

      if (!pickedFiles.length) {{
        dz.classList.remove("has-files");
        document.getElementById("dropTitle").textContent = "Tap to Select Videos";
        document.getElementById("dropSub").textContent = "MP4, MOV, or multiple clips from your gallery";
        box.classList.add("hidden");
        btn.textContent = "Upload to Studio";
        return;
      }}

      dz.classList.add("has-files");
      const totalMb = (pickedFiles.reduce((s, f) => s + f.size, 0) / 1048576).toFixed(1);
      document.getElementById("dropTitle").textContent = "Add or Change Videos";
      document.getElementById("dropSub").textContent = pickedFiles.length + " clip(s) ready  |  " + totalMb + " MB total";
      document.getElementById("filesCount").textContent = pickedFiles.length === 1 ? "1 CLIP SELECTED" : (pickedFiles.length + " CLIPS SELECTED");
      list.innerHTML = pickedFiles.map(f =>
        '<div class="file-row"><span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">' +
        f.name.replace(/</g, "&lt;") +
        '</span><span style="font-size:11px;color:var(--muted);margin-left:8px;">' + (f.size / 1048576).toFixed(1) + ' MB</span></div>'
      ).join("");
      box.classList.remove("hidden");
      btn.textContent = pickedFiles.length === 1 ? "Upload to Studio" : ("Upload " + pickedFiles.length + " Clips to Studio");
    }}

    async function uploadFiles() {{
      if (!pickedFiles.length) {{
        alert("Select at least one video first.");
        return;
      }}
      const btn = document.getElementById("btnUpload");
      const wrap = document.getElementById("progressWrap");
      const fill = document.getElementById("progressFill");
      const txt = document.getElementById("progressText");
      const resCard = document.getElementById("resultCard");

      btn.disabled = true;
      resCard.classList.add("hidden");
      wrap.classList.remove("hidden");
      fill.style.width = "4%";

      const apiBase = window.location.origin;
      try {{
        for (let i = 0; i < pickedFiles.length; i++) {{
          const f = pickedFiles[i];
          const form = new FormData();
          form.append("file", f);
          form.append("device_id", "web_preview_node");
          form.append("mode", "studio_only");
          form.append("async_job", "true");

          await new Promise((resolve, reject) => {{
            const xhr = new XMLHttpRequest();
            xhr.open("POST", apiBase + "/api/volunteer/upload-and-transform");
            xhr.upload.onprogress = (e) => {{
              if (!e.lengthComputable) return;
              const frac = e.loaded / e.total;
              const overall = Math.round(((i + frac) / pickedFiles.length) * 98);
              fill.style.width = Math.max(4, overall) + "%";
              txt.textContent = "Uploading " + (i + 1) + " of " + pickedFiles.length + " (" + f.name + "): " + Math.round(frac * 100) + "%";
            }};
            xhr.onload = () => {{
              if (xhr.status >= 200 && xhr.status < 300) resolve();
              else reject(new Error("HTTP " + xhr.status + ": " + xhr.responseText));
            }};
            xhr.onerror = () => reject(new Error("Network upload error"));
            xhr.send(form);
          }});
        }}

        fill.style.width = "100%";
        wrap.classList.add("hidden");
        resCard.classList.remove("hidden");
        document.getElementById("resultSummary").textContent =
          pickedFiles.length === 1
            ? ("Uploaded " + pickedFiles[0].name + " to the Laptop Studio Phone Uploads folder.")
            : ("Uploaded " + pickedFiles.length + " videos cleanly to the Laptop Studio Phone Uploads folder.");
      }} catch (err) {{
        wrap.classList.add("hidden");
        alert("Upload failed: " + err.message);
      }} finally {{
        btn.disabled = false;
      }}
    }}
  </script>
</body>
</html>
"""
