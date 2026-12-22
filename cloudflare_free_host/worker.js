/**
 * CineCut Studio — $0/Month Forever Cloudflare Worker + D1 SQLite Edge Server
 * Hosts the Landing Website (/), Template Checkout (/api/store/checkout),
 * Hardware-Fingerprint Anti-Leak Licensing (/api/license/verify),
 * Rotating 10-Digit Passcode Admin Panel (/admin), and redirects app downloads
 * straight to $0-forever GitHub Releases CDN assets.
 */

const TEMPLATE_VAULT = {
  tpl_movie_recap_telugu: {
    id: 'tpl_movie_recap_telugu',
    name: 'Serious Movie Recap Studio (Part 1/2 + Cliffhanger)',
    explanation: 'Scans full movie subtitles or speech, detects the standalone movie title card via OCR, inspects scenes frame-by-frame for character panning & two-speaker dialogue cuts, narrates a fast serious story via AI (or your uploaded announcer track), and closes Part 1 on a blurred cliffhanger with an animated Subscribe + Bell popup.',
    description: '4-5m serious story recap: OCR Title Card + Pan/2-Speaker Cuts + AI/Custom VO + Cliffhanger Blur.',
    template_type: 'movie_recap', language: 'te', script_style: 'native', aspect_ratio: '9:16',
    caption_preset: 'slumart', caption_position: 'bottom', caption_mode: 'speech_only', pacing_mode: 'balanced',
    target_duration: 265, video_mood: 'Serious Thriller Recap', music_preference: 'auto_match', music_track: 'hitman.mp3',
    bgm_volume: 0.085, enable_title_card: true, enable_end_credits: false, enable_blur_in: true, enable_fades: true,
    enable_watermark: false, watermark: 'none', watermark_position: 'top_right', title_accent: 'amber',
    bg_removal_mode: 'none', narrator_mode: 'ai_voiceover', intro_style: 'none', troll_frequency: 'none',
    sequence_blocks: ['hook', 'intro', 'review_body', 'outro'], custom_intro_clip: '', custom_outro_clip: '',
    prompt_template: 'Strictly serious scene-accurate movie recap, syncing OCR movie title card on announcement and ending on a Part 1 cliffhanger.'
  },
  tpl_movie_review_troll: {
    id: 'tpl_movie_review_troll',
    name: 'Troll Movie Review Pro (60s Dialogue Only)',
    explanation: 'Pairs your announcer review video (or generated AI reviewer narration) line-by-line with matching movie/trailer cutaways, removes room background via neural cutout or chroma key, drops emotion-matched troll/reaction clips, and exports a clean 60s short with burned captions.',
    description: '60s dialogue-only review + cutaways + BG removal + emotion-aware meme drops.',
    template_type: 'movie_review', language: 'te', script_style: 'native', aspect_ratio: '9:16',
    caption_preset: 'slumart', caption_position: 'smart', caption_mode: 'speech_only', pacing_mode: 'hyper_viral',
    target_duration: 60, video_mood: 'Movie Review & Trolls', music_preference: 'no_music', music_track: 'none',
    bgm_volume: 0.0, enable_title_card: false, enable_end_credits: false, enable_blur_in: true, enable_fades: true,
    enable_watermark: false, watermark: 'none', watermark_position: 'top_right', title_accent: 'amber',
    bg_removal_mode: 'face_cutout', narrator_mode: 'uploaded_announcer', intro_style: 'none', troll_frequency: 'elevate_emotion',
    sequence_blocks: ['hook', 'intro', 'review_body', 'outro'], custom_intro_clip: '', custom_outro_clip: '',
    prompt_template: 'Analyze every sentence of the review, cut in matching trailer shots, drop fitting trolls, and wrap cleanly in 60 seconds.'
  },
  tpl_qwen_svg_studio: {
    id: 'tpl_qwen_svg_studio',
    name: 'Qwen-SVG AI Motion Graphics',
    explanation: 'Open-world visual research, live stroke-by-stroke SVG drawing, and video export at any timestamp length.',
    description: '1.5B SVG Harness: 6 aesthetic styles, live stroke drawing, WebAudio C-DCT chime & MP4 render.',
    template_type: 'qwen_svg', language: 'en', script_style: 'native', aspect_ratio: '9:16',
    caption_preset: 'none', caption_position: 'bottom', caption_mode: 'none', pacing_mode: 'balanced',
    target_duration: 10, video_mood: 'Qwen-SVG Motion Art', music_preference: 'no_music', music_track: 'none',
    bgm_volume: 0.0, enable_title_card: false, enable_end_credits: false, enable_blur_in: false, enable_fades: true,
    enable_watermark: false, watermark: 'none', watermark_position: 'top_right', title_accent: 'amber',
    bg_removal_mode: 'none', narrator_mode: 'none', intro_style: 'none', troll_frequency: 'none',
    sequence_blocks: ['svg_stage'], custom_intro_clip: '', custom_outro_clip: '',
    prompt_template: 'Creative animated vector artwork'
  },
  tpl_visualize_studio: {
    id: 'tpl_visualize_studio',
    name: 'Visualize Interactive 3D & Explainer Studio',
    explanation: 'Builds step-by-step interactive 3D physical CAD cutaways and Braun/Rams tactile explanatory diagrams from engineering presets or any custom topic, and renders clean educational videos (MP4).',
    description: '3D Physical CAD & 2D Braun/Rams Educational Explainer Videos (Turbofan, Raptor, EUV, AI & Custom Topics).',
    template_type: 'visualize', language: 'en', script_style: 'native', aspect_ratio: '16:9',
    caption_preset: 'none', caption_position: 'bottom', caption_mode: 'none', pacing_mode: 'balanced',
    target_duration: 18, video_mood: 'Interactive Visualize Studio', music_preference: 'no_music', music_track: 'none',
    bgm_volume: 0.0, enable_title_card: false, enable_end_credits: false, enable_blur_in: false, enable_fades: true,
    enable_watermark: false, watermark: 'none', watermark_position: 'top_right', title_accent: 'amber',
    bg_removal_mode: 'none', narrator_mode: 'none', intro_style: 'none', troll_frequency: 'none',
    sequence_blocks: ['visualize_stage'], custom_intro_clip: '', custom_outro_clip: '',
    prompt_template: 'Explain how transformer self-attention works'
  }
};

async function loadBackendTemplateCatalog(env) {
  const cat = { ...TEMPLATE_VAULT };
  try {
    const st = await env.DB.prepare('SELECT private_templates_url FROM settings WHERE id = 1').first();
    const privUrl = (st && st.private_templates_url || '').trim();
    if (privUrl.startsWith('http')) {
      const hdrs = { 'User-Agent': 'CineCut-Edge-Vault/1.0', Accept: 'application/json' };
      if (env.GITHUB_TOKEN) hdrs.Authorization = `Bearer ${env.GITHUB_TOKEN}`;
      const res = await fetch(privUrl, { headers: hdrs });
      if (res.ok) {
        const raw = await res.json();
        const items = Array.isArray(raw) ? raw : (raw.templates || []);
        for (const t of items) if (t && t.id) cat[t.id] = t;
      }
    }
  } catch (_) {}
  return cat;
}

const STORE_CATALOG = [
  {
    id: 'pack_troll_review',
    badge: 'TEMPLATE 01',
    name: 'Troll Movie Review Pro (60s Dialogue Only)',
    tagline: 'AI frame-by-frame review cutter with trailer cutaways, neural BG removal & meme vault.',
    template_ids: ['tpl_movie_review_troll'],
    price_usd: 19,
    price_inr: 799,
    languages: ['Telugu', 'Hindi', 'Tamil', 'English'],
    highlights: [
      'Hook -> Intro -> Trailer Cutaways + Reaction Vault -> Outro',
      'AI Face/Bust Background Removal + Auto Chroma Key',
      'Dialogue-Only Clean Audio (Zero unwanted BGM clash)',
      'Native & Romanized burned captions'
    ],
    is_bundle: false
  },
  {
    id: 'pack_serious_recap',
    badge: 'TEMPLATE 02',
    name: 'Serious Movie Recap Studio (Part 1/2 + Cliffhanger)',
    tagline: 'Full-movie subtitle & visual analyzer, OCR title matcher, AI narrator & Subscribe bell cliffhanger.',
    template_ids: ['tpl_movie_recap_telugu'],
    price_usd: 29,
    price_inr: 1199,
    languages: ['Telugu', 'Hindi', 'Tamil', 'English'],
    highlights: [
      'OCR Movie Title Screen finder synced to title announcement',
      'CineCut Vision moving character pan & 2-speaker cuts',
      'Fast realistic CineCut Neural Voiceover + synchronized captions',
      'Progressive blur Cliffhanger with animated Subscribe & Bell UI'
    ],
    is_bundle: false
  },
  {
    id: 'pack_qwen_svg_studio',
    badge: 'TEMPLATE 03',
    name: 'Qwen-SVG AI Motion Graphics',
    tagline: 'Open-world visual research, live stroke-by-stroke SVG drawing & MP4 video export at any duration.',
    template_ids: ['tpl_qwen_svg_studio'],
    price_usd: 19,
    price_inr: 799,
    languages: ['Telugu', 'Hindi', 'Tamil', 'English'],
    highlights: [
      '6 visual aesthetics with live stroke-by-stroke pen-draw reveal',
      'Open-world Wikipedia/Commons visual lookup + K-means Bezier tracer',
      'Arbitrary duration MP4 export (Seconds, Minutes, or Hours)'
    ],
    is_bundle: false
  },
  {
    id: 'pack_visualize_studio',
    badge: 'TEMPLATE 04',
    name: 'Visualize Interactive 3D & Explainer Studio',
    tagline: 'Interactive 3D physical CAD engineering cutaways & custom educational diagram MP4 export.',
    template_ids: ['tpl_visualize_studio'],
    price_usd: 19,
    price_inr: 799,
    languages: ['English', 'Telugu', 'Hindi', 'Tamil'],
    highlights: [
      '7 built-in 3D WebGL CAD engineering lessons (Turbofan, Raptor, ASML EUV, Mechazilla)',
      'Custom topic Braun/Rams Engine C educational diagram generator',
      'Automated step-by-step WebGL/SVG to MP4 export in dark or light mode'
    ],
    is_bundle: false
  },
  {
    id: 'pack_creator_bundle',
    badge: 'ALL-ACCESS BUNDLE',
    name: 'CineCut Pro All-Template Bundle',
    tagline: 'Unlock Troll Movie Review Pro + Serious Movie Recap Studio + Qwen-SVG + Visualize 3D Studio.',
    template_ids: ['tpl_movie_review_troll', 'tpl_movie_recap_telugu', 'tpl_qwen_svg_studio', 'tpl_visualize_studio'],
    price_usd: 39,
    price_inr: 1499,
    languages: ['Telugu', 'Hindi', 'Tamil', 'English'],
    highlights: [
      'Both Troll Review (60s) & Serious Movie Recap (4-5m Part 1/2)',
      'Single-seat desktop certificate for macOS, Windows, Linux',
      'All AI weights bundled cleanly offline',
      'Instant unlock inside your desktop Template Store'
    ],
    is_bundle: true
  }
];

function jsonResp(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Headers': 'Content-Type, X-Admin-Token, X-Device-Fingerprint, X-Device-Hostname',
      'Access-Control-Allow-Methods': 'GET, POST, OPTIONS'
    }
  });
}

function random10Digit() {
  const arr = new Uint32Array(2);
  crypto.getRandomValues(arr);
  const num = ((BigInt(arr[0]) << 32n) | BigInt(arr[1])) % 10000000000n;
  return num.toString().padStart(10, '0');
}

function randomToken() {
  const bytes = new Uint8Array(24);
  crypto.getRandomValues(bytes);
  return Array.from(bytes).map(b => b.toString(16).padStart(2, '0')).join('');
}

async function sha256Hex(str) {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(str));
  return Array.from(new Uint8Array(buf)).map(b => b.toString(16).padStart(2, '0')).join('');
}

async function hmacSign(secret, payload) {
  const key = await crypto.subtle.importKey(
    'raw',
    new TextEncoder().encode(secret || 'cinecut-edge-secret'),
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign']
  );
  const sig = await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(payload));
  return Array.from(new Uint8Array(sig)).map(b => b.toString(16).padStart(2, '0')).join('');
}

async function ensureSeeded(env) {
  const row = await env.DB.prepare('SELECT current_code FROM admin_auth WHERE id = 1').first();
  const now = Math.floor(Date.now() / 1000);
  if (!row) {
    const code = random10Digit();
    await env.DB.prepare('INSERT INTO admin_auth (id, current_code, rotated_at, rotations_count) VALUES (1, ?, ?, 0)').bind(code, now).run();
    await env.DB.prepare("INSERT OR IGNORE INTO settings (id, github_repo, github_branch, private_templates_url, notify_webhook_url, url_macos, url_windows, url_linux) VALUES (1, 'Danaemisdan/AI-editor', 'main', '', '', '', '', '')").run();
  }
}

async function notifyWebhook(env, alert) {
  const st = await env.DB.prepare('SELECT notify_webhook_url FROM settings WHERE id = 1').first();
  const url = (st && st.notify_webhook_url || '').trim();
  if (!url.startsWith('http')) return;
  const text = `[CineCut Security Alert] ${alert.type} | User: ${alert.account_name} (${alert.email}) | Key: ${alert.license_key} | New Laptop: ${alert.new_hostname} (${alert.new_os}) | IP: ${alert.new_ip} | Known IP: ${alert.old_ip}`;
  try {
    await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content: text, text, alert })
    });
  } catch (_) {}
}

async function requireAdmin(request, env) {
  const tok = request.headers.get('x-admin-token') || '';
  if (!tok) return false;
  const now = Math.floor(Date.now() / 1000);
  const s = await env.DB.prepare('SELECT token FROM admin_sessions WHERE token = ? AND exp > ?').bind(tok, now).first();
  return Boolean(s);
}

export default {
  async fetch(request, env) {
    if (request.method === 'OPTIONS') return jsonResp({ ok: true });
    await ensureSeeded(env);

    const url = new URL(request.url);
    const p = url.pathname;
    const ip = request.headers.get('cf-connecting-ip') || request.headers.get('x-forwarded-for') || '0.0.0.0';
    const now = Math.floor(Date.now() / 1000);

    if (p === '/api/health') return jsonResp({ status: 'ok', host: 'cloudflare_free_forever' });

    if (p === '/api/app/latest') {
      const st = await env.DB.prepare('SELECT app_version, release_notes, github_repo, github_branch, url_macos, url_windows, url_linux FROM settings WHERE id = 1').first() || {};
      const gh = st.github_repo || 'Danaemisdan/AI-editor';
      return jsonResp({
        version: st.app_version || '1.0.0',
        release_notes: st.release_notes || '',
        github_repo: gh,
        github_branch: st.github_branch || 'main',
        download_urls: {
          macos: st.url_macos || `https://github.com/${gh}/releases/latest/download/CineCut-Studio-macOS.zip`,
          windows: st.url_windows || `https://github.com/${gh}/releases/latest/download/CineCut-Studio-Windows-Setup.exe`,
          linux: st.url_linux || `https://github.com/${gh}/releases/latest/download/CineCut-Studio-Linux.tar.gz`
        }
      });
    }

    if (p === '/api/license/heartbeat' && request.method === 'POST') {
      const body = await request.json();
      const licKey = String(body.license_key || '').trim();
      const fp = String(body.fingerprint || '').trim();
      const delta = Math.min(Math.max(0, Number(body.delta_seconds || 0)), 600);
      const rend = body.rendered ? 1 : 0;
      const acc = await env.DB.prepare('SELECT * FROM accounts WHERE UPPER(license_key) = UPPER(?)').bind(licKey).first();
      if (!acc) return jsonResp({ active: true, revoked: false });
      if (acc.revoked) return jsonResp({ active: false, revoked: true, reason: 'License revoked or suspended by owner.' }, 403);
      if (fp) {
        const dev = await env.DB.prepare('SELECT status FROM devices WHERE account_id = ? AND fingerprint = ?').bind(acc.account_id, fp).first();
        if (dev && dev.status === 'blocked') return jsonResp({ active: false, revoked: true, device_blocked: true, reason: 'Device blocked by owner.' }, 403);
        await env.DB.prepare('UPDATE devices SET last_seen = ?, last_ip = ? WHERE account_id = ? AND fingerprint = ?').bind(now, ip, acc.account_id, fp).run();
      }
      await env.DB.prepare('UPDATE accounts SET last_seen_at = ?, last_ip = ?, usage_seconds = COALESCE(usage_seconds,0) + ?, render_count = COALESCE(render_count,0) + ? WHERE account_id = ?')
        .bind(now, ip, delta, rend, acc.account_id).run();
      const unlocked = JSON.parse(acc.unlocked_templates || '[]');
      const cat = await loadBackendTemplateCatalog(env);
      const defs = unlocked.map(tid => cat[tid]).filter(Boolean);
      return jsonResp({ active: true, revoked: false, unlocked_templates: unlocked, unlocked_template_defs: defs });
    }

    if (p === '/api/license/check-status' && request.method === 'POST') {
      const body = await request.json();
      const licKey = String(body.license_key || '').trim();
      const fp = String(body.fingerprint || '').trim();
      const acc = await env.DB.prepare('SELECT * FROM accounts WHERE UPPER(license_key) = UPPER(?)').bind(licKey).first();
      if (!acc) return jsonResp({ active: true, revoked: false });
      if (acc.revoked) return jsonResp({ active: false, revoked: true, reason: 'License revoked or suspended by owner.' }, 403);
      if (fp) {
        const dev = await env.DB.prepare('SELECT status FROM devices WHERE account_id = ? AND fingerprint = ?').bind(acc.account_id, fp).first();
        if (dev && dev.status === 'blocked') return jsonResp({ active: false, revoked: true, device_blocked: true, reason: 'Device blocked by owner.' }, 403);
      }
      const unlocked = JSON.parse(acc.unlocked_templates || '[]');
      const cat = await loadBackendTemplateCatalog(env);
      const defs = unlocked.map(tid => cat[tid]).filter(Boolean);
      return jsonResp({ active: true, revoked: false, unlocked_templates: unlocked, unlocked_template_defs: defs });
    }

    if (p === '/api/store/catalog') return jsonResp({ status: 'success', products: STORE_CATALOG });

    if (p === '/api/store/releases') {
      const st = await env.DB.prepare('SELECT github_repo, url_macos, url_windows, url_linux FROM settings WHERE id = 1').first() || {};
      const gh = st.github_repo || 'Danaemisdan/AI-editor';
      const uMac = st.url_macos || `https://github.com/${gh}/releases/latest/download/CineCut-Studio-macOS.zip`;
      const uWin = st.url_windows || `https://github.com/${gh}/releases/latest/download/CineCut-Studio-Windows-Setup.exe`;
      const uLin = st.url_linux || `https://github.com/${gh}/releases/latest/download/CineCut-Studio-Linux.tar.gz`;
      const releases = [
        { platform: 'macos', label: 'macOS (Apple Silicon & Intel)', filename: 'CineCut-Studio-macOS.zip', requirements: 'macOS 12+ • Bundled Offline AI', available: true, size_mb: 1896, download_url: uMac },
        { platform: 'windows', label: 'Windows 10 / 11 (x64)', filename: 'CineCut-Studio-Windows-Setup.exe', requirements: 'Windows 10/11 64-bit • Bundled Offline AI', available: true, size_mb: 1800, download_url: uWin },
        { platform: 'linux', label: 'Linux (x64 App Bundle)', filename: 'CineCut-Studio-Linux.tar.gz', requirements: 'Ubuntu / Debian / Fedora • Bundled Offline AI', available: true, size_mb: 1780, download_url: uLin }
      ];
      return jsonResp({ status: 'success', releases });
    }

    if (p.startsWith('/api/store/download-app/')) {
      const plat = p.split('/').pop().toLowerCase();
      const st = await env.DB.prepare('SELECT github_repo, url_macos, url_windows, url_linux FROM settings WHERE id = 1').first() || {};
      const gh = st.github_repo || 'Danaemisdan/AI-editor';
      const map = {
        macos: st.url_macos || `https://github.com/${gh}/releases/latest/download/CineCut-Studio-macOS.zip`,
        windows: st.url_windows || `https://github.com/${gh}/releases/latest/download/CineCut-Studio-Windows-Setup.exe`,
        linux: st.url_linux || `https://github.com/${gh}/releases/latest/download/CineCut-Studio-Linux.tar.gz`
      };
      if (!map[plat]) return jsonResp({ detail: 'Unknown OS platform' }, 404);
      return Response.redirect(map[plat], 302);
    }

    if (p === '/api/store/checkout' && request.method === 'POST') {
      const body = await request.json();
      const ids = body.product_ids || [];
      const chosen = STORE_CATALOG.filter(c => ids.includes(c.id));
      if (!chosen.length) return jsonResp({ detail: 'No valid pack selected' }, 400);
      const email = String(body.buyer_email || 'creator@cinecut.app').trim().toLowerCase();
      const name = String(body.buyer_name || 'Creator').trim().slice(0, 80);
      const cur = String(body.currency || 'USD').toUpperCase() === 'INR' ? 'INR' : 'USD';
      const total = chosen.reduce((a, c) => a + (cur === 'INR' ? c.price_inr : c.price_usd), 0);
      const tpls = Array.from(new Set(chosen.flatMap(c => c.template_ids)));

      const ordId = 'ORD-' + randomToken().slice(0, 8).toUpperCase();
      const h = (await sha256Hex(ordId + ':' + email + ':' + now)).toUpperCase();
      const lkey = `CCUT-${h.slice(0, 4)}-${h.slice(4, 8)}-${h.slice(8, 12)}`;
      const pin = random10Digit();

      await env.DB.prepare('INSERT INTO orders (order_id, license_key, buyer_name, buyer_email, product_ids, currency, total_amount, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)')
        .bind(ordId, lkey, name, email, JSON.stringify(ids), cur, total, now).run();

      const existingAcc = await env.DB.prepare('SELECT * FROM accounts WHERE email = ?').bind(email).first();
      if (existingAcc) {
        const merged = Array.from(new Set([...JSON.parse(existingAcc.unlocked_templates || '[]'), ...tpls]));
        await env.DB.prepare('UPDATE accounts SET unlocked_templates = ?, one_time_pin_10 = ?, name = ? WHERE account_id = ?')
          .bind(JSON.stringify(merged), pin, name, existingAcc.account_id).run();
      } else {
        await env.DB.prepare('INSERT INTO accounts (account_id, name, email, license_key, one_time_pin_10, unlocked_templates, max_devices, revoked, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?, ?)')
          .bind('ACC-' + randomToken().slice(0, 8).toUpperCase(), name, email, lkey, pin, JSON.stringify(tpls), 'Store ' + ordId, now).run();
      }
      return jsonResp({ status: 'success', order: { order_id: ordId, license_key: lkey, one_time_pin_10: pin, total_amount: total, currency: cur, template_ids: tpls } });
    }

    if ((p === '/api/license/verify' || p === '/api/store/activate') && request.method === 'POST') {
      const body = await request.json();
      const nameIn = String(body.name || body.buyer_name || '').trim();
      const keyIn = String(body.license_key || body.pin_10 || '').trim();
      const fp = String(body.fingerprint || request.headers.get('x-device-fingerprint') || '').trim() || await sha256Hex(ip + (body.hostname || ''));
      const host = String(body.hostname || request.headers.get('x-device-hostname') || 'Unknown Device').slice(0, 80);
      const osPlat = String(body.os_platform || 'Unknown OS').slice(0, 64);
      const arch = String(body.cpu_arch || 'x64').slice(0, 24);

      let acc = await env.DB.prepare('SELECT * FROM accounts WHERE UPPER(license_key) = UPPER(?) OR one_time_pin_10 = ?').bind(keyIn, keyIn).first();
      if (!acc) return jsonResp({ detail: 'Invalid license key or 10-digit code.' }, 403);
      if (acc.revoked) return jsonResp({ detail: 'License revoked by owner.' }, 403);
      if (nameIn && String(acc.name || '').trim().toLowerCase() !== nameIn.toLowerCase()) {
        return jsonResp({ detail: 'Name does not match this License Key / PIN.' }, 403);
      }

      // Rotate per-user 10-digit PIN if used
      if (acc.one_time_pin_10 === keyIn) {
        await env.DB.prepare('UPDATE accounts SET one_time_pin_10 = ? WHERE account_id = ?').bind(random10Digit(), acc.account_id).run();
      }

      const devs = (await env.DB.prepare('SELECT * FROM devices WHERE account_id = ?').bind(acc.account_id).all()).results || [];
      const approved = devs.filter(d => d.status === 'approved');
      const known = devs.find(d => d.fingerprint === fp);
      const unlocked = JSON.parse(acc.unlocked_templates || '[]');

      if (known) {
        if (known.status === 'blocked') return jsonResp({ detail: 'Device blocked by owner.' }, 403);
        await env.DB.prepare('UPDATE devices SET last_ip = ?, last_seen = ?, hostname = ? WHERE id = ?').bind(ip, now, host, known.id).run();
        await env.DB.prepare('UPDATE accounts SET last_seen_at = ?, last_ip = ? WHERE account_id = ?').bind(now, ip, acc.account_id).run();
        if (known.last_ip !== ip) {
          const alt = { alert_id: 'ALT-' + randomToken().slice(0, 8).toUpperCase(), severity: 'info', type: 'NEW_IP_DETECTED', account_id: acc.account_id, account_name: acc.name, email: acc.email, license_key: acc.license_key, old_ip: known.last_ip, known_device: known.hostname, new_ip: ip, new_hostname: host, new_os: osPlat, new_fingerprint: fp };
          await env.DB.prepare('INSERT INTO alerts (alert_id, severity, type, account_id, account_name, email, license_key, old_ip, known_device, new_ip, new_hostname, new_os, new_fingerprint, created_at, resolved) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)')
            .bind(alt.alert_id, alt.severity, alt.type, alt.account_id, alt.account_name, alt.email, alt.license_key, alt.old_ip, alt.known_device, alt.new_ip, alt.new_hostname, alt.new_os, alt.new_fingerprint, now).run();
          await notifyWebhook(env, alt);
        }
        const cat = await loadBackendTemplateCatalog(env);
        const defs = unlocked.map(tid => cat[tid]).filter(Boolean);
        const payload = JSON.stringify({ license_key: acc.license_key, fingerprint: fp, unlocked_templates: unlocked, exp: now + 7 * 86400 });
        return jsonResp({ status: 'activated', order_id: acc.license_key, account_name: acc.name, unlocked_templates: unlocked, unlocked_template_defs: defs, offline_token: payload + '::' + await hmacSign(env.HMAC_SECRET, payload) });
      }

      if (approved.length < acc.max_devices) {
        await env.DB.prepare('INSERT INTO devices (account_id, fingerprint, hostname, os_platform, cpu_arch, first_ip, last_ip, first_seen, last_seen, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)')
          .bind(acc.account_id, fp, host, osPlat, arch, ip, ip, now, now, 'approved').run();
        await env.DB.prepare('UPDATE accounts SET last_seen_at = ?, last_ip = ? WHERE account_id = ?').bind(now, ip, acc.account_id).run();
        await env.DB.prepare('INSERT INTO alerts (alert_id, severity, type, account_id, account_name, email, license_key, old_ip, known_device, new_ip, new_hostname, new_os, new_fingerprint, created_at, resolved) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)')
          .bind('ALT-' + randomToken().slice(0, 8).toUpperCase(), 'info', 'FIRST_DEVICE_REGISTERED', acc.account_id, acc.name, acc.email, acc.license_key, '-', '-', ip, host, `${osPlat} (${arch})`, fp, now).run();
        const cat = await loadBackendTemplateCatalog(env);
        const defs = unlocked.map(tid => cat[tid]).filter(Boolean);
        const payload = JSON.stringify({ license_key: acc.license_key, fingerprint: fp, unlocked_templates: unlocked, exp: now + 7 * 86400 });
        return jsonResp({ status: 'activated', order_id: acc.license_key, account_name: acc.name, unlocked_templates: unlocked, unlocked_template_defs: defs, offline_token: payload + '::' + await hmacSign(env.HMAC_SECRET, payload) });
      }

      // Leak blocked + owner alert!
      const refDev = approved[0];
      await env.DB.prepare('INSERT OR REPLACE INTO devices (account_id, fingerprint, hostname, os_platform, cpu_arch, first_ip, last_ip, first_seen, last_seen, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)')
        .bind(acc.account_id, fp, host, osPlat, arch, ip, ip, now, now, 'pending_blocked').run();
      const alt = { alert_id: 'ALT-' + randomToken().slice(0, 8).toUpperCase(), severity: 'critical', type: 'NEW_DEVICE_LEAK_BLOCKED', account_id: acc.account_id, account_name: acc.name, email: acc.email, license_key: acc.license_key, old_ip: refDev.last_ip, known_device: `${refDev.hostname} (${refDev.os_platform})`, new_ip: ip, new_hostname: host, new_os: `${osPlat} (${arch})`, new_fingerprint: fp };
      await env.DB.prepare('INSERT INTO alerts (alert_id, severity, type, account_id, account_name, email, license_key, old_ip, known_device, new_ip, new_hostname, new_os, new_fingerprint, created_at, resolved) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)')
        .bind(alt.alert_id, alt.severity, alt.type, alt.account_id, alt.account_name, alt.email, alt.license_key, alt.old_ip, alt.known_device, alt.new_ip, alt.new_hostname, alt.new_os, alt.new_fingerprint, now).run();
      await notifyWebhook(env, alt);
      return jsonResp({ detail: `New laptop detected (${host}, IP ${ip}). Blocked & owner alerted.` }, 403);
    }

    if (p === '/api/admin/login' && request.method === 'POST') {
      const body = await request.json();
      const submitted = String(body.code || '').replace(/\\D/g, '');
      const auth = await env.DB.prepare('SELECT * FROM admin_auth WHERE id = 1').first();
      if (!auth || submitted.length !== 10 || submitted !== auth.current_code) {
        return jsonResp({ detail: 'Invalid 10-digit passcode' }, 401);
      }
      const nextCode = random10Digit();
      const tok = randomToken();
      await env.DB.prepare('UPDATE admin_auth SET current_code = ?, rotated_at = ?, rotations_count = rotations_count + 1 WHERE id = 1').bind(nextCode, now).run();
      await env.DB.prepare('INSERT INTO admin_sessions (token, ip, created_at, exp) VALUES (?, ?, ?, ?)').bind(tok, ip, now, now + 43200).run();
      return jsonResp({ token: tok, next_admin_code: nextCode, rotations_count: (auth.rotations_count || 0) + 1 });
    }

    if (p.startsWith('/api/admin/')) {
      if (!(await requireAdmin(request, env))) return jsonResp({ detail: 'Unauthorized' }, 401);
      if (p === '/api/admin/dashboard') {
        const auth = await env.DB.prepare('SELECT current_code, rotated_at, rotations_count FROM admin_auth WHERE id = 1').first();
        const st = await env.DB.prepare('SELECT app_version, release_notes, github_repo, github_branch, notify_webhook_url, url_macos, url_windows, url_linux FROM settings WHERE id = 1').first() || {};
        const accsRaw = (await env.DB.prepare('SELECT * FROM accounts ORDER BY created_at DESC').all()).results || [];
        const devsRaw = (await env.DB.prepare('SELECT * FROM devices').all()).results || [];
        const accounts = accsRaw.map(a => ({ ...a, unlocked_templates: JSON.parse(a.unlocked_templates || '[]'), devices: devsRaw.filter(d => d.account_id === a.account_id) }));
        const alerts = (await env.DB.prepare('SELECT * FROM alerts ORDER BY created_at DESC LIMIT 80').all()).results || [];
        return jsonResp({ admin_auth: auth, settings: { app_version: st.app_version || '1.0.0', release_notes: st.release_notes || '', github_repo: st.github_repo || '', github_branch: st.github_branch || 'main', notify_webhook_url: st.notify_webhook_url, release_urls: { macos: st.url_macos, windows: st.url_windows, linux: st.url_linux } }, accounts, alerts });
      }
      if (p === '/api/admin/rotate-code' && request.method === 'POST') {
        const nextCode = random10Digit();
        await env.DB.prepare('UPDATE admin_auth SET current_code = ?, rotated_at = ?, rotations_count = rotations_count + 1 WHERE id = 1').bind(nextCode, now).run();
        return jsonResp({ next_admin_code: nextCode });
      }
      if (p === '/api/admin/accounts' && request.method === 'POST') {
        const body = await request.json();
        const buyerName = String(body.name || '').trim().slice(0, 80);
        if (!buyerName) return jsonResp({ detail: 'Buyer name required' }, 400);
        const slug = buyerName.toLowerCase().replace(/[^a-z0-9]/g, '').slice(0, 16) || 'creator';
        const email = String(body.email || '').trim().toLowerCase() || `${slug}.${randomToken().slice(0, 6)}@buyer.cinecut`;
        const customKey = String(body.license_key || '').trim().toUpperCase();
        const lkey = customKey || `CCUT-${(await sha256Hex(email + now + randomToken())).toUpperCase().slice(0, 12).replace(/(.{4})(?=.)/g, '$1-')}`;
        const acc = { account_id: 'ACC-' + randomToken().slice(0, 8).toUpperCase(), name: buyerName, email, license_key: lkey, one_time_pin_10: random10Digit(), unlocked_templates: body.unlocked_templates || ['tpl_movie_review_troll'], max_devices: Number(body.max_devices || 1) };
        await env.DB.prepare('INSERT INTO accounts (account_id, name, email, license_key, one_time_pin_10, unlocked_templates, max_devices, revoked, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)')
          .bind(acc.account_id, acc.name, acc.email, acc.license_key, acc.one_time_pin_10, JSON.stringify(acc.unlocked_templates), acc.max_devices, 'Admin', now).run();
        return jsonResp({ status: 'success', account: acc });
      }
      if (p === '/api/admin/device-action' && request.method === 'POST') {
        const body = await request.json();
        const status = body.action === 'approve' ? 'approved' : 'blocked';
        await env.DB.prepare('UPDATE devices SET status = ? WHERE account_id = ? AND fingerprint = ?').bind(status, body.account_id, body.fingerprint).run();
        await env.DB.prepare('UPDATE alerts SET resolved = 1 WHERE account_id = ? AND new_fingerprint = ?').bind(body.account_id, body.fingerprint).run();
        return jsonResp({ status: 'ok' });
      }
      if (p === '/api/admin/revoke' && request.method === 'POST') {
        const body = await request.json();
        await env.DB.prepare('UPDATE accounts SET revoked = ? WHERE account_id = ?').bind(body.revoked ? 1 : 0, body.account_id).run();
        return jsonResp({ status: 'ok' });
      }
      if (p === '/api/admin/account-templates' && request.method === 'POST') {
        const body = await request.json();
        const acc = await env.DB.prepare('SELECT unlocked_templates FROM accounts WHERE account_id = ?').bind(body.account_id).first();
        if (!acc) return jsonResp({ detail: 'Account not found' }, 404);
        const mode = String(body.mode || 'replace').toLowerCase();
        const incoming = body.unlocked_templates || [];
        let next = incoming;
        if (mode === 'add') {
          next = Array.from(new Set([...JSON.parse(acc.unlocked_templates || '[]'), ...incoming]));
        } else if (mode === 'remove') {
          const rem = new Set(incoming);
          next = JSON.parse(acc.unlocked_templates || '[]').filter(x => !rem.has(x));
        }
        await env.DB.prepare('UPDATE accounts SET unlocked_templates = ? WHERE account_id = ?').bind(JSON.stringify(next), body.account_id).run();
        return jsonResp({ status: 'success', unlocked_templates: next });
      }
      if (p === '/api/admin/settings' && request.method === 'POST') {
        const body = await request.json();
        const ru = body.release_urls || {};
        await env.DB.prepare('UPDATE settings SET github_repo = ?, github_branch = ?, private_templates_url = ?, app_version = ?, release_notes = ?, notify_webhook_url = ?, url_macos = ?, url_windows = ?, url_linux = ? WHERE id = 1')
          .bind(body.github_repo || 'Danaemisdan/AI-editor', body.github_branch || 'main', body.private_templates_url || '', body.app_version || '1.0.0', body.release_notes || '', body.notify_webhook_url || '', ru.macos || '', ru.windows || '', ru.linux || '').run();
        return jsonResp({ status: 'ok' });
      }
    }

    if (p === '/favicon.ico' || p === '/favicon.svg') return new Response(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="15" fill="#fafafa"/><path d="M29 19H18a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><path d="M51 19H40a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><polygon points="44,28.5 52,32 44,35.5" fill="#09090b"/></svg>`, { headers: { 'Content-Type': 'image/svg+xml' } });
    if (p === '/admin') return new Response(ADMIN_HTML, { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
    return new Response(LANDING_HTML, { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
  }
};

const LANDING_HTML = `<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/><title>CineCut Studio — AI Templates & App</title><link rel="icon" type="image/svg+xml" href="/favicon.svg" /><style>:root{--bg:#09090b;--s:#111114;--s2:#18181b;--b:#27272a;--t:#fafafa;--m:#a1a1aa}*{box-sizing:border-box;margin:0;padding:0}body{font-family:Inter,system-ui,sans-serif;background:var(--bg);color:var(--t);line-height:1.5;background-image:radial-gradient(rgba(255,255,255,0.04) 1px,transparent 1px);background-size:24px 24px}.c{max-width:1140px;margin:0 auto;padding:0 24px}.nav{height:64px;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid var(--b)}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:18px;margin-top:24px}@media(max-width:900px){.grid{grid-template-columns:1fr}}.card{background:var(--s);border:1px solid var(--b);border-radius:12px;padding:20px}.btn{display:inline-flex;align-items:center;justify-content:center;padding:9px 14px;border-radius:8px;border:1px solid var(--b);background:var(--s2);color:var(--t);font-weight:600;font-size:13px;cursor:pointer;text-decoration:none}.btn-p{background:var(--t);color:var(--bg);border-color:var(--t)}.sec{padding:48px 0;border-bottom:1px solid var(--b)}</style></head><body><header class="nav c"><strong style="display:flex;align-items:center;gap:10px;"><svg width="26" height="26" viewBox="0 0 64 64" style="border-radius:6px;"><rect width="64" height="64" rx="15" fill="#fafafa"/><path d="M29 19H18a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><path d="M51 19H40a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><polygon points="44,28.5 52,32 44,35.5" fill="#09090b"/></svg>CineCut Studio</strong><div style="display:flex;gap:10px;"><a class="btn" href="#tpl">Templates</a><a class="btn" href="#guide">Quick Start</a><a class="btn btn-p" href="#dl">Downloads</a></div></header><main class="c"><section class="sec"><h1 style="font-size:38px;line-height:1.15;margin-bottom:12px;">AI Movie Review &amp; Recap Templates</h1><p style="color:var(--m);max-width:600px;margin-bottom:20px;">Download the CineCut Desktop App, enter your certificate key, and start creating videos with offline CineCut 3B AI and automatic updates.</p><a class="btn btn-p" href="#dl">Download Desktop App</a> <a class="btn" href="#tpl">Browse Templates</a></section><section class="sec" id="tpl"><h2 style="font-size:22px;">Templates</h2><div class="grid" id="catGrid"></div></section><section class="sec" id="dl"><h2 style="font-size:22px;">Download Desktop App (macOS, Windows, Linux)</h2><div class="grid" id="dlGrid"></div></section><section class="sec" id="guide"><h2 style="font-size:22px;">Quick Start</h2><p style="color:var(--m);margin-top:8px;">1. Download CineCut Studio for your OS &rarr; 2. Open the app and enter your Name &amp; Certificate Key &rarr; 3. Start creating and unlock additional packs anytime in the in-app Template Store.</p></section></main><script>async function load(){const [c,r]=await Promise.all([fetch('/api/store/catalog').then(x=>x.json()),fetch('/api/store/releases').then(x=>x.json())]);document.getElementById('catGrid').innerHTML=(c.products||[]).map(p=>'<div class="card"><div style="color:var(--m);font-size:11px;font-weight:700">'+p.badge+'</div><h3 style="margin:6px 0">'+p.name+'</h3><p style="color:var(--m);font-size:13px;margin-bottom:12px">'+p.tagline+'</p><div style="font-size:20px;font-weight:700;margin-bottom:4px">N/A</div><div style="font-size:11.5px;color:var(--m);margin-bottom:12px">Pricing not decided yet</div><button class="btn btn-p" onclick="buy(\\''+p.id+'\\')">Get Certificate</button></div>').join('');document.getElementById('dlGrid').innerHTML=(r.releases||[]).map(x=>'<div class="card"><h4>'+x.label+'</h4><p style="color:var(--m);font-size:12.5px;margin:8px 0">'+x.requirements+'</p><a class="btn btn-p" href="'+x.download_url+'">Download App</a></div>').join('');}async function buy(id){const name=prompt('Your Name:');const email=prompt('Your Email:');if(!email)return;const res=await fetch('/api/store/checkout',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({product_ids:[id],buyer_name:name||'Creator',buyer_email:email})}).then(x=>x.json());if(res.order)alert('Your Certificate Key: '+res.order.license_key+'\\n10-Digit PIN: '+res.order.one_time_pin_10);}load();</script></body></html>`;

const ADMIN_HTML = `<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/><title>CineCut Admin</title><style>body{font-family:system-ui,sans-serif;background:#09090b;color:#fafafa;padding:24px;max-width:1100px;margin:0 auto}.card{background:#111114;border:1px solid #27272a;border-radius:10px;padding:18px;margin-bottom:16px}input{padding:9px;border-radius:6px;border:1px solid #27272a;background:#09090b;color:#fafafa;width:100%}button{padding:8px 14px;border-radius:6px;border:none;background:#fafafa;color:#09090b;font-weight:700;cursor:pointer}table{width:100%;border-collapse:collapse;font-size:12px}th,td{padding:8px;border-bottom:1px solid #27272a;text-align:left}</style></head><body><div id="gate" class="card" style="max-width:380px;margin:80px auto"><h2>Admin 10-Digit Code</h2><p style="color:#a1a1aa;font-size:12.5px;margin:8px 0">Rotates every single time it is used.</p><input id="cIn" maxlength="10" placeholder="10-digit code" style="margin-bottom:10px"/><button onclick="login()">Unlock</button></div><div id="dash" style="display:none"><div class="card"><h3>Next 10-Digit Code: <span id="nxt"></span></h3></div><div class="card"><h3>Generate Buyer Name &amp; License Key</h3><div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin:10px 0;"><input id="cName" placeholder="Buyer Name"/><input id="cMail" placeholder="Email (optional)"/><input id="cKey" placeholder="Custom Key (optional)"/></div><button onclick="mkAcc()">Generate License Key</button><div id="cOut" style="margin-top:8px;font-family:monospace;font-size:12px;color:#86efac;"></div></div><div class="card"><h3>Grant Templates to Existing User</h3><div style="display:grid;grid-template-columns:1fr 1fr auto;gap:8px;margin-top:8px;"><select id="gAcc" style="padding:9px;background:#09090b;color:#fafafa;border:1px solid #27272a;border-radius:6px;"></select><select id="gTpl" style="padding:9px;background:#09090b;color:#fafafa;border:1px solid #27272a;border-radius:6px;"><option value="tpl_movie_recap_telugu">Serious Movie Recap Studio</option><option value="tpl_movie_review_troll">Troll Movie Review Pro</option></select><button onclick="grantTpl()">Grant (+)</button></div></div><div class="card"><h3>New-Device Leak Alerts</h3><table><thead><tr><th>Type</th><th>User</th><th>Key</th><th>New Laptop / IP</th><th>Action</th></tr></thead><tbody id="alB"></tbody></table></div><div class="card"><h3>Accounts, Telemetry &amp; Filters</h3><div style="display:flex;gap:8px;margin:8px 0;"><input id="uQ" placeholder="Search name, key, IP..." oninput="renderAccs()"/><select id="uSt" onchange="renderAccs()" style="padding:9px;background:#09090b;color:#fafafa;border:1px solid #27272a;border-radius:6px;"><option value="all">All</option><option value="active">Active</option><option value="revoked">Revoked</option></select></div><table><thead><tr><th>User &amp; Issued</th><th>Key / PIN</th><th>Templates &amp; Usage</th><th>Devices &amp; IP</th></tr></thead><tbody id="acB"></tbody></table></div></div><script>let tok='',allAccs=[];async function login(){const r=await fetch('/api/admin/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({code:cIn.value})});if(!r.ok)return alert('Invalid code');const d=await r.json();tok=d.token;gate.style.display='none';dash.style.display='block';load();}async function mkAcc(){const r=await fetch('/api/admin/accounts',{method:'POST',headers:{'X-Admin-Token':tok,'Content-Type':'application/json'},body:JSON.stringify({name:cName.value.trim(),email:cMail.value.trim(),license_key:cKey.value.trim(),unlocked_templates:['tpl_movie_recap_telugu','tpl_movie_review_troll']})});const d=await r.json();if(!r.ok)return alert(d.detail||'Error');cOut.textContent='Issued -> Name: '+d.account.name+' | Key: '+d.account.license_key+' | PIN: '+d.account.one_time_pin_10;cName.value='';cMail.value='';cKey.value='';load();}async function grantTpl(){await fetch('/api/admin/account-templates',{method:'POST',headers:{'X-Admin-Token':tok,'Content-Type':'application/json'},body:JSON.stringify({account_id:gAcc.value,unlocked_templates:[gTpl.value],mode:'add'})});load();}function renderAccs(){const q=(uQ.value||'').toLowerCase(),st=uSt.value;const list=allAccs.filter(a=>(st==='all'||(st==='active'&&!a.revoked)||(st==='revoked'&&a.revoked))&&(!q||JSON.stringify(a).toLowerCase().includes(q)));acB.innerHTML=list.map(a=>'<tr><td>'+a.name+' ('+a.email+')<br>'+new Date((a.created_at||0)*1000).toLocaleDateString()+'</td><td>'+a.license_key+'<br>PIN: '+a.one_time_pin_10+'</td><td>'+a.unlocked_templates.join(', ')+'<br>Used: '+Math.floor((a.usage_seconds||0)/60)+'m | '+Number(a.render_count||0)+' renders</td><td>'+(a.devices||[]).map(x=>x.hostname+' ['+x.status+'] '+x.last_ip).join('<br>')+'</td></tr>').join('');}async function load(){const d=await fetch('/api/admin/dashboard',{headers:{'X-Admin-Token':tok}}).then(x=>x.json());nxt.textContent=d.admin_auth.current_code;allAccs=d.accounts||[];gAcc.innerHTML=allAccs.map(a=>'<option value="'+a.account_id+'">'+a.name+' ('+a.license_key+')</option>').join('');alB.innerHTML=(d.alerts||[]).map(a=>'<tr><td>'+a.type+'</td><td>'+a.account_name+'</td><td>'+a.license_key+'</td><td>'+a.new_hostname+' / '+a.new_ip+'</td><td>'+(a.resolved?'Logged':'<button onclick="act(\\''+a.account_id+'\\',\\''+a.new_fingerprint+'\\',\\'approve\\')">Approve</button>')+'</td></tr>').join('');renderAccs();}async function act(account_id,fingerprint,action){await fetch('/api/admin/device-action',{method:'POST',headers:{'X-Admin-Token':tok,'Content-Type':'application/json'},body:JSON.stringify({account_id,fingerprint,action})});load();}</script></body></html>`;
