"""
CineCut Template Marketplace Website (`/`) — 21st.dev Monochrome Black & White Theme
"""


def get_storefront_html() -> str:
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>CineCut Studio — AI Video Templates &amp; Cross-Platform App</title>
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='15' fill='%23fafafa'/%3E%3Cpath d='M29 19H18a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z' fill='%2309090b'/%3E%3Cpath d='M51 19H40a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z' fill='%2309090b'/%3E%3Cpolygon points='44,28.5 52,32 44,35.5' fill='%2309090b'/%3E%3C/svg%3E" />
  <link rel="shortcut icon" href="/favicon.ico" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet" />
  <style>
    :root {
      --bg: #09090b; --surface: #111114; --surface-2: #18181b;
      --border: #27272a; --border-hi: #3f3f46;
      --text: #fafafa; --muted: #a1a1aa; --dim: #71717a;
      --green: #22c55e; --red: #ef4444;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
      background: var(--bg); color: var(--text); line-height: 1.5;
      background-image: radial-gradient(rgba(255,255,255,0.04) 1px, transparent 1px);
      background-size: 24px 24px;
      -webkit-font-smoothing: antialiased;
    }
    a { color: inherit; text-decoration: none; }
    .container { max-width: 1180px; margin: 0 auto; padding: 0 24px; }

    .navbar {
      position: sticky; top: 0; z-index: 40;
      background: rgba(9, 9, 11, 0.9); backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--border);
    }
    .nav-inner { height: 64px; display: flex; align-items: center; justify-content: space-between; gap: 16px; }
    .brand { display: flex; align-items: center; gap: 10px; font-weight: 600; font-size: 15.5px; letter-spacing: -0.02em; }
    .brand-mark {
      width: 28px; height: 28px; border-radius: 7px; background: var(--text); color: var(--bg);
      display: grid; place-items: center; font-weight: 800; font-size: 13px;
    }
    .nav-links { display: flex; align-items: center; gap: 22px; font-size: 13.5px; color: var(--muted); }
    .nav-links a:hover { color: var(--text); }
    .nav-actions { display: flex; align-items: center; gap: 8px; }

    .btn {
      display: inline-flex; align-items: center; justify-content: center; gap: 8px;
      padding: 9px 16px; border-radius: 8px; font-size: 13.5px; font-weight: 500;
      border: 1px solid var(--border); background: var(--surface-2); color: var(--text);
      cursor: pointer; transition: 0.15s border-color, 0.15s background; font-family: inherit;
    }
    .btn:hover { border-color: var(--border-hi); background: #202024; }
    .btn-primary { background: var(--text); color: var(--bg); border-color: var(--text); font-weight: 600; }
    .btn-primary:hover { background: #e4e4e7; border-color: #e4e4e7; }
    .btn-sm { padding: 7px 12px; font-size: 12.5px; }

    .hero { padding: 68px 0 48px; border-bottom: 1px solid var(--border); }
    .hero-grid { display: grid; grid-template-columns: 1.25fr 0.9fr; gap: 40px; align-items: center; }
    .eyebrow {
      display: inline-flex; align-items: center; gap: 8px; padding: 4px 10px; border-radius: 999px;
      border: 1px solid var(--border); background: var(--surface); color: var(--muted); font-size: 12px; margin-bottom: 16px;
    }
    .hero h1 { font-size: clamp(30px, 4.2vw, 44px); font-weight: 700; letter-spacing: -0.03em; line-height: 1.12; margin-bottom: 16px; }
    .hero p { color: var(--muted); font-size: 15.5px; max-width: 560px; margin-bottom: 24px; }
    .hero-cta { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }
    .hero-panel { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 20px; }
    .spec-row { display: flex; justify-content: space-between; align-items: center; padding: 10px 0; border-bottom: 1px solid var(--border); font-size: 13px; }
    .spec-row:last-child { border-bottom: none; padding-bottom: 0; }
    .spec-k { color: var(--muted); }
    .spec-v { font-weight: 600; color: var(--text); }

    .section { padding: 54px 0; border-bottom: 1px solid var(--border); }
    .section-head { display: flex; justify-content: space-between; align-items: flex-end; gap: 20px; margin-bottom: 28px; flex-wrap: wrap; }
    .section-title { font-size: 24px; font-weight: 700; letter-spacing: -0.02em; }
    .section-sub { color: var(--muted); font-size: 14px; margin-top: 4px; }

    .currency-toggle { display: inline-flex; background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 3px; }
    .cur-btn { padding: 5px 12px; font-size: 12px; font-weight: 600; border-radius: 6px; border: none; background: transparent; color: var(--muted); cursor: pointer; }
    .cur-btn.active { background: var(--surface-2); color: var(--text); }

    .cards-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 20px; }
    .card {
      background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
      padding: 22px; display: flex; flex-direction: column; justify-content: space-between;
    }
    .card.featured { border-color: var(--text); }
    .card-badge {
      display: inline-block; font-size: 11px; font-weight: 600; letter-spacing: 0.05em;
      padding: 3px 8px; border-radius: 5px; background: var(--surface-2); border: 1px solid var(--border); color: var(--muted); margin-bottom: 12px;
    }
    .card.featured .card-badge { background: var(--text); color: var(--bg); border-color: var(--text); }
    .card h3 { font-size: 18px; font-weight: 600; letter-spacing: -0.015em; margin-bottom: 6px; }
    .card-tagline { font-size: 13px; color: var(--muted); margin-bottom: 16px; min-height: 40px; }
    .price-line { display: flex; align-items: baseline; gap: 8px; margin-bottom: 16px; }
    .price { font-size: 30px; font-weight: 700; letter-spacing: -0.02em; }
    .price-note { font-size: 12px; color: var(--dim); }
    .feat-list { list-style: none; margin-bottom: 20px; display: flex; flex-direction: column; gap: 8px; }
    .feat-list li { font-size: 12.8px; color: #d4d4d8; padding-left: 14px; position: relative; }
    .feat-list li::before { content: ""; position: absolute; left: 0; top: 7px; width: 5px; height: 5px; border-radius: 50%; background: var(--text); }
    .lang-pills { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 18px; }
    .pill { font-size: 11px; padding: 2px 8px; border-radius: 4px; background: var(--surface-2); border: 1px solid var(--border); color: var(--muted); }
    .card-actions { display: grid; grid-template-columns: 1fr auto; gap: 8px; }

    .dl-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 18px; }
    .dl-card { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 20px; display: flex; flex-direction: column; justify-content: space-between; gap: 14px; }
    .dl-card h4 { font-size: 16px; font-weight: 600; }
    .dl-meta { font-size: 12.5px; color: var(--muted); }

    .two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
    .box { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 24px; }
    .input { width: 100%; padding: 10px 12px; border-radius: 8px; border: 1px solid var(--border); background: var(--bg); color: var(--text); font-size: 13.5px; }
    .input:focus { outline: none; border-color: var(--text); }
    label { display: block; font-size: 12px; font-weight: 500; color: var(--muted); margin-bottom: 6px; }

    .modal-backdrop { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.8); backdrop-filter: blur(6px); display: none; align-items: center; justify-content: center; z-index: 90; padding: 20px; }
    .modal-backdrop.open { display: flex; }
    .modal { background: var(--surface); border: 1px solid var(--border-hi); border-radius: 16px; width: 100%; max-width: 680px; padding: 24px; max-height: 90vh; overflow-y: auto; }
    .modal-step-card { display: grid; grid-template-columns: 220px 1fr; gap: 16px; align-items: center; padding: 12px; border: 1px solid var(--border); border-radius: 12px; background: var(--bg); font-size: 13px; color: #e4e4e7; margin-bottom: 12px; }
    .step-gfx { width: 220px; height: 112px; border-radius: 8px; overflow: hidden; border: 1px solid var(--border-hi); background: #141418; display: block; }
    .step-tag { display: inline-block; font-size: 10.5px; font-weight: 700; letter-spacing: 0.06em; padding: 2px 7px; border-radius: 4px; background: var(--surface-2); border: 1px solid var(--border-hi); color: var(--text); margin-bottom: 6px; }
    @media (max-width: 640px) { .modal-step-card { grid-template-columns: 1fr; } .step-gfx { width: 100%; height: auto; } }
    .modal-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 18px; }
    .modal-title { font-size: 18px; font-weight: 600; }
    .close-btn { background: none; border: none; color: var(--muted); font-size: 20px; cursor: pointer; }
    .license-box { background: var(--bg); border: 1px dashed var(--border-hi); border-radius: 8px; padding: 14px; text-align: center; font-family: monospace; font-size: 17px; font-weight: 700; color: var(--text); margin: 14px 0; }

    .footer { padding: 28px 0; color: var(--dim); font-size: 12.5px; display: flex; justify-content: space-between; flex-wrap: wrap; gap: 12px; }
    .toast { position: fixed; right: 20px; bottom: 20px; background: var(--surface-2); border: 1px solid var(--border-hi); padding: 11px 16px; border-radius: 8px; font-size: 13px; display: none; z-index: 120; }

    @media (max-width: 960px) {
      .hero-grid, .cards-grid, .dl-grid, .two-col { grid-template-columns: 1fr; }
      .nav-links { display: none; }
    }
  </style>
</head>
<body>
  <header class="navbar">
    <div class="container nav-inner">
      <div class="brand"><svg width="28" height="28" viewBox="0 0 64 64" style="border-radius:7px;display:block;"><rect width="64" height="64" rx="15" fill="#fafafa"/><path d="M29 19H18a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><path d="M51 19H40a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><polygon points="44,28.5 52,32 44,35.5" fill="#09090b"/></svg><span>CineCut Studio</span></div>
      <nav class="nav-links">
        <a href="#templates">Templates</a>
        <a href="#downloads">Desktop App</a>
        <a href="#license">Activate</a>
      </nav>
      <div class="nav-actions">
        <a href="#templates" class="btn btn-sm">Templates</a>
        <a href="#downloads" class="btn btn-primary btn-sm">Download App</a>
      </div>
    </div>
  </header>

  <main>
    <section class="hero">
      <div class="container hero-grid">
        <div>
          <div class="eyebrow">Cross-Platform App &bull; Monochrome Creator Engine</div>
          <h1>AI Movie Review &amp; Recap Templates built for creators.</h1>
          <p>
            Generate 60-second dialogue-only troll reviews with background removal, or build 4-5 minute
            serious Part 1/2 movie recaps with OCR title matching, character panning, Telugu/Hindi/English AI VO,
            and Subscribe + Bell cliffhangers.
          </p>
          <div class="hero-cta">
            <a href="#templates" class="btn btn-primary">Browse Templates</a>
            <a href="#downloads" class="btn">Download App (Mac / Win / Linux)</a>
          </div>
        </div>
        <div class="hero-panel">
          <div style="font-size:11px; font-weight:700; color:var(--muted); letter-spacing:0.06em; margin-bottom:8px;">ENGINE CAPABILITIES</div>
          <div class="spec-row"><span class="spec-k">Included Flagship Templates</span><span class="spec-v">Movie Recap + Troll Review</span></div>
          <div class="spec-row"><span class="spec-k">AI Director Engine</span><span class="spec-v">CineCut 3B Offline Model</span></div>
          <div class="spec-row"><span class="spec-k">Title Card Recognition</span><span class="spec-v">CineCut Vision OCR Scanner</span></div>
          <div class="spec-row"><span class="spec-k">Camera Framing</span><span class="spec-v">CineCut Subject Pan &amp; 2-Speaker Cut</span></div>
          <div class="spec-row"><span class="spec-k">Languages</span><span class="spec-v">Telugu, Hindi, Tamil, English</span></div>
          <div class="spec-row"><span class="spec-k">Activation</span><span class="spec-v">Name &amp; License Key</span></div>
        </div>
      </div>
    </section>

    <section class="section" id="templates">
      <div class="container">
        <div class="section-head">
          <div>
            <h2 class="section-title">Creator Template Store</h2>
            <p class="section-sub">Explore and unlock studio templates for your desktop account.</p>
          </div>
          <div class="badge" style="padding:7px 12px; font-size:12px;">Pricing: N/A</div>
        </div>
        <div class="cards-grid" id="catalogGrid"></div>
      </div>
    </section>

    <section class="section" id="downloads">
      <div class="container">
        <div class="section-head">
          <div>
            <h2 class="section-title">Download CineCut Desktop App</h2>
            <p class="section-sub">Cross-platform Electron desktop shell + offline bundled AI models &amp; auto-updater on restart.</p>
          </div>
        </div>
        <div class="dl-grid" id="downloadsGrid"></div>
      </div>
    </section>

    <section class="section" id="license">
      <div class="container two-col">
        <div class="box">
          <h3 style="font-size:18px; margin-bottom:6px;">Enter Your License Key</h3>
          <p style="font-size:13px; color:var(--muted); margin-bottom:16px;">Activate your CineCut Studio license key or 10-digit PIN to unlock your templates.</p>
          <div style="margin-bottom:12px;">
            <label for="licKeyInput">License Key or 10-Digit PIN</label>
            <input id="licKeyInput" class="input" type="text" placeholder="CCUT-A1B2-C3D4-E5F6" />
          </div>
          <div style="display:flex; gap:10px; flex-wrap:wrap;">
            <button class="btn btn-primary" onclick="activateLicense()">Activate License Key</button>
            <button class="btn" onclick="downloadPackByKey()">Download Template Pack</button>
          </div>
          <div id="licResult" style="margin-top:12px; font-size:13px; color:var(--green);"></div>
        </div>
        <div class="box">
          <h3 style="font-size:18px; margin-bottom:6px;">Quick Start Guide</h3>
          <p style="font-size:13px; color:var(--muted); margin-bottom:14px;">
            1. Download CineCut Studio for Mac, Windows, or Linux.<br/>
            2. Open the app and enter your Name &amp; License Key.<br/>
            3. Browse and unlock new templates anytime inside the in-app Template Store.
          </p>
          <a href="#downloads" class="btn btn-primary btn-sm">Download Desktop Installer</a>
        </div>
      </div>
    </section>
  </main>

  <footer class="container footer">
    <span>CineCut Studio &bull; Black &amp; White Production Suite</span>
    <span><a href="#templates">Templates</a> &bull; <a href="#downloads">Downloads</a> &bull; <a href="/api/store/catalog" target="_blank">Catalog API</a></span>
  </footer>

  <div class="modal-backdrop" id="checkoutModal">
    <div class="modal">
      <div class="modal-head">
        <div class="modal-title">Complete License Purchase</div>
        <button class="close-btn" onclick="closeModal()">&times;</button>
      </div>
      <div id="checkoutStepForm">
        <div id="cartItemsSummary" style="margin-bottom:16px; font-size:13px;"></div>
        <div style="margin-bottom:12px;"><label for="buyerName">Full Name</label><input id="buyerName" class="input" type="text" value="Creator Demo" /></div>
        <div style="margin-bottom:16px;"><label for="buyerEmail">Email</label><input id="buyerEmail" class="input" type="email" value="creator@cinecut.app" /></div>
        <div style="display:flex; justify-content:space-between; align-items:center; padding:12px 0; border-top:1px solid var(--border); margin-bottom:14px;">
          <span style="color:var(--muted); font-size:13.5px;">Pricing</span>
          <strong id="checkoutTotalText" style="font-size:18px;">N/A</strong>
        </div>
        <button class="btn btn-primary" style="width:100%;" onclick="submitOrder()">Issue License &amp; 10-Digit PIN</button>
      </div>

      <div id="checkoutStepDone" style="display:none;">
        <p style="font-size:13.5px; color:var(--green); font-weight:600;">License issued &amp; registered.</p>
        <div class="license-box" id="issuedKeyDisplay">CCUT-XXXX-XXXX-XXXX</div>
        <div style="display:flex; flex-direction:column; gap:8px;">
          <button class="btn btn-primary" onclick="activateIssuedKey()">Activate License Key</button>
          <a id="downloadPackLink" class="btn" href="#" download>Download Pack (.json)</a>
          <a href="#downloads" class="btn" onclick="closeModal()">Download Desktop App (Mac / Win / Linux)</a>
        </div>
      </div>
    </div>
  </div>

  <div class="modal-backdrop" id="installGuideModal" onclick="if(event.target===this) closeInstallGuide()">
    <div class="modal">
      <div class="modal-head">
        <div class="modal-title" id="installGuideTitle">Download Started</div>
        <button class="close-btn" onclick="closeInstallGuide()">&times;</button>
      </div>
      <p style="font-size:12.5px; color:var(--muted); margin-bottom:14px;">Follow these steps once your download completes:</p>
      <div id="installGuideSteps"></div>
      <div style="display:flex; justify-content:space-between; align-items:center; gap:10px; margin-top:16px;">
        <a id="installGuideRetry" href="#" style="font-size:12px; color:var(--muted); text-decoration:underline;">Download didn&apos;t start?</a>
        <button class="btn btn-primary btn-sm" onclick="closeInstallGuide()">Got It</button>
      </div>
    </div>
  </div>

  <div class="toast" id="toastEl"></div>

  <script>
    let catalog = [], currency = 'USD', cart = new Set(), lastLicenseKey = '';
    function showToast(msg){ const el=document.getElementById('toastEl'); el.textContent=msg; el.style.display='block'; clearTimeout(window._t); window._t=setTimeout(()=>el.style.display='none',3200); }
    function formatPrice(p){ return 'N/A'; }
    function setCurrency(cur){ currency=cur; renderCatalog(); }
    async function loadStoreData(){
      const [c,r] = await Promise.all([fetch('/api/store/catalog').then(x=>x.json()), fetch('/api/store/releases').then(x=>x.json())]);
      catalog = c.products || []; renderCatalog(); renderDownloads(r.releases || []);
    }
    function renderCatalog(){
      document.getElementById('catalogGrid').innerHTML = catalog.map(p => `
        <div class="card ${p.is_bundle ? 'featured' : ''}">
          <div>
            <span class="card-badge">${p.badge}</span>
            <h3>${p.name}</h3>
            <p class="card-tagline">${p.tagline}</p>
            <div class="price-line"><span class="price">N/A</span><span class="price-note">pricing not set yet</span></div>
            <div class="lang-pills">${(p.languages||[]).map(l=>`<span class="pill">${l}</span>`).join('')}</div>
            <ul class="feat-list">${(p.highlights||[]).map(h=>`<li>${h}</li>`).join('')}</ul>
          </div>
          <div class="card-actions">
            <button class="btn btn-primary" style="grid-column:span 2;" onclick="buyNow('${p.id}')">Request License (N/A)</button>
          </div>
        </div>`).join('');
    }
    const GFX = {
      win_edge: `<svg class="step-gfx" viewBox="0 0 220 112" xmlns="http://www.w3.org/2000/svg"><rect width="220" height="112" fill="#18181b"/><rect x="10" y="10" width="200" height="92" rx="8" fill="#232329" stroke="#3f3f46"/><text x="20" y="27" fill="#a1a1aa" font-family="sans-serif" font-size="8.5" font-weight="600">Downloads</text><rect x="18" y="34" width="184" height="28" rx="5" fill="#18181b" stroke="#3f3f46"/><circle cx="30" cy="48" r="6" fill="#facc15" opacity="0.22"/><text x="28" y="51" fill="#facc15" font-family="sans-serif" font-size="9" font-weight="700">!</text><text x="42" y="45" fill="#fafafa" font-family="sans-serif" font-size="8.5" font-weight="600">CineCut-Windows-Setup.exe</text><text x="42" y="56" fill="#a1a1aa" font-family="sans-serif" font-size="7.5">isn&apos;t commonly downloaded</text><rect x="178" y="39" width="18" height="16" rx="3" fill="#27272a" stroke="#fafafa" stroke-width="1.2"/><text x="182" y="50" fill="#fafafa" font-family="sans-serif" font-size="10" font-weight="700">...</text><rect x="92" y="67" width="110" height="28" rx="5" fill="#09090b" stroke="#52525b"/><text x="102" y="79" fill="#d4d4d8" font-family="sans-serif" font-size="8">1. Keep</text><rect x="98" y="83" width="98" height="10" rx="2" fill="#fafafa"/><text x="104" y="90.5" fill="#09090b" font-family="sans-serif" font-size="7.5" font-weight="700">2. Show more &#8594; Keep anyway</text></svg>`,
      win_smartscreen: `<svg class="step-gfx" viewBox="0 0 220 112" xmlns="http://www.w3.org/2000/svg"><rect width="220" height="112" fill="#0b2447"/><rect x="12" y="8" width="196" height="96" rx="6" fill="#005a9e" stroke="#38bdf8" stroke-opacity="0.5"/><text x="22" y="28" fill="#ffffff" font-family="sans-serif" font-size="11" font-weight="700">Windows protected your PC</text><text x="22" y="42" fill="#e0f2fe" font-family="sans-serif" font-size="7.5">Defender SmartScreen prevented an unrecognised app.</text><rect x="20" y="48" width="54" height="16" rx="3" fill="rgba(255,255,255,0.14)" stroke="#fafafa" stroke-width="1.4"/><text x="26" y="59" fill="#ffffff" font-family="sans-serif" font-size="8.5" font-weight="700" text-decoration="underline">More info</text><path d="M78 56 L108 56 L108 82" stroke="#facc15" stroke-width="1.5" fill="none" stroke-dasharray="3,2"/><rect x="64" y="74" width="70" height="20" rx="4" fill="#fafafa" stroke="#facc15" stroke-width="1.6"/><text x="74" y="87" fill="#09090b" font-family="sans-serif" font-size="8.5" font-weight="700">Run anyway</text><rect x="140" y="74" width="56" height="20" rx="4" fill="rgba(255,255,255,0.18)"/><text x="149" y="87" fill="#e4e4e7" font-family="sans-serif" font-size="8">Don&apos;t run</text></svg>`,
      mac_drag: `<svg class="step-gfx" viewBox="0 0 220 112" xmlns="http://www.w3.org/2000/svg"><rect width="220" height="112" fill="#18181b"/><rect x="10" y="10" width="200" height="92" rx="8" fill="#111114" stroke="#3f3f46"/><circle cx="22" cy="20" r="3" fill="#ef4444"/><circle cx="31" cy="20" r="3" fill="#facc15"/><circle cx="40" cy="20" r="3" fill="#22c55e"/><text x="86" y="23" fill="#a1a1aa" font-family="sans-serif" font-size="8">Finder</text><rect x="26" y="34" width="52" height="52" rx="11" fill="#fafafa"/><path d="M48 47H39a3 3 0 0 0-3 3v14a3 3 0 0 0 3 3h9v-5h-6V52h6v-5z" fill="#09090b"/><path d="M67 47H58a3 3 0 0 0-3 3v14a3 3 0 0 0 3 3h9v-5h-6V52h6v-5z" fill="#09090b"/><polygon points="60,54 66,57 60,60" fill="#09090b"/><text x="20" y="96" fill="#d4d4d8" font-family="sans-serif" font-size="7.5" font-weight="600">CineCut Studio.app</text><path d="M88 60 L128 60" stroke="#fafafa" stroke-width="2.2" stroke-linecap="round"/><polygon points="126,54 136,60 126,66" fill="#fafafa"/><rect x="142" y="34" width="52" height="52" rx="10" fill="#27272a" stroke="#52525b"/><path d="M152 44 H164 L168 48 H184 V76 H152 Z" fill="#38bdf8" opacity="0.88"/><text x="144" y="96" fill="#fafafa" font-family="sans-serif" font-size="7.5" font-weight="700">Applications</text></svg>`,
      mac_open: `<svg class="step-gfx" viewBox="0 0 220 112" xmlns="http://www.w3.org/2000/svg"><rect width="220" height="112" fill="#18181b"/><rect x="14" y="8" width="192" height="96" rx="10" fill="#27272a" stroke="#52525b"/><rect x="96" y="15" width="28" height="22" rx="5" fill="#fafafa"/><text x="103" y="30" fill="#09090b" font-family="sans-serif" font-size="9" font-weight="800">CC</text><text x="110" y="48" text-anchor="middle" fill="#fafafa" font-family="sans-serif" font-size="8.5" font-weight="700">&ldquo;CineCut Studio&rdquo; is an app</text><text x="110" y="59" text-anchor="middle" fill="#a1a1aa" font-family="sans-serif" font-size="7.5">downloaded from the internet.</text><text x="110" y="69" text-anchor="middle" fill="#a1a1aa" font-family="sans-serif" font-size="7.5">Apple checked it &mdash; click Open.</text><rect x="30" y="77" width="72" height="19" rx="5" fill="#3f3f46"/><text x="66" y="89.5" text-anchor="middle" fill="#e4e4e7" font-family="sans-serif" font-size="8">Cancel</text><rect x="116" y="77" width="74" height="19" rx="5" fill="#2563eb" stroke="#93c5fd" stroke-width="1.4"/><text x="153" y="89.5" text-anchor="middle" fill="#ffffff" font-family="sans-serif" font-size="8.5" font-weight="700">Open</text></svg>`,
      linux_cli: `<svg class="step-gfx" viewBox="0 0 220 112" xmlns="http://www.w3.org/2000/svg"><rect width="220" height="112" fill="#09090b"/><rect x="10" y="10" width="200" height="92" rx="8" fill="#111114" stroke="#3f3f46"/><text x="20" y="26" fill="#71717a" font-family="monospace" font-size="8">Terminal &bull; Linux x64</text><text x="20" y="48" fill="#22c55e" font-family="monospace" font-size="8.5">$ tar -xzf CineCut-Linux.tar.gz</text><text x="20" y="66" fill="#fafafa" font-family="monospace" font-size="8.5">$ cd CineCut-Studio</text><text x="20" y="84" fill="#38bdf8" font-family="monospace" font-size="8.5" font-weight="700">$ ./&quot;CineCut Studio&quot;</text></svg>`,
      activate_key: `<svg class="step-gfx" viewBox="0 0 220 112" xmlns="http://www.w3.org/2000/svg"><rect width="220" height="112" fill="#09090b"/><rect x="16" y="10" width="188" height="92" rx="8" fill="#18181b" stroke="#3f3f46"/><text x="28" y="27" fill="#fafafa" font-family="sans-serif" font-size="9" font-weight="700">Sign in to CineCut Studio</text><rect x="28" y="34" width="164" height="18" rx="4" fill="#09090b" stroke="#27272a"/><text x="35" y="46" fill="#a1a1aa" font-family="sans-serif" font-size="7.5">Your Name</text><rect x="28" y="56" width="164" height="18" rx="4" fill="#09090b" stroke="#52525b"/><text x="35" y="68" fill="#fafafa" font-family="monospace" font-size="8">CCUT-XXXX-XXXX-XXXX</text><rect x="28" y="80" width="164" height="16" rx="4" fill="#fafafa"/><text x="110" y="91" text-anchor="middle" fill="#09090b" font-family="sans-serif" font-size="8" font-weight="700">Unlock Studio &#8594;</text></svg>`
    };
    const OS_INSTALL_GUIDES = {
      windows: {
        title: 'Downloading CineCut Studio for Windows',
        steps: [
          { img: GFX.win_edge, txt: 'If Microsoft Edge warns the file isn&apos;t commonly downloaded: click <strong>&hellip; &rarr; Keep &rarr; Show more &rarr; Keep anyway</strong>.' },
          { img: GFX.win_smartscreen, txt: 'Double-click <code>CineCut-Studio-Windows-Setup.exe</code>. If <em>Windows protected your PC</em> pops up: click <strong>More info &rarr; Run anyway</strong>.' },
          { img: GFX.activate_key, txt: 'Open CineCut Studio and enter your Name &amp; License Key to unlock your workspace.' }
        ]
      },
      macos: {
        title: 'Downloading CineCut Studio for macOS',
        steps: [
          { img: GFX.mac_drag, txt: 'Extract <code>CineCut-Studio-macOS.zip</code> and drag <strong>CineCut Studio.app</strong> into your <strong>Applications</strong> folder.' },
          { img: GFX.mac_open, txt: 'Open it from Applications. If macOS asks <em>&ldquo;downloaded from the internet&rdquo;</em>, click <strong>Open</strong>.' },
          { img: GFX.activate_key, txt: 'First launch takes ~15&ndash;20s loading CineCut 3B &amp; offline vision AI, then sign in with your Name &amp; License Key.' }
        ]
      },
      linux: {
        title: 'Downloading CineCut Studio for Linux',
        steps: [
          { img: GFX.linux_cli, txt: 'Extract <code>CineCut-Studio-Linux.tar.gz</code> and run <code>./&quot;CineCut Studio&quot;</code>.' },
          { img: GFX.activate_key, txt: 'Enter your Name &amp; License Key to activate.' }
        ]
      }
    };
    function showInstallGuide(plat, dlUrl){
      const g = OS_INSTALL_GUIDES[plat] || OS_INSTALL_GUIDES.windows;
      document.getElementById('installGuideTitle').textContent = g.title;
      document.getElementById('installGuideSteps').innerHTML = g.steps.map((s,i) =>
        `<div class="modal-step-card"><div>${s.img}</div><div><div class="step-tag">STEP ${i+1}</div><div>${s.txt}</div></div></div>`
      ).join('');
      if(dlUrl) document.getElementById('installGuideRetry').href = dlUrl;
      document.getElementById('installGuideModal').classList.add('open');
    }
    function closeInstallGuide(){ document.getElementById('installGuideModal').classList.remove('open'); }
    function renderDownloads(releases){
      document.getElementById('downloadsGrid').innerHTML = releases.map(r => `
        <div class="dl-card">
          <div>
            <h4>${r.label}</h4>
            <p class="dl-meta" style="margin-top:4px;">${r.requirements}</p>
            <p class="dl-meta" style="margin-top:6px;">${r.available?`Ready (${r.size_mb} MB)`:'Build pending'}</p>
          </div>
          <a class="btn ${r.available?'btn-primary':''}" href="${r.download_url}" download="${r.filename}" onclick="showInstallGuide('${r.platform}', this.href)">Download ${r.platform.toUpperCase()}</a>
        </div>`).join('');
    }
    function buyNow(pid){ cart=new Set([pid]); openCartModal(); }
    function openCartModal(){
      if(!cart.size){ showToast('Select a template first.'); return; }
      const sel=catalog.filter(p=>cart.has(p.id));
      document.getElementById('cartItemsSummary').innerHTML=sel.map(p=>`<div style="display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px solid var(--border);"><span>${p.name}</span><strong>N/A</strong></div>`).join('');
      document.getElementById('checkoutTotalText').textContent='N/A';
      document.getElementById('checkoutStepForm').style.display='block';
      document.getElementById('checkoutStepDone').style.display='none';
      document.getElementById('checkoutModal').classList.add('open');
    }
    function closeModal(){ document.getElementById('checkoutModal').classList.remove('open'); }
    async function submitOrder(){
      const buyer_name=document.getElementById('buyerName').value.trim(), buyer_email=document.getElementById('buyerEmail').value.trim();
      const res=await fetch('/api/store/checkout',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({product_ids:Array.from(cart),buyer_name,buyer_email,currency})});
      const data=await res.json();
      if(!res.ok){ showToast(data.detail||'Checkout error'); return; }
      lastLicenseKey=data.order.license_key;
      document.getElementById('issuedKeyDisplay').textContent=`${lastLicenseKey} (PIN: ${data.order.one_time_pin_10 || 'Generated'})`;
      document.getElementById('downloadPackLink').href=`/api/store/pack/${encodeURIComponent(lastLicenseKey)}`;
      document.getElementById('checkoutStepForm').style.display='none';
      document.getElementById('checkoutStepDone').style.display='block';
      cart.clear(); renderCatalog();
    }
    async function getClientFingerprint(){
      const raw=[navigator.userAgent,navigator.platform,screen.width+'x'+screen.height,Intl.DateTimeFormat().resolvedOptions().timeZone].join('|');
      const buf=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(raw));
      return Array.from(new Uint8Array(buf)).map(b=>b.toString(16).padStart(2,'0')).join('');
    }
    async function activateIssuedKey(){ if(!lastLicenseKey)return; document.getElementById('licKeyInput').value=lastLicenseKey; await activateLicense(); }
    async function activateLicense(){
      const key=document.getElementById('licKeyInput').value.trim();
      if(!key){ showToast('Paste a license key.'); return; }
      const fp=await getClientFingerprint();
      const res=await fetch('/api/store/activate',{method:'POST',headers:{'Content-Type':'application/json','X-Device-Fingerprint':fp},body:JSON.stringify({license_key:key,fingerprint:fp,hostname:navigator.platform||'Browser',os_platform:navigator.platform||'Browser'})});
      const data=await res.json();
      const el=document.getElementById('licResult');
      if(!res.ok){ el.style.color='var(--red)'; el.textContent=data.detail||'Activation failed'; return; }
      el.style.color='var(--green)'; el.textContent=`Activated (${data.order_id}): ${(data.templates||[]).join(', ')}`;
      showToast('Device locked & templates ready!');
    }
    function downloadPackByKey(){ const k=document.getElementById('licKeyInput').value.trim(); if(k) window.location.href=`/api/store/pack/${encodeURIComponent(k)}`; }
    loadStoreData();
  </script>
</body>
</html>
"""
