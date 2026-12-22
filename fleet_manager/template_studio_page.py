"""
CineCut Studio — Monochrome 21st.dev Left-Sidebar Editor (`/studio`)
Features:
  1. Startup Splash Screen -> Customer Name & License Key Sign-In Gate
  2. Left Sidebar: Create Video | Template Store | Account | Settings | Sign Out
  3. Create Video: Step 1 (Select Template) -> Step 2 (Clips & Dynamic Options) -> Step 3 (Captions & Export)
"""


def get_template_studio_html() -> str:
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>CineCut Studio</title>
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='15' fill='%23fafafa'/%3E%3Cpath d='M29 19H18a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z' fill='%2309090b'/%3E%3Cpath d='M51 19H40a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z' fill='%2309090b'/%3E%3Cpolygon points='44,28.5 52,32 44,35.5' fill='%2309090b'/%3E%3C/svg%3E" />
  <link rel="shortcut icon" href="/favicon.ico" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet" />
  <style>
    :root {
      --bg: #070709;
      --surface: #0f0f13;
      --surface-2: #16161c;
      --border: rgba(255, 255, 255, 0.085);
      --border-hi: rgba(255, 255, 255, 0.22);
      --text: #fafafa;
      --muted: #a1a1aa;
      --dim: #71717a;
      --green: #22c55e;
      --red: #ef4444;
      --amber: #f59e0b;
      --font-sans: 'Plus Jakarta Sans', 'SF Pro Display', -apple-system, BlinkMacSystemFont, 'Inter', 'Segoe UI', sans-serif;
      --font-mono: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: var(--font-sans);
      background: var(--bg);
      color: var(--text);
      line-height: 1.48;
      background-image:
        radial-gradient(620px circle at 12% -10%, rgba(255,255,255,0.05), transparent 60%),
        radial-gradient(520px circle at 92% 108%, rgba(245,158,11,0.045), transparent 55%),
        radial-gradient(rgba(255, 255, 255, 0.045) 1px, transparent 1px);
      background-size: auto, auto, 24px 24px;
      -webkit-font-smoothing: antialiased;
      letter-spacing: -0.008em;
    }
    h1, h2, h3, .pane-title { letter-spacing: -0.025em; }
    code, pre, .mono { font-family: var(--font-mono); }
    a { color: inherit; text-decoration: none; }

    /* Minimalist Translucent Controls */
    .btn {
      display: inline-flex; align-items: center; justify-content: center; gap: 7px;
      padding: 8px 14px; border-radius: 9px; border: 1px solid var(--border);
      background: rgba(255, 255, 255, 0.04); color: var(--text); font-size: 12.5px; font-weight: 500;
      cursor: pointer; font-family: inherit; backdrop-filter: blur(10px);
      transition: 0.16s border-color, 0.16s background, 0.16s transform;
    }
    .btn:hover { border-color: var(--border-hi); background: rgba(255, 255, 255, 0.08); }
    .btn:active { transform: translateY(0.5px); }
    .btn-primary {
      background: var(--text); color: #09090b; border-color: var(--text); font-weight: 600;
      box-shadow: 0 4px 16px rgba(255,255,255,0.12);
    }
    .btn-primary:hover { background: #e4e4e7; border-color: #e4e4e7; }
    .btn-sm { padding: 6px 11px; font-size: 11.5px; border-radius: 7px; }

    /* Frosted Cinema Aperture Splash & Lock Screens */
    .gate-overlay {
      position: fixed; inset: 0; z-index: 100; background: #060608;
      background-image:
        radial-gradient(480px circle at 22% 18%, rgba(255,255,255,0.08), transparent 65%),
        radial-gradient(460px circle at 82% 82%, rgba(245,158,11,0.08), transparent 65%),
        radial-gradient(rgba(255,255,255,0.05) 1px, transparent 1px);
      background-size: auto, auto, 24px 24px;
      display: grid; place-items: center; padding: 24px;
    }
    .gate-card {
      position: relative;
      width: 100%; max-width: 430px;
      background: linear-gradient(160deg, rgba(28, 28, 34, 0.78), rgba(13, 13, 17, 0.90));
      border: 1px solid rgba(255, 255, 255, 0.14);
      border-radius: 20px; padding: 36px 32px;
      backdrop-filter: blur(28px) saturate(140%);
      -webkit-backdrop-filter: blur(28px) saturate(140%);
      box-shadow: 0 32px 90px rgba(0,0,0,0.82), inset 0 1px 0 rgba(255,255,255,0.16);
    }
    .splash-emblem-wrap {
      position: relative; width: 72px; height: 72px; margin: 0 auto 20px;
      display: grid; place-items: center;
    }
    .splash-ring { position: absolute; inset: 0; animation: spinSlow 14s linear infinite; }
    .splash-draw { stroke-dasharray: 210; stroke-dashoffset: 210; animation: drawStroke 1.2s cubic-bezier(0.22,1,0.36,1) forwards; }
    .splash-bar {
      width: 100%; height: 3px; border-radius: 999px;
      background: rgba(255,255,255,0.08); overflow: hidden; margin-top: 22px; position: relative;
    }
    .splash-fill {
      width: 44%; height: 100%; border-radius: 999px;
      background: linear-gradient(90deg, transparent, #fafafa, #fbbf24, transparent);
      animation: slide 1.2s cubic-bezier(0.45,0,0.55,1) infinite;
    }
    .splash-pills { display: flex; justify-content: center; gap: 7px; flex-wrap: wrap; margin-top: 16px; }
    .splash-pill {
      display: inline-flex; align-items: center; gap: 5px; padding: 3px 9px; border-radius: 999px;
      font-size: 10px; font-weight: 600; font-family: var(--font-mono); color: #d4d4d8;
      background: rgba(255,255,255,0.045); border: 1px solid rgba(255,255,255,0.1);
    }
    @keyframes slide { 0% { transform: translateX(-110%); } 100% { transform: translateX(250%); } }
    @keyframes spinSlow { to { transform: rotate(360deg); } }
    @keyframes drawStroke { to { stroke-dashoffset: 0; } }

    /* Minimalist Slim Left Sidebar */
    #studioShell { display: none; min-height: 100vh; }
    .app-layout { display: grid; grid-template-columns: 216px 1fr; min-height: 100vh; }
    .sidebar {
      background: rgba(12, 12, 16, 0.84);
      backdrop-filter: blur(20px);
      -webkit-backdrop-filter: blur(20px);
      border-right: 1px solid var(--border);
      padding: 18px 12px; display: flex; flex-direction: column; justify-content: space-between;
      position: sticky; top: 0; height: 100vh;
    }
    .brand { display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 14.5px; letter-spacing: -0.025em; padding: 2px 4px; }
    .side-nav { display: flex; flex-direction: column; gap: 3px; margin-top: 22px; }
    .side-btn {
      width: 100%; display: flex; align-items: center; gap: 10px;
      padding: 9px 11px; border-radius: 9px; border: 1px solid transparent;
      background: transparent; color: var(--muted); font-size: 13px; font-weight: 500;
      cursor: pointer; text-align: left; font-family: inherit;
      transition: 0.16s background, 0.16s color, 0.16s border-color;
    }
    .side-btn svg { width: 15px; height: 15px; flex-shrink: 0; opacity: 0.72; transition: 0.16s opacity; }
    .side-btn:hover { color: var(--text); background: rgba(255,255,255,0.045); }
    .side-btn:hover svg { opacity: 0.95; }
    .side-btn.active {
      color: var(--text);
      background: linear-gradient(180deg, rgba(255,255,255,0.09), rgba(255,255,255,0.04));
      border-color: rgba(255,255,255,0.14);
      font-weight: 600;
      box-shadow: inset 0 1px 0 rgba(255,255,255,0.08);
    }
    .side-btn.active svg { opacity: 1; }
    .side-badge {
      margin-left: auto; font-size: 9.5px; font-weight: 600; font-family: var(--font-mono);
      padding: 1px 6px; border-radius: 999px; background: rgba(245,158,11,0.14);
      border: 1px solid rgba(245,158,11,0.35); color: #fcd34d;
    }
    .side-foot { border-top: 1px solid var(--border); padding-top: 12px; display: flex; flex-direction: column; gap: 8px; }
    .app-main { padding: 26px 32px; min-width: 0; }
    .view-pane { display: none; max-width: 1280px; margin: 0 auto; }
    .view-pane.active { display: block; }
    .workspace {
      display: grid; grid-template-columns: 1.25fr 0.85fr; gap: 22px; align-items: start;
    }
    .store-grid, .folder-grid {
      display: grid; grid-template-columns: repeat(auto-fill, minmax(295px, 1fr)); gap: 22px; margin-top: 16px;
    }
    .lookbook-grid {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(295px, 1fr));
      gap: 28px; max-width: 1080px; margin-top: 26px;
    }

    /* 21st.dev @kedhareswer Overhead Frosted Folder Lookbook */
    .ff-folder {
      --mx: 50%; --my: 28%;
      position: relative;
      padding-top: 24px;
      cursor: pointer;
      transition: transform 0.36s cubic-bezier(0.22, 1, 0.36, 1);
      perspective: 960px;
      text-align: left;
      background: transparent;
      border: none;
      color: var(--text);
      font-family: inherit;
      width: 100%;
    }
    .ff-folder:hover { transform: translateY(-6px); }
    .ff-shell { position: relative; }
    .ff-back {
      position: relative;
      border-radius: 18px;
      background: linear-gradient(180deg, rgba(36, 36, 44, 0.85), rgba(18, 18, 22, 0.92));
      border: 1px solid rgba(255, 255, 255, 0.11);
      padding: 14px 12px 0;
      box-shadow: 0 24px 52px rgba(0, 0, 0, 0.56);
    }
    .ff-tab {
      position: absolute; top: -22px; left: 14px; z-index: 1;
      display: inline-flex; align-items: center; gap: 7px;
      height: 23px; padding: 0 13px;
      border-radius: 10px 10px 0 0;
      background: rgba(38, 38, 46, 0.92);
      border: 1px solid rgba(255, 255, 255, 0.13); border-bottom: none;
      font-size: 10px; font-weight: 600; font-family: var(--font-mono); letter-spacing: 0.06em;
      color: #d4d4d8;
    }
    .ff-clip {
      position: absolute; top: -11px; right: 22px; z-index: 6; width: 22px; height: 15px;
      border: 1.8px solid rgba(228, 228, 231, 0.45); border-bottom: none;
      border-radius: 9px 9px 0 0; pointer-events: none;
      box-shadow: 0 -2px 6px rgba(0,0,0,0.4);
      transition: transform 0.34s cubic-bezier(0.22, 1, 0.36, 1), opacity 0.25s;
    }
    .ff-folder:hover .ff-clip { transform: translateY(-3px); border-color: rgba(255,255,255,0.75); }
    .ff-pocket {
      position: relative; height: 92px; margin: 0 6px -44px; z-index: 2; pointer-events: none;
    }
    .ff-art {
      position: absolute; top: 8px; width: 46%; height: 86px;
      border-radius: 11px;
      border: 1px solid rgba(255,255,255,0.16);
      box-shadow: 0 10px 24px rgba(0,0,0,0.45);
      overflow: hidden;
      display: flex; align-items: center; justify-content: center;
      transition: transform 0.42s cubic-bezier(0.22, 1, 0.36, 1);
    }
    .ff-art-l { left: 6%; background: linear-gradient(145deg, #1e293b, #0f172a); transform: rotate(-5deg) translateY(6px); }
    .ff-art-c { left: 27%; z-index: 2; background: linear-gradient(145deg, #27272a, #18181b); transform: translateY(0px); }
    .ff-art-r { right: 6%; background: linear-gradient(145deg, #312e81, #1e1b4b); transform: rotate(5deg) translateY(6px); }
    .ff-folder:hover .ff-art-l { transform: rotate(-10deg) translate(-12px, -16px); }
    .ff-folder:hover .ff-art-c { transform: translateY(-22px) scale(1.03); }
    .ff-folder:hover .ff-art-r { transform: rotate(10deg) translate(12px, -16px); }
    .ff-front {
      position: relative; z-index: 4;
      border-radius: 16px;
      background: linear-gradient(160deg, rgba(255,255,255,0.115) 0%, rgba(24,24,30,0.82) 48%, rgba(11,11,15,0.92) 100%);
      border: 1px solid rgba(255, 255, 255, 0.17);
      backdrop-filter: blur(22px) saturate(145%);
      -webkit-backdrop-filter: blur(22px) saturate(145%);
      padding: 20px 19px 18px;
      box-shadow: 0 -6px 20px rgba(0,0,0,0.35), 0 18px 40px rgba(0,0,0,0.52), inset 0 1px 0 rgba(255,255,255,0.26);
      overflow: hidden;
      transition: border-color 0.2s, box-shadow 0.25s;
    }
    .ff-front::before {
      content: "";
      position: absolute; inset: 0; pointer-events: none;
      background: radial-gradient(300px circle at var(--mx) var(--my), rgba(255,255,255,0.16), transparent 58%);
      opacity: 0; transition: opacity 0.25s ease;
    }
    .ff-folder:hover .ff-front::before { opacity: 1; }
    .ff-folder:hover .ff-front, .ff-folder.active .ff-front {
      border-color: rgba(255, 255, 255, 0.36);
      box-shadow: 0 -8px 24px rgba(0,0,0,0.4), 0 22px 54px rgba(0,0,0,0.68), inset 0 1px 0 rgba(255,255,255,0.32);
    }
    .ff-title { font-size: 16px; font-weight: 700; letter-spacing: -0.025em; color: var(--text); }
    .ff-desc { font-size: 12.5px; color: var(--muted); margin-top: 6px; line-height: 1.48; min-height: 36px; }
    .ff-meta {
      margin-top: 14px; padding-top: 11px; border-top: 1px solid rgba(255,255,255,0.09);
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      font-size: 11px; color: #d4d4d8; font-family: var(--font-mono);
    }

    /* Qwen-SVG Style Pills & Stage */
    .qsvg-styles { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 9px; }
    .qsvg-style-card {
      padding: 11px 12px; border-radius: 10px; border: 1px solid var(--border);
      background: rgba(255,255,255,0.03); text-align: left; color: var(--text);
      cursor: pointer; font-family: inherit; transition: 0.16s border-color, 0.16s background;
    }
    .qsvg-style-card:hover { border-color: var(--border-hi); background: rgba(255,255,255,0.06); }
    .qsvg-style-card.active { border-color: #fafafa; background: rgba(255,255,255,0.1); }
    .qsvg-stage {
      width: 100%; min-height: 390px; max-height: 540px; border-radius: 14px;
      border: 1px solid var(--border-hi); background: #050507;
      display: flex; align-items: center; justify-content: center; overflow: hidden; padding: 12px;
    }
    .qsvg-stage svg { max-width: 100%; max-height: 500px; border-radius: 10px; box-shadow: 0 18px 48px rgba(0,0,0,0.65); }
    @media (max-width: 980px) {
      .app-layout { grid-template-columns: 1fr; }
      .sidebar { position: static; height: auto; border-right: none; border-bottom: 1px solid var(--border); }
      .side-nav { flex-direction: row; flex-wrap: wrap; margin-top: 12px; }
      .side-btn { width: auto; }
      .workspace { grid-template-columns: 1fr; }
    }

    .card {
      background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 22px;
    }
    .stepper { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-bottom: 22px; }
    .step-tab {
      text-align: left; padding: 12px 14px; border-radius: 9px; border: 1px solid var(--border);
      background: var(--bg); color: var(--muted); cursor: pointer; font-family: inherit;
      transition: 0.15s border-color, 0.15s background;
    }
    .step-tab.active {
      border-color: var(--text); background: var(--surface-2); color: var(--text);
    }
    .step-num { font-size: 10.5px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; color: var(--dim); margin-bottom: 2px; }
    .step-tab.active .step-num { color: var(--text); }
    .step-lbl { font-size: 13.5px; font-weight: 600; }

    .pane { display: none; }
    .pane.active { display: block; }
    .pane-title { font-size: 17px; font-weight: 600; letter-spacing: -0.015em; margin-bottom: 4px; }
    .pane-sub { font-size: 13px; color: var(--muted); margin-bottom: 18px; }

    /* Step 1 Template Cards */
    .tpl-cards { display: flex; flex-direction: column; gap: 10px; margin-bottom: 16px; }
    .tpl-item {
      border: 1px solid var(--border); border-radius: 10px; padding: 15px 16px; background: var(--bg);
      color: var(--text); cursor: pointer; text-align: left; font-family: inherit;
      transition: 0.15s border-color, 0.15s background;
    }
    .tpl-item:hover { border-color: var(--border-hi); }
    .tpl-item.active { border-color: var(--text); background: var(--surface-2); }
    .tpl-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 5px; }
    .tpl-name { font-size: 14.5px; font-weight: 600; }
    .badge {
      font-size: 11px; font-weight: 500; padding: 2px 8px; border-radius: 5px;
      background: var(--surface-2); border: 1px solid var(--border); color: var(--muted);
    }
    .explain-box {
      border: 1px solid var(--border); border-radius: 10px; padding: 15px 16px; background: var(--surface-2); margin-bottom: 6px;
    }

    /* Step 2 Drop & Controls */
    .dropzone {
      border: 1px dashed var(--border-hi); border-radius: 10px; padding: 18px;
      background: var(--bg); display: flex; align-items: center; justify-content: space-between; gap: 14px;
      margin-bottom: 14px; transition: 0.15s border-color, 0.15s background; cursor: pointer;
    }
    .dropzone.drag-active { border-color: var(--text); border-style: solid; background: var(--surface-2); }
    .perm-pill {
      display: inline-flex; align-items: center; gap: 6px; padding: 3px 9px; border-radius: 999px;
      font-size: 11px; font-weight: 600; border: 1px solid var(--border); background: var(--bg);
    }
    .perm-ok { color: var(--green); border-color: rgba(34, 197, 94, 0.4); }
    .perm-warn { color: var(--red); border-color: rgba(239, 68, 68, 0.45); }
    .clips-grid {
      display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 9px;
      max-height: 190px; overflow-y: auto; margin-bottom: 16px;
    }
    .clip-chip {
      position: relative;
      border: 1px solid var(--border); border-radius: 8px; padding: 10px 26px 10px 10px; background: var(--bg);
      color: var(--text); cursor: pointer; text-align: left; font-family: inherit;
    }
    .clip-chip.selected { border-color: var(--text); background: var(--surface-2); }
    .clip-del-btn {
      position: absolute; top: 5px; right: 5px; width: 18px; height: 18px; border-radius: 4px;
      border: none; background: transparent; color: var(--muted); font-size: 13px; line-height: 1;
      cursor: pointer; display: flex; align-items: center; justify-content: center;
    }
    .clip-del-btn:hover { background: rgba(239,68,68,0.2); color: #fca5a5; }
    .troll-cue-row {
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      padding: 6px 9px; border-radius: 6px; background: var(--bg); border: 1px solid var(--border);
      font-size: 11.5px; margin-top: 6px;
    }
    .clip-name { font-size: 12.5px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .clip-meta { font-size: 11px; color: var(--muted); margin-top: 2px; }

    .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
    .grid-3 { display: grid; grid-template-columns: 1.4fr 0.75fr 1.15fr; gap: 12px; }
    @media (max-width: 640px) { .grid-2, .grid-3 { grid-template-columns: 1fr; } }

    .field label { display: block; font-size: 12px; font-weight: 500; color: var(--muted); margin-bottom: 6px; }
    .input, select {
      width: 100%; padding: 9px 12px; border-radius: 8px; border: 1px solid var(--border);
      background: var(--bg); color: var(--text); font-size: 13px; font-family: inherit;
    }
    .input:focus, select:focus { outline: none; border-color: var(--text); }

    .mode-box {
      padding: 14px; border-radius: 10px; border: 1px solid var(--border); background: var(--surface-2); margin-top: 14px;
    }
    .script-beat-list {
      max-height: 220px; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; margin-top: 10px;
    }
    .script-beat-row {
      background: var(--bg); border: 1px solid var(--border); border-radius: 8px; padding: 9px 11px;
    }
    .script-beat-row.active-cue { border-color: #ffffff; background: #141418; }
    .script-beat-meta { font-size: 11px; color: var(--muted); display: flex; justify-content: space-between; margin-bottom: 5px; font-family: monospace; }
    .dub-stage {
      background: #050507; border: 1px solid var(--border-hi); border-radius: 10px; padding: 12px; margin-top: 12px;
    }
    .dub-video-wrap { position: relative; background: #000; border-radius: 8px; overflow: hidden; }
    .dub-video-wrap video { width: 100%; max-height: 250px; display: block; object-fit: contain; background: #000; }
    .dub-teleprompter {
      margin-top: 10px; padding: 12px 14px; border-radius: 8px; background: #0e0e12; border: 1px solid #3f3f46; text-align: center;
    }
    .dub-teleprompter-txt { font-size: 15px; font-weight: 600; color: #fff; line-height: 1.45; }
    .dub-take-row {
      display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 12px;
      padding: 7px 10px; border: 1px solid var(--border); border-radius: 7px; background: var(--bg);
    }
    .pane-footer {
      display: flex; justify-content: space-between; align-items: center; gap: 10px;
      margin-top: 20px; padding-top: 16px; border-top: 1px solid var(--border);
    }

    /* Right Column Stage */
    .stage-box {
      border: 1px solid var(--border); border-radius: 10px; background: #050507;
      min-height: 410px; display: flex; align-items: center; justify-content: center;
      overflow: hidden; margin-top: 14px; padding: 14px; position: relative;
    }
    .preview-canvas {
      position: relative; width: 100%; max-height: 410px; background: #101014;
      border: 1px solid #27272a; border-radius: 8px; overflow: hidden;
      display: flex; align-items: center; justify-content: center;
    }
    .preview-canvas.ratio-9-16 { aspect-ratio: 9 / 16; max-width: 232px; }
    .preview-canvas.ratio-1-1 { aspect-ratio: 1 / 1; max-width: 320px; }
    .preview-canvas.ratio-16-9 { aspect-ratio: 16 / 9; max-width: 100%; }
    .preview-canvas img {
      position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; display: none;
    }
    .live-cap-layer {
      position: absolute; inset: 0; display: flex; justify-content: center; padding: 10% 10px;
      pointer-events: none; z-index: 2; text-align: center;
    }
    .live-cap-pill {
      display: inline-block; max-width: 92%; line-height: 1.32; word-break: break-word;
      transition: all 0.08s ease;
    }
    .progress-wrap { display: none; margin-top: 14px; padding: 12px; border-radius: 8px; background: var(--bg); border: 1px solid var(--border); }
    .bar-bg { width: 100%; height: 5px; border-radius: 99px; background: var(--surface-2); overflow: hidden; margin-top: 8px; }
    .bar-fg { width: 0%; height: 100%; background: var(--text); transition: width 0.25s; }
    .vid-ctrl-row { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
    .out-card {
      margin-top: 14px; padding: 12px; border-radius: 9px; background: var(--bg); border: 1px solid var(--border);
    }
    .out-card video { width: 100%; max-height: 300px; border-radius: 6px; margin: 8px 0; background: #000; }

    .toast {
      position: fixed; right: 20px; bottom: 20px; background: var(--surface-2); border: 1px solid var(--border-hi);
      padding: 10px 14px; border-radius: 8px; font-size: 13px; display: none; z-index: 150;
    }
  </style>
</head>
<body>
  <!-- STAGE 0A: FROSTED ANIMATED APERTURE SPLASH SCREEN -->
  <div class="gate-overlay" id="splashOverlay">
    <div class="gate-card" style="text-align:center;">
      <div class="splash-emblem-wrap">
        <svg class="splash-ring" width="72" height="72" viewBox="0 0 74 74" fill="none">
          <circle cx="37" cy="37" r="34" stroke="rgba(255,255,255,0.12)" stroke-width="1" stroke-dasharray="4 6"/>
          <circle class="splash-draw" cx="37" cy="37" r="32" stroke="#fafafa" stroke-width="1.5" stroke-linecap="round"/>
        </svg>
        <svg width="44" height="44" viewBox="0 0 64 64" style="border-radius:11px; box-shadow:0 8px 24px rgba(0,0,0,0.45);"><rect width="64" height="64" rx="15" fill="#fafafa"/><path d="M29 19H18a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><path d="M51 19H40a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><polygon points="44,28.5 52,32 44,35.5" fill="#09090b"/></svg>
      </div>
      <h1 style="font-size:22px; font-weight:700; letter-spacing:-0.03em; margin-bottom:6px;">CineCut Studio</h1>
      <p style="font-size:13px; color:var(--muted);">Initializing Cinema Intelligence &amp; Qwen-SVG Workspace...</p>
      <div class="splash-pills">
        <span class="splash-pill">1.5B HARNESS</span>
        <span class="splash-pill">QWEN-SVG</span>
        <span class="splash-pill">OFFLINE ENGINE</span>
      </div>
      <div class="splash-bar"><div class="splash-fill"></div></div>
    </div>
  </div>

  <!-- STAGE 0B: LICENSE KEY SIGN-IN GATE -->
  <div class="gate-overlay" id="authGate" style="display:none;">
    <form class="gate-card" onsubmit="event.preventDefault(); submitGateLogin();">
      <div style="display:flex; align-items:center; gap:10px; margin-bottom:18px;">
        <svg width="30" height="30" viewBox="0 0 64 64" style="border-radius:7px;flex-shrink:0;"><rect width="64" height="64" rx="15" fill="#fafafa"/><path d="M29 19H18a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><path d="M51 19H40a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><polygon points="44,28.5 52,32 44,35.5" fill="#09090b"/></svg>
        <div>
          <div style="font-size:15px; font-weight:600;">Sign in to CineCut Studio</div>
          <div style="font-size:12px; color:var(--muted);">Enter your Name &amp; License Key</div>
        </div>
      </div>
      <div class="field" style="margin-bottom:12px;">
        <label for="gateName">Your Name</label>
        <input id="gateName" class="input" type="text" placeholder="Enter your full name" autocomplete="name" />
      </div>
      <div class="field" style="margin-bottom:16px;">
        <label for="gateKey">License Key (<code>CCUT-...</code>) or 10-Digit PIN</label>
        <input id="gateKey" class="input" type="text" placeholder="CCUT-XXXX-XXXX-XXXX or 10-digit PIN" style="font-family:monospace;" autocomplete="off" />
      </div>
      <button id="gateSubmitBtn" type="submit" class="btn btn-primary" style="width:100%;">Continue to Studio</button>
      <div id="gateErr" style="margin-top:12px; font-size:12.5px; color:var(--red);"></div>
      <div style="margin-top:16px; padding-top:14px; border-top:1px solid var(--border); display:flex; justify-content:space-between; align-items:center; font-size:12px; color:var(--muted);">
        <span>Need a license key?</span>
        <a href="https://ai-editor-rouge.vercel.app" target="_blank" style="text-decoration:underline;">CineCut Website</a>
      </div>
    </form>
  </div>

  <!-- MANDATORY UPDATE OVERLAY -->
  <div id="mandatoryUpdateModal" style="display:none; position:fixed; inset:0; z-index:9999; background:rgba(9,9,11,0.9); backdrop-filter:blur(10px); place-items:center; padding:24px;">
    <div style="width:100%; max-width:440px; border:1px solid var(--border-hi); border-radius:14px; background:var(--surface); padding:28px; box-shadow:0 28px 80px rgba(0,0,0,0.72);">
      <div style="display:flex; align-items:center; gap:12px; margin-bottom:14px;">
        <svg width="32" height="32" viewBox="0 0 64 64" style="border-radius:7px;flex-shrink:0;"><rect width="64" height="64" rx="15" fill="#fafafa"/><path d="M29 19H18a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><path d="M51 19H40a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><polygon points="44,28.5 52,32 44,35.5" fill="#09090b"/></svg>
        <div>
          <h2 style="font-size:17px; font-weight:600;">Update Required</h2>
          <p id="updateModalMeta" style="font-size:12px; color:var(--muted);">A mandatory CineCut Studio update is ready.</p>
        </div>
      </div>
      <p style="font-size:13px; color:var(--muted); line-height:1.5; margin-bottom:18px;">
        A new update has been published. Please restart CineCut Studio to install the latest engine and templates before continuing.
      </p>
      <button id="mandatoryUpdateBtn" type="button" class="btn btn-primary" style="width:100%;" onclick="applyMandatoryRestartUpdate()">Restart to Update</button>
      <div id="updateModalStatus" style="margin-top:10px; font-size:12px; color:var(--muted); text-align:center;"></div>
    </div>
  </div>

  <!-- STUDIO SHELL (REVEALED AFTER LICENSE ACTIVATION) -->
  <div id="studioShell">
    <div class="app-layout">
      <aside class="sidebar">
        <div>
          <div class="brand">
            <svg width="30" height="30" viewBox="0 0 64 64" style="border-radius:7px;flex-shrink:0;"><rect width="64" height="64" rx="15" fill="#fafafa"/><path d="M29 19H18a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><path d="M51 19H40a5 5 0 0 0-5 5v16a5 5 0 0 0 5 5h11v-7h-9V26h9v-7z" fill="#09090b"/><polygon points="44,28.5 52,32 44,35.5" fill="#09090b"/></svg>
            <div>
              <div style="font-size:14.5px; font-weight:600; line-height:1.15;">CineCut Studio</div>
              <div style="font-size:11px; color:var(--dim);">CineCut Lite AI</div>
            </div>
          </div>

          <nav class="side-nav" aria-label="Studio Navigation">
            <button type="button" class="side-btn active" id="navCreate" onclick="goView('create')">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polygon points="5 3 19 12 5 21 5 3"/></svg>
              <span>Templates</span>
            </button>
            <button type="button" class="side-btn" id="navSaved" onclick="goView('saved')">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>
              <span>Projects</span>
            </button>
            <button type="button" class="side-btn" id="navStore" onclick="goView('store')">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="3"/><path d="M3 10h18"/></svg>
              <span>Store</span>
            </button>
            <button type="button" class="side-btn" id="navAccount" onclick="goView('account')">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="4"/><path d="M4 20c1.8-3.5 5-5 8-5s6.2 1.5 8 5"/></svg>
              <span>Account</span>
            </button>
            <button type="button" class="side-btn" id="navSettings" onclick="goView('settings')">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.77 1.02 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z"/></svg>
              <span>Settings</span>
            </button>
          </nav>
        </div>

        <div class="side-foot">
          <div style="padding:8px 10px; border-radius:8px; background:var(--bg); border:1px solid var(--border);">
            <div style="font-size:10.5px; text-transform:uppercase; letter-spacing:0.06em; color:var(--dim);">Active Account</div>
            <div id="licOwnerBadge" style="font-size:12.5px; font-weight:600; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; margin-top:2px;">Creator</div>
          </div>
          <button type="button" class="btn btn-sm" style="width:100%;" onclick="logoutStudio()">Sign Out</button>
        </div>
      </aside>

      <div class="app-main">
        <!-- VIEW 1: MAIN TEMPLATES LOOKBOOK -> OPENS TEMPLATE WORKBENCH ON CLICK -->
        <div class="view-pane active" id="viewCreate">
          <!-- LANDING: 21st.dev FROSTED FOLDER LOOKBOOK -->
          <div id="templatesLookbookPane">
            <div style="max-width:1080px;">
              <h1 style="font-size:28px; font-weight:700; letter-spacing:-0.03em;">Templates</h1>
              <p style="font-size:13.5px; color:var(--muted); margin-top:4px;">Select a frosted folder below to open its full studio workbench and live preview.</p>
              <div class="lookbook-grid" id="tplCardsBox"></div>
            </div>
          </div>

          <!-- ACTIVE TEMPLATE STUDIO WORKBENCH (SHOWN WHEN USER CLICKS A FOLDER) -->
          <div id="templateStudioWorkbench" style="display:none;">
            <div style="display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; margin-bottom:16px;">
              <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
                <button type="button" class="btn btn-sm" onclick="backToTemplatesLookbook()">&larr; All Templates</button>
                <span class="badge mono" id="wbTemplateBadge">STUDIO</span>
                <strong id="wbTemplateTitle" style="font-size:15.5px; letter-spacing:-0.02em;">Workflow Studio</strong>
              </div>
              <span id="tplExplainText" style="font-size:12px; color:var(--muted); max-width:520px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;"></span>
            </div>

            <main class="workspace">
      <!-- LEFT: STUDIO WORKBENCH CONTROLS -->
      <section class="card">
        <div class="stepper" id="wbStepper" style="grid-template-columns: repeat(2, 1fr);">
          <button class="step-tab active" id="tab2" onclick="goStep(2)">
            <div class="step-num">Step 1</div>
            <div class="step-lbl" id="tab2Lbl">Clips &amp; Studio Config</div>
          </button>
          <button class="step-tab" id="tab3" onclick="goStep(3)">
            <div class="step-num">Step 2</div>
            <div class="step-lbl" id="tab3Lbl">Captions &amp; Export</div>
          </button>
        </div>

        <!-- CONFIG PANE (ADAPTS TO SELECTED FOLDER TEMPLATE) -->
        <div class="pane active" id="pane2">
          <div class="pane-title" id="step2Heading">Configure Clips &amp; Template Inputs</div>
          <div class="pane-sub" id="step2Sub">Upload your clips or provide a link matching this template.</div>

          <div id="step2PermBanner" style="display:none; padding:12px 14px; border-radius:10px; border:1px solid var(--border-hi); background:var(--surface-2); margin-bottom:14px; align-items:center; justify-content:space-between; gap:12px;">
            <div>
              <div style="font-size:12.5px; font-weight:600;">Local Folder Access Needed</div>
              <div id="step2PermDesc" style="font-size:12px; color:var(--muted);">Allow folder access so CineCut Studio can read your video files cleanly.</div>
            </div>
            <button type="button" class="btn btn-primary btn-sm" onclick="requestAllPermissions()">Grant Access</button>
          </div>

          <div id="recapSourceWrap">
            <div class="dropzone" id="dropzone" onclick="if(event.target.tagName!=='BUTTON') document.getElementById('fileInput').click()">
              <div>
                <strong style="font-size:13.5px;" id="uploadTitle">Drag &amp; Drop Clips or Upload from PC</strong>
                <div style="font-size:12px; color:var(--muted);" id="uploadSub">MP4, MKV, MOV, WEBM, MP3, WAV</div>
              </div>
              <input id="fileInput" type="file" accept="video/*,audio/*,.mkv,.mov,.mp4,.webm,.avi" multiple style="display:none;" onchange="uploadClips(this.files)" />
              <button type="button" class="btn" onclick="document.getElementById('fileInput').click()">Choose Files</button>
            </div>

            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
              <span style="font-size:12px; font-weight:500; color:var(--muted);" id="selCountLabel">0 clip(s) selected</span>
              <button type="button" class="btn btn-sm" onclick="clearSelectedClips()">Clear</button>
            </div>
            <div class="clips-grid" id="clipsGrid" style="display:none;"></div>

            <div style="padding:12px 14px; border-radius:10px; border:1px solid var(--border); background:var(--bg); margin-bottom:14px;">
              <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:8px; flex-wrap:wrap;">
                <label for="sourceLinkInput" id="sourceLinkLabel" style="margin:0; font-size:12px; font-weight:600; color:var(--text);">
                  Or Paste Video Link(s) (YouTube / Public Drive / Direct URL)
                </label>
                <span style="font-size:11px; color:var(--dim);">Auto-downloads via Chrome/Local on Render &bull; Private Drive rejected</span>
              </div>
              <textarea id="sourceLinkInput" class="input" rows="2" oninput="updatePastedLinksHint()" placeholder="https://www.youtube.com/watch?v=... or https://drive.google.com/file/d/... (no extra Import click needed)"></textarea>
              <div style="display:flex; gap:8px; flex-wrap:wrap; margin-top:9px; align-items:center;">
                <button type="button" class="btn btn-sm" onclick="pasteLinksFromClipboard()">Paste</button>
                <button type="button" class="btn btn-sm" onclick="downloadPublicDriveInBrowser()">Browser Drive</button>
                <button type="button" class="btn btn-sm" onclick="importLinksToClips()" title="Optional: pre-download into saved clips list right now">Pre-cache to Clips</button>
                <span id="linkImportStatus" style="font-size:12px; color:var(--muted);"></span>
              </div>
            </div>
          </div>

          <!-- DEDICATED 2-CLIP DUAL DECK FOR TROLL MOVIE REVIEW -->
          <div id="trollDualDeck" class="grid-2" style="display:none; gap:12px; margin-bottom:14px;">
            <div style="padding:12px 14px; border-radius:10px; border:1px solid var(--border); background:var(--bg);">
              <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:6px;">
                <strong style="font-size:13px;">Clip 1: Announcer / Reviewer Clip</strong>
                <span class="badge" id="trollAnnouncerStatusBadge">Facecam / Voice</span>
              </div>
              <div style="font-size:11.5px; color:var(--muted); margin-bottom:10px;">Your talking review clip (auto background cutout) — or pick AI/Natural Voice below.</div>
              <input id="trollAnnouncerFileInput" type="file" accept="video/*,audio/*,.mkv,.mov,.mp4,.webm,.avi" style="display:none;" onchange="uploadTrollSlotClip('announcer', this.files)" />
              <div style="display:flex; gap:6px; margin-bottom:8px;">
                <button type="button" class="btn btn-sm" onclick="document.getElementById('trollAnnouncerFileInput').click()">Upload Announcer</button>
                <select id="trollAnnouncerClipSel" onchange="refreshStep2Gate(false); scheduleAutoPreview(true)" style="flex:1; min-width:110px;">
                  <option value="">None / Use Link or AI Voice</option>
                </select>
                <button type="button" class="btn btn-sm" onclick="clearTrollSlot('announcer')">&times;</button>
              </div>
              <div style="display:flex; gap:6px; align-items:center;">
                <input id="trollAnnouncerUrlInput" class="input" type="text" oninput="refreshStep2Gate(false)" placeholder="Or paste Announcer YouTube / Drive URL..." style="flex:1; font-size:12px; padding:7px 9px;" />
                <button type="button" class="btn btn-sm" onclick="pasteIntoField('trollAnnouncerUrlInput')">Paste</button>
              </div>
            </div>

            <div style="padding:12px 14px; border-radius:10px; border:1px solid var(--border); background:var(--bg);">
              <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:6px;">
                <strong style="font-size:13px;">Clip 2: Movie / Trailer Clip</strong>
                <span class="badge">Cutaway Footage</span>
              </div>
              <div style="font-size:11.5px; color:var(--muted); margin-bottom:10px;">Movie or trailer footage cut behind your review &amp; meme drops. Leave blank to auto-find online.</div>
              <input id="trollMovieFileInput" type="file" accept="video/*,.mkv,.mov,.mp4,.webm,.avi" style="display:none;" onchange="uploadTrollSlotClip('movie', this.files)" />
              <div style="display:flex; gap:6px; margin-bottom:8px;">
                <button type="button" class="btn btn-sm" onclick="document.getElementById('trollMovieFileInput').click()">Upload Movie Clip</button>
                <select id="trollMovieClipSel" onchange="refreshStep2Gate(false); scheduleAutoPreview(true)" style="flex:1; min-width:110px;">
                  <option value="">Auto-search Trailer (or choose clip)</option>
                </select>
                <button type="button" class="btn btn-sm" onclick="clearTrollSlot('movie')">&times;</button>
              </div>
              <div style="display:flex; gap:6px; align-items:center;">
                <input id="trailerLinkInput" class="input" type="text" oninput="refreshStep2Gate(false)" placeholder="Or paste Movie / Trailer YouTube URL..." style="flex:1; font-size:12px; padding:7px 9px;" />
                <button type="button" class="btn btn-sm" onclick="pasteIntoField('trailerLinkInput')">Paste</button>
              </div>
            </div>
          </div>

          <div class="grid-3" id="commonMovieMetaRow" style="margin-bottom:14px;">
            <div class="field">
              <label for="movieTitleInput">Movie Name</label>
              <input id="movieTitleInput" class="input" type="text" placeholder="e.g. Hope, Kalki 2898 AD" />
            </div>
            <div class="field">
              <label for="movieYearInput">Release Year</label>
              <input id="movieYearInput" class="input" type="text" inputmode="numeric" maxlength="4" placeholder="e.g. 2026" />
            </div>
            <div class="field">
              <label for="movieIndustryInput">Industry / Origin</label>
              <input id="movieIndustryInput" class="input" type="text" list="industryPresets" placeholder="e.g. South Korea, Tollywood" />
              <datalist id="industryPresets">
                <option value="Tollywood (Telugu)"></option>
                <option value="Bollywood (Hindi)"></option>
                <option value="Kollywood (Tamil)"></option>
                <option value="Korean / South Korea"></option>
                <option value="Hollywood (English)"></option>
                <option value="Mollywood (Malayalam)"></option>
                <option value="Sandalwood (Kannada)"></option>
              </datalist>
            </div>
          </div>

          <!-- DYNAMIC PANEL A: MOVIE RECAP OPTIONS -->
          <div class="mode-box" id="recapOptionsPanel" style="display:none;">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:12px; flex-wrap:wrap;">
              <div style="font-size:12.5px; font-weight:600;">Movie Recap Options &amp; Script Workflow</div>
              <span class="badge" id="scriptLockBadge">Script Not Generated</span>
            </div>

            <!-- Step 2A: Script Language + Generate Script Before Step 3 -->
            <div style="padding:12px; border:1px solid var(--border); border-radius:8px; background:var(--bg); margin-bottom:12px;">
              <div style="display:flex; justify-content:space-between; align-items:flex-end; gap:10px; flex-wrap:wrap;">
                <div class="field" style="min-width:140px; flex:1;">
                  <label for="recapScriptLang">Script &amp; Voice Language</label>
                  <select id="recapScriptLang" onchange="syncRecapScriptLang(this.value)">
                    <option value="te">Telugu (తెలుగు)</option>
                    <option value="hi">Hindi (हिन्दी)</option>
                    <option value="ta">Tamil (தமிழ்)</option>
                    <option value="ml">Malayalam (മലയാളം)</option>
                    <option value="kn">Kannada (ಕನ್ನಡ)</option>
                    <option value="en">English</option>
                  </select>
                </div>
                <div class="field" style="min-width:170px; flex:1.1;">
                  <label for="recapLangMix" id="recapLangMixLabel">Language Words Style</label>
                  <select id="recapLangMix" onchange="syncRecapLangMix(this.value)">
                    <option value="natural_mix">Natural Mix (Native + English Words)</option>
                    <option value="tinglish">Complete Tinglish / Hinglish (Romanized)</option>
                    <option value="pure_native">Pure Native Script (No English Words)</option>
                  </select>
                </div>
                <div class="field" style="min-width:175px; flex:1.15;">
                  <label for="recapScriptTone">Script Virality &amp; Frame Style</label>
                  <select id="recapScriptTone">
                    <option value="viral_hook">High-Retention Viral Hook (Suspense)</option>
                    <option value="serious_story">Serious Chronological Storyteller</option>
                    <option value="fast_thriller">Fast Action &amp; Twist Breakdown</option>
                  </select>
                </div>
                <div class="field" style="min-width:155px; flex:0.95;">
                  <label for="recapDurationVal">Target Script &amp; Video Length</label>
                  <div style="display:flex; gap:6px;">
                    <input id="recapDurationVal" class="input" type="number" min="1" step="any" value="4" style="width:66px; padding:7px 8px;" oninput="syncDurationInputs('step2')" onchange="syncDurationInputs('step2')" />
                    <select id="recapDurationUnit" style="flex:1; padding:7px 8px;" onchange="syncDurationInputs('step2')">
                      <option value="seconds">Sec</option>
                      <option value="minutes" selected>Minutes</option>
                      <option value="hours">Hours</option>
                    </select>
                  </div>
                </div>
                <div style="display:flex; gap:7px; flex-wrap:wrap; align-items:center;">
                  <button type="button" class="btn btn-primary btn-sm" id="btnGenerateScript" onclick="generateStep2Script(false)">Generate AI Script</button>
                  <button type="button" class="btn btn-sm" id="btnOpenMovieIntel" onclick="openMovieIntelModal()" title="Inspect shots, characters, dual timeline &amp; evidence provenance">Movie Intelligence</button>
                  <button type="button" class="btn btn-sm" onclick="openQwenSvgFromStep2()" title="Generate animated Qwen-SVG cover or title card for this movie">AI Cover (Qwen-SVG)</button>
                  <button type="button" class="btn btn-sm" id="btnDownloadScript" onclick="downloadGeneratedScript('txt')">Download Script (.txt)</button>
                  <button type="button" class="btn btn-sm" id="btnDownloadSrt" onclick="downloadGeneratedScript('srt')">Download .SRT</button>
                  <button type="button" class="btn btn-sm" id="btnSaveScriptAs" onclick="downloadGeneratedScript('txt', true)" title="Choose exact save folder">Save As...</button>
                  <button type="button" class="btn btn-sm" id="btnCopyScript" onclick="copyGeneratedScript()" title="Copy full script text">Copy</button>
                </div>
              </div>
              <div id="scriptGenStatusWrap" style="display:none; margin-top:10px;">
                <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; font-size:11.5px; margin-bottom:4px;">
                  <span id="scriptGenMsg" style="color:var(--muted);">Analyzing movie &amp; writing timed script...</span>
                  <div style="display:flex; align-items:center; gap:8px;">
                    <span id="scriptGenPct" style="font-weight:600;">0%</span>
                    <button type="button" class="btn btn-sm" id="btnCancelScript" onclick="cancelActiveScriptJob()" style="padding:2px 8px; font-size:10.5px;">Stop</button>
                  </div>
                </div>
                <div class="bar"><div id="scriptGenBar" style="width:0%;"></div></div>
              </div>
              <div id="generatedScriptBox" style="display:none; margin-top:10px;">
                <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; margin-bottom:6px;">
                  <div id="scriptReadyMeta" style="font-size:11.5px; color:var(--green);">Script Ready — Edit any scene line below, download (.txt / .srt), export Teleprompter Captions Only, or Dub Live!</div>
                  <button type="button" class="btn btn-sm" onclick="downloadGeneratedScript('txt', true)" title="Choose exact save folder">Save As...</button>
                </div>
                <div id="scriptExportStatus" style="display:none; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; padding:7px 10px; border-radius:7px; border:1px solid rgba(34,197,94,0.45); background:rgba(34,197,94,0.08); margin-bottom:8px; font-size:11.5px;">
                  <span id="scriptExportPathTxt" style="color:var(--green); word-break:break-all;"></span>
                  <button type="button" class="btn btn-sm" onclick="revealExportedScript()">Show in Folder</button>
                </div>
                <div class="script-beat-list" id="scriptBeatList"></div>
              </div>
            </div>

            <div class="grid-2">
              <div class="field">
                <label for="recapNarratorMode">Voiceover / Narration Method</label>
                <select id="recapNarratorMode" onchange="onNarratorModeChanged()">
                  <option value="natural">Real Human / Natural Voices (6 Profiles)</option>
                  <option value="ai_voiceover">AI Generated Voices (6 Crisp Studio Voices)</option>
                  <option value="teleprompter_captions" disabled>Teleprompter Captions Only (No AI Voice — Generate Script First)</option>
                  <option value="uploaded_announcer" disabled>Manual Narration Upload (Generate Script First)</option>
                  <option value="live_dubbing" disabled>Live Teleprompter Dubbing Studio (Generate Script First)</option>
                </select>
              </div>
              <div class="field" id="recapVoiceSelectWrap">
                <label for="recapVoiceId">Select Voice Profile (Preview &amp; Pick)</label>
                <div style="display:flex; gap:6px; align-items:center;">
                  <select id="recapVoiceId" style="flex:1;"></select>
                  <button type="button" class="btn btn-sm" id="btnPreviewVoice" onclick="previewSelectedVoice()" title="Listen to sample">Play Sample</button>
                </div>
                <audio id="voiceSampleAudio" controls style="display:none; width:100%; height:30px; margin-top:6px;"></audio>
              </div>
              <div class="field">
                <label for="recapPartMode">Story Scope &amp; Ending</label>
                <select id="recapPartMode">
                  <option value="part1_cliffhanger">Part 1 + Cliffhanger CTA</option>
                  <option value="full_movie">Full Single-Part Recap</option>
                </select>
              </div>
              <div class="field">
                <label for="recapOcrTitle">Title Card Finder</label>
                <select id="recapOcrTitle">
                  <option value="on">Auto Title Card OCR</option>
                  <option value="off">Skip Title Card Match</option>
                </select>
              </div>
              <div class="field">
                <label for="recapReframeMode">Camera Subject Tracking</label>
                <select id="recapReframeMode">
                  <option value="dynamic">Dynamic Subject Pan</option>
                  <option value="center">Center Crop</option>
                </select>
              </div>
            </div>

            <div id="recapAnnouncerBox" style="display:none; margin-top:12px; padding-top:12px; border-top:1px solid var(--border);">
              <div style="font-size:12px; font-weight:600; margin-bottom:8px;">Manual Narration Audio / Announcer Video (Matches Generated Script &amp; Movie)</div>
              <div class="grid-2">
                <div class="field">
                  <label for="recapAnnouncerClip">Recorded Narration / Audio File</label>
                  <select id="recapAnnouncerClip">
                    <option value="">Auto-detect (2nd clip, merged dub, or audio file)</option>
                  </select>
                </div>
                <div class="field">
                  <label for="recapAnnouncerUrl">Or Narration Link (Drive / YouTube / URL)</label>
                  <input id="recapAnnouncerUrl" class="input" type="text" placeholder="Optional public Drive or YouTube link..." />
                </div>
              </div>
            </div>

            <!-- LIVE TELEPROMPTER DUBBING STUDIO -->
            <div id="liveDubbingBox" class="dub-stage" style="display:none;">
              <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:8px; flex-wrap:wrap;">
                <div style="font-size:12.5px; font-weight:600; color:#fff;">Live Teleprompter Dubbing Studio (Muted Movie + Synced Captions)</div>
                <span class="badge" id="dubRecBadge">Idle — Ready</span>
              </div>
              <div class="dub-video-wrap">
                <video id="dubVideoPlayer" muted playsinline controls ontimeupdate="syncDubTeleprompter()"></video>
              </div>
              <div class="dub-teleprompter">
                <div style="font-size:11px; color:var(--muted); margin-bottom:4px;" id="dubTeleprompterMeta">Press Play &amp; Record Take to dub while reading each highlighted scene line</div>
                <div class="dub-teleprompter-txt" id="dubTeleprompterText">Generate script first to load teleprompter lines.</div>
              </div>
              <div style="display:flex; gap:8px; flex-wrap:wrap; margin-top:10px; align-items:center;">
                <button type="button" class="btn btn-primary btn-sm" id="btnDubPlayRec" onclick="toggleDubPlayRecord()">Play &amp; Record Take</button>
                <button type="button" class="btn btn-sm" id="btnDubPausePlayOnly" onclick="toggleDubVideoOnly()">Play / Pause Video Only</button>
                <button type="button" class="btn btn-sm" onclick="jumpDubScene(-1)">&laquo; Prev Scene</button>
                <button type="button" class="btn btn-sm" onclick="jumpDubScene(1)">Next Scene &raquo;</button>
                <button type="button" class="btn btn-sm" id="btnDubMerge" onclick="mergeLiveDubbingTakes()" style="margin-left:auto; border-color:var(--green); color:var(--green);">Merge All Clips &amp; Attach</button>
              </div>
              <div id="dubTakesList" style="display:flex; flex-direction:column; gap:6px; margin-top:10px;"></div>
              <div id="dubMergedBox" style="display:none; margin-top:10px; padding:9px; border:1px solid rgba(34,197,94,0.45); border-radius:8px; background:#09090b;">
                <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:6px; flex-wrap:wrap;">
                  <div style="font-size:12px; font-weight:600; color:var(--green);" id="dubMergedLabel">Merged dubbing track ready!</div>
                  <div style="display:flex; gap:6px; flex-wrap:wrap;">
                    <button type="button" class="btn btn-sm" onclick="downloadDubbedAudio()">Download Dub Audio (.wav)</button>
                    <button type="button" class="btn btn-sm" onclick="downloadGeneratedScript('txt')">Download Script (.txt)</button>
                  </div>
                </div>
                <audio id="dubMergedAudio" controls style="width:100%; height:32px;"></audio>
              </div>
            </div>
          </div>

          <!-- DYNAMIC PANEL B: TROLL MOVIE REVIEW OPTIONS -->
          <div class="mode-box" id="reviewOptionsPanel" style="display:none;">
            <div style="font-size:12.5px; font-weight:600; margin-bottom:12px;">Movie Review + Trolls Options</div>
            <div class="grid-2">
              <div class="field">
                <label for="reviewNarratorMode">Announcer / Voice Source</label>
                <select id="reviewNarratorMode" onchange="onReviewNarratorChanged()">
                  <option value="uploaded_announcer">Use Uploaded Announcer Clip</option>
                  <option value="natural">Real Human / Natural Voices (6 Profiles)</option>
                  <option value="ai_voiceover">AI Generated Voices (6 Studio Voices)</option>
                </select>
              </div>
              <div class="field">
                <label for="cfgBgMode">Background Removal</label>
                <select id="cfgBgMode">
                  <option value="face_cutout">AI Face / Bust Cutout</option>
                  <option value="full_frame">AI Full Person Cutout</option>
                  <option value="chroma_key">Green / Blue Chroma Key</option>
                  <option value="none">Keep Background (Cutaways)</option>
                </select>
              </div>
              <div class="field">
                <label for="cfgTrollFreq">Trolls &amp; Emotion Drops</label>
                <select id="cfgTrollFreq">
                  <option value="elevate_emotion">Elevate Emotion &amp; Trolls</option>
                  <option value="medium">Smart Trolls Only</option>
                  <option value="heavy">Heavy Roast Mode</option>
                  <option value="none">No Trolls</option>
                </select>
              </div>
            </div>

            <!-- AI / Natural Voice Options inside Trolls Template -->
            <div id="reviewVoiceRow" style="display:none; margin-top:12px; padding:10px; border:1px solid var(--border); border-radius:8px; background:var(--bg);">
              <div class="grid-2">
                <div class="field">
                  <label for="reviewScriptLang">Review Language</label>
                  <select id="reviewScriptLang" onchange="syncRecapScriptLang(this.value)">
                    <option value="te">Telugu (తెలుగు)</option>
                    <option value="hi">Hindi (हिन्दी)</option>
                    <option value="ta">Tamil (தமிழ்)</option>
                    <option value="ml">Malayalam (മലയാളം)</option>
                    <option value="kn">Kannada (ಕನ್ನಡ)</option>
                    <option value="en">English</option>
                  </select>
                </div>
                <div class="field">
                  <label for="reviewLangMix">Language Words Style</label>
                  <select id="reviewLangMix">
                    <option value="natural_mix">Natural Mix (Native + English Words)</option>
                    <option value="pure_native">Pure Native Script (No English Words)</option>
                  </select>
                </div>
              </div>
              <div class="field" style="margin-top:10px;">
                <label for="reviewVoiceId">Select Natural / AI Voice Profile</label>
                <div style="display:flex; gap:6px; align-items:center;">
                  <select id="reviewVoiceId" style="flex:1;"></select>
                  <button type="button" class="btn btn-sm" id="btnPreviewReviewVoice" onclick="previewSelectedVoice('review')">Play Sample</button>
                </div>
                <audio id="reviewVoiceSampleAudio" controls style="display:none; width:100%; height:30px; margin-top:6px;"></audio>
              </div>
            </div>

            <!-- Targeted Troll / Meme / Era / Celeb / Dialogue Director -->
            <div id="trollPrefsBox" style="margin-top:12px; padding:11px; border:1px solid var(--border); border-radius:8px; background:var(--bg);">
              <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:8px; flex-wrap:wrap;">
                <div style="font-size:12px; font-weight:600;">Targeted Trolls, Memes &amp; Exact Scene Placement</div>
                <button type="button" class="btn btn-sm" id="btnScoutMeme" onclick="scoutTargetedMemeNow()">Find &amp; Cache Meme Clip</button>
              </div>
              <div class="grid-3">
                <div class="field">
                  <label for="trollLanguage">Troll Language / Industry</label>
                  <select id="trollLanguage">
                    <option value="auto">Auto-Match Video Language</option>
                    <option value="all">All Languages Mix</option>
                    <option value="te">Telugu Memes (Tollywood)</option>
                    <option value="hi">Hindi Memes (Bollywood)</option>
                    <option value="ta">Tamil Memes (Kollywood)</option>
                    <option value="ml">Malayalam Memes (Mollywood)</option>
                    <option value="kn">Kannada Memes (Sandalwood)</option>
                    <option value="en">English / Global Memes</option>
                  </select>
                </div>
                <div class="field">
                  <label for="trollType">Troll / Meme Type</label>
                  <select id="trollType">
                    <option value="all">Smart Situation Mix</option>
                    <option value="comedy_punch">Comedy Punch &amp; Counters</option>
                    <option value="sarcasm_roast">Sarcastic Roast &amp; Logic Fail</option>
                    <option value="shock_twist">Shocked / Mind-Blown</option>
                    <option value="mass_elevation">Mass Elevation &amp; Hype</option>
                    <option value="sad_irony">Emotional / Boring Irony</option>
                  </select>
                </div>
                <div class="field">
                  <label for="trollEra">Era / Time Period</label>
                  <select id="trollEra">
                    <option value="any">Any Era (Classics + Viral)</option>
                    <option value="90s">90s Vintage Comedy</option>
                    <option value="2000s">2000s Golden Memes</option>
                    <option value="2010s">2010s Meme Wave</option>
                    <option value="2020s">2020s–Latest Viral Reels</option>
                  </select>
                </div>
              </div>
              <div class="grid-2" style="margin-top:10px;">
                <div class="field">
                  <label for="trollCeleb">Specific Celebrity / Comedian (Optional)</label>
                  <input id="trollCeleb" class="input" type="text" list="celebPresets" placeholder="e.g. Brahmanandam, Vadivelu, Rajpal Yadav" />
                  <datalist id="celebPresets">
                    <option value="Brahmanandam"></option>
                    <option value="Sunil"></option>
                    <option value="Ali"></option>
                    <option value="MS Narayana"></option>
                    <option value="Venu Madhav"></option>
                    <option value="Vadivelu"></option>
                    <option value="Santhanam"></option>
                    <option value="Yogi Babu"></option>
                    <option value="Rajpal Yadav"></option>
                    <option value="Paresh Rawal Baburao"></option>
                    <option value="Johnny Lever"></option>
                    <option value="Salim Kumar"></option>
                    <option value="Suraj Venjaramoodu"></option>
                    <option value="Sadhu Kokila"></option>
                  </datalist>
                </div>
                <div class="field">
                  <label for="trollMovie">Specific Meme Movie (Optional)</label>
                  <input id="trollMovie" class="input" type="text" placeholder="e.g. Athadu, Khaleja, Hera Pheri, Friends" />
                </div>
              </div>
              <div class="field" style="margin-top:10px;">
                <label for="trollSituation">Specific Famous Dialogue / Situation / Overall Theme</label>
                <input id="trollSituation" class="input" type="text" placeholder="e.g. When hero defies physics insert 'Enti sir idi' or Hera Pheri shocked meme" />
              </div>
              <div style="margin-top:10px; padding-top:9px; border-top:1px dashed var(--border);">
                <div style="font-size:11.5px; color:var(--muted); margin-bottom:6px;">Pin Specific Troll At Exact Scene / Timestamp ("Add troll here")</div>
                <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:center;">
                  <input id="cueWhenInput" class="input" type="text" style="flex:0.85; min-width:130px; padding:7px 9px; font-size:12px;" placeholder="When / Time (e.g. 00:25 or villain lies)" />
                  <input id="cueQueryInput" class="input" type="text" style="flex:1.4; min-width:180px; padding:7px 9px; font-size:12px;" placeholder="Specific meme / dialogue / celeb to insert here..." />
                  <button type="button" class="btn btn-sm" onclick="addCustomTrollCue()">+ Add Troll Cue</button>
                </div>
                <div id="customTrollCuesList"></div>
              </div>
              <div style="margin-top:10px; padding-top:9px; border-top:1px dashed var(--border);">
                <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:6px;">
                  <span style="font-size:11.5px; font-weight:600; color:var(--text);">Cached &amp; Keyword-Ready Meme Library Preview</span>
                  <button type="button" class="btn btn-sm" onclick="refreshTrollVaultShelf()">Refresh Memes</button>
                </div>
                <div id="trollVaultShelf" style="display:flex; gap:6px; flex-wrap:wrap; max-height:92px; overflow-y:auto;"></div>
                <video id="trollMemePreviewPlayer" controls style="display:none; width:100%; max-height:170px; margin-top:8px; border-radius:8px; background:#000;"></video>
              </div>
            </div>
          </div>

          <div id="qsvgTemplatePanel" style="display:none;">
            <div style="display:flex; flex-direction:column; gap:14px;">
              <div>
                <label for="qsvgPrompt" style="display:block; font-size:12px; font-weight:600; color:var(--muted); margin-bottom:6px;">Visual Prompt (Open-World Research + Live Vector Drawing)</label>
                <textarea id="qsvgPrompt" class="input" rows="3" placeholder="e.g., Family Guy cartoon eating pancakes on a plate, or cyberpunk Tokyo rain alley"></textarea>
                <div style="display:flex; gap:6px; flex-wrap:wrap; margin-top:8px;">
                  <button type="button" class="btn btn-sm" onclick="applyQsvgPreset('Family Guy cartoon eating golden pancakes from his plate')">Family Guy Pancakes</button>
                  <button type="button" class="btn btn-sm" onclick="applyQsvgPreset('Doraemon eating a pancake from his plate')">Doraemon Pancakes</button>
                  <button type="button" class="btn btn-sm" onclick="applyQsvgPreset('High-tension dark thriller title card with red crime spotlight')">Thriller Title</button>
                  <button type="button" class="btn btn-sm" onclick="applyQsvgPreset('Red sports car racing on cyber highway at night')">Highway Chase</button>
                </div>
              </div>

              <div>
                <div style="font-size:12px; font-weight:600; color:var(--muted); margin-bottom:8px;">Visual Aesthetics (6 Styles)</div>
                <div class="qsvg-styles" id="qsvgStyleGrid"></div>
              </div>

              <div class="grid-3">
                <div class="field">
                  <label for="qsvgAspect">Video Aspect Ratio</label>
                  <select id="qsvgAspect">
                    <option value="9:16" selected>9:16 Vertical (Reels / Shorts)</option>
                    <option value="16:9">16:9 Widescreen Cinema</option>
                    <option value="1:1">1:1 Square Feed</option>
                  </select>
                </div>
                <div class="field">
                  <label for="qsvgDurVal">Video Timestamp Length (Any Duration)</label>
                  <div style="display:flex; gap:6px;">
                    <input id="qsvgDurVal" class="input" type="number" min="2" step="any" value="10" style="width:74px;" />
                    <select id="qsvgDurUnit" style="flex:1;">
                      <option value="seconds" selected>Seconds</option>
                      <option value="minutes">Minutes</option>
                      <option value="hours">Hours</option>
                    </select>
                  </div>
                </div>
                <div class="field">
                  <label for="qsvgResearchWeb">Web Reference Research</label>
                  <select id="qsvgResearchWeb">
                    <option value="1" selected>Auto-Research Character/Scene</option>
                    <option value="0">Offline Vector Only</option>
                  </select>
                </div>
              </div>

              <div class="grid-2" style="gap:10px;">
                <div class="field">
                  <label for="qsvgTitle">Headline Text (Optional)</label>
                  <input id="qsvgTitle" class="input" type="text" placeholder="Leave blank for pure artwork..." />
                </div>
                <div class="field">
                  <label for="qsvgSubtitle">Subtitle Note (Optional)</label>
                  <input id="qsvgSubtitle" class="input" type="text" placeholder="Optional caption line..." />
                </div>
              </div>
              <div class="grid-2" style="gap:10px;">
                <div class="field">
                  <label for="qsvgAnimMode">Video Choreography Mode</label>
                  <select id="qsvgAnimMode">
                    <option value="storyboard" selected>Multi-Beat Storyboard (Reality-Grounded)</option>
                    <option value="single">Single Scene Live Motion</option>
                  </select>
                </div>
                <div class="field">
                  <label for="qsvgAudioEnable">CodeAudio (C-DCT Harmonics)</label>
                  <select id="qsvgAudioEnable">
                    <option value="1" selected>Embedded &lt;cosine&gt; Audio</option>
                    <option value="0">Visual Only</option>
                  </select>
                </div>
              </div>

              <div style="display:flex; gap:10px; flex-wrap:wrap;">
                <button type="button" class="btn" id="btnQsvgGen" onclick="runQwenSvgGenerate()" style="flex:1;">Draw SVG Live</button>
                <button type="button" class="btn btn-primary" id="btnQsvgRenderMp4" onclick="renderVideo()" style="flex:1.25;">Render SVG Video (MP4)</button>
              </div>
              <div id="qsvgStatusMsg" style="font-size:12px; color:var(--muted);">Researches visual references when needed, traces live strokes on stage, and exports to MP4 at your exact timestamp length.</div>
            </div>
          </div>

          <div id="visualizeTemplatePanel" style="display:none;">
            <div style="display:flex; flex-direction:column; gap:14px;">
              <div class="grid-2" style="gap:10px;">
                <div class="field">
                  <label for="vizPresetSel">3D CAD Lesson or Custom Explainer</label>
                  <select id="vizPresetSel" onchange="onVizPresetChanged()">
                    <option value="turbofan-studio">Jet Engine (High-Bypass Turbofan 3D CAD)</option>
                    <option value="raptor-engine">SpaceX Raptor Engine (Methalox 3D CAD)</option>
                    <option value="asml-euv">ASML EUV Lithography (Tin Plasma 3D CAD)</option>
                    <option value="mechazilla-catch">Mechazilla Rocket Catch (Chopsticks 3D CAD)</option>
                    <option value="morphing-evtol">Morphing eVTOL Aircraft (Tilt-Rotor 3D CAD)</option>
                    <option value="nvidia-rubin-nvl72">NVIDIA Rubin NVL72 Rack (Liquid Cooled 3D)</option>
                    <option value="tesla-roadster-thrusters">Tesla Roadster Cold-Gas Thrusters (3D)</option>
                    <option value="custom">Custom Topic (Engine C 2D Tactile Diagram)</option>
                  </select>
                </div>
                <div class="field">
                  <label for="vizThemeSel">Drafting Theme</label>
                  <select id="vizThemeSel" onchange="setVizTheme(this.value)">
                    <option value="dark" selected>Dark Engineering Lab</option>
                    <option value="light">Light Braun / Paper Studio</option>
                  </select>
                </div>
              </div>

              <div id="vizCustomTopicWrap">
                <label for="vizPromptInput" style="display:block; font-size:12px; font-weight:600; color:var(--muted); margin-bottom:6px;">Custom Educational / Scientific Concept (Optional unless Custom selected)</label>
                <textarea id="vizPromptInput" class="input" rows="2" placeholder="e.g., Explain how transformer self-attention works, or how Li-ion solid state batteries charge"></textarea>
                <div style="display:flex; gap:6px; flex-wrap:wrap; margin-top:8px;">
                  <button type="button" class="btn btn-sm" onclick="applyVizCustomTopic('Explain how transformer self-attention works')">Transformer Attention</button>
                  <button type="button" class="btn btn-sm" onclick="applyVizCustomTopic('How mRNA vaccines trigger cellular immunity')">mRNA Immunity</button>
                  <button type="button" class="btn btn-sm" onclick="applyVizCustomTopic('How CRISPR-Cas9 edits DNA base pairs')">CRISPR Gene Editing</button>
                  <button type="button" class="btn btn-sm" onclick="applyVizCustomTopic('How jet engine compressor blades work')">Compressor Physics</button>
                </div>
              </div>

              <div class="grid-2" style="gap:10px;">
                <div class="field">
                  <label for="vizAspect">Video Aspect Ratio</label>
                  <select id="vizAspect">
                    <option value="16:9" selected>16:9 Widescreen Educational (Recommended)</option>
                    <option value="9:16">9:16 Vertical Shorts / Reels</option>
                    <option value="1:1">1:1 Square Feed</option>
                  </select>
                </div>
                <div class="field">
                  <label for="vizDurVal">Video Timestamp Length</label>
                  <div style="display:flex; gap:6px;">
                    <input id="vizDurVal" class="input" type="number" min="4" step="any" value="18" style="width:74px;" />
                    <select id="vizDurUnit" style="flex:1;">
                      <option value="seconds" selected>Seconds</option>
                      <option value="minutes">Minutes</option>
                    </select>
                  </div>
                </div>
              </div>

              <div style="display:flex; gap:10px; flex-wrap:wrap;">
                <button type="button" class="btn" id="btnVizPreview" onclick="loadVisualizePreview()" style="flex:1;">Load Interactive Stage</button>
                <button type="button" class="btn btn-primary" id="btnVizRenderMp4" onclick="renderVideo()" style="flex:1.25;">Render Educational Video (MP4)</button>
              </div>
              <div id="vizStatusMsg" style="font-size:12px; color:var(--muted);">Pick a 3D WebGL CAD model or enter any concept for Engine C, scrub steps live on the right stage, and export to MP4.</div>
            </div>
          </div>

          <div id="step2ValidationHint" style="display:none; margin-top:12px; padding:9px 12px; border-radius:8px; border:1px solid rgba(239,68,68,0.45); background:rgba(239,68,68,0.08); color:#fca5a5; font-size:12px;"></div>

          <div class="pane-footer" id="pane2Footer">
            <button class="btn" onclick="goStep(1)">&larr; Back</button>
            <button class="btn btn-primary" id="btnNextStep2" onclick="goStep(3)">Next: Captions &amp; Preview &rarr;</button>
          </div>
        </div>

        <!-- STEP 3: CAPTIONS, LIVE VIDEO PREVIEW & RENDER -->
        <div class="pane" id="pane3">
          <div class="pane-title">Captions, Customisation &amp; Export</div>
          <div class="pane-sub">Customize your subtitle appearance, verify captions directly over your video, and export.</div>

          <div class="grid-2" style="margin-bottom:14px;">
            <div class="field">
              <label for="cfgLanguage">Language</label>
              <select id="cfgLanguage">
                <option value="te">Telugu</option>
                <option value="hi">Hindi</option>
                <option value="ta">Tamil</option>
                <option value="ml">Malayalam</option>
                <option value="kn">Kannada</option>
                <option value="en">English</option>
                <option value="auto">Auto-Detect Speech</option>
              </select>
            </div>
            <div class="field">
              <label for="cfgScript">Script Style</label>
              <select id="cfgScript">
                <option value="native">Native Script</option>
                <option value="romanized">Romanized (Tenglish / Hinglish)</option>
              </select>
            </div>
            <div class="field">
              <label for="cfgCaptionsToggle">Captions Mode (With or Without)</label>
              <select id="cfgCaptionsToggle" onchange="onCaptionsToggleChanged()">
                <option value="on">With Styled Captions</option>
                <option value="off">Without Captions (Clean Video)</option>
              </select>
            </div>
            <div class="field" id="cfgPresetWrap">
              <label for="cfgPreset">Caption Look Preset (10 Looks)</label>
              <select id="cfgPreset" onchange="onPresetChanged()">
                <option value="slumart">Creator Gold Pop</option>
                <option value="hormozi">Punchy Bold Yellow</option>
                <option value="mrbeast">High-Pop Comic Cyan</option>
                <option value="tiktok">Clean Minimal Box</option>
                <option value="cinematic">Film Serif Soft</option>
                <option value="netflix_bar">Netflix Cinema Box</option>
                <option value="neon_crimson">Thriller Neon Red</option>
                <option value="emerald_pulse">Viral Emerald Pulse</option>
                <option value="royal_purple">Midnight Violet Pop</option>
                <option value="outline_mono">Heavy Mono Ink</option>
                <option value="none">No Captions (Clean Video)</option>
              </select>
            </div>
            <div class="field">
              <label for="cfgCapSize">Caption Size</label>
              <select id="cfgCapSize">
                <option value="0.75">Small (S)</option>
                <option value="1.0" selected>Medium (M)</option>
                <option value="1.25">Large (L)</option>
                <option value="1.5">Extra Large (XL)</option>
              </select>
            </div>
            <div class="field">
              <label for="cfgPos">Caption Position</label>
              <select id="cfgPos">
                <option value="smart">Smart Safe-Zone</option>
                <option value="bottom">Bottom Third</option>
                <option value="middle">Center Screen</option>
                <option value="top">Top Third</option>
              </select>
            </div>
            <div class="field">
              <label for="cfgAspect">Aspect Ratio</label>
              <select id="cfgAspect">
                <option value="9:16">9:16 Vertical (Reels / Shorts)</option>
                <option value="1:1">1:1 Square</option>
                <option value="16:9">16:9 Widescreen</option>
              </select>
            </div>
            <div class="field">
              <label for="cfgAudio">Audio / Music Setting</label>
              <select id="cfgAudio">
                <option value="none">Dialogues Only (No BGM)</option>
                <option value="auto_smart">Dramatic Auto-Ducked BGM</option>
              </select>
            </div>
            <div class="field">
              <label for="cfgDurationVal">Target Length (Sec / Min / Hr)</label>
              <div style="display:flex; gap:8px;">
                <input id="cfgDurationVal" class="input" type="number" min="1" step="any" value="60" style="flex:1;" oninput="syncDurationInputs('step3')" onchange="syncDurationInputs('step3')" />
                <select id="cfgDurationUnit" style="width:116px;" onchange="syncDurationInputs('step3')">
                  <option value="seconds">Seconds</option>
                  <option value="minutes">Minutes</option>
                  <option value="hours">Hours</option>
                </select>
              </div>
            </div>
          </div>

          <div class="field" style="margin-bottom:14px;">
            <label for="cfgSampleCap">Preview Caption Sample</label>
            <input id="cfgSampleCap" class="input" type="text" placeholder="Type sample line or leave blank for auto-preview..." />
          </div>

          <div class="pane-footer">
            <button class="btn" onclick="goStep(2)">&larr; Back</button>
            <button class="btn btn-primary" id="btnRenderVideo" onclick="renderVideo()">Render Video</button>
          </div>
        </div>
      </section>

      <!-- RIGHT: LIVE VIDEO / VECTOR PREVIEW + EXPORTS -->
      <aside class="card">
        <div id="videoStageSection">
          <div style="display:flex; justify-content:space-between; align-items:center;">
            <div>
              <strong style="font-size:15px;">Video &amp; Caption Preview</strong>
              <div id="previewStatusSub" style="font-size:12px; color:var(--muted);">Instant live caption preview</div>
            </div>
            <button class="btn btn-sm" onclick="refreshPreviewFrame(false)">Refresh Frame</button>
          </div>

          <div class="stage-box" id="stageBox">
            <div class="preview-canvas ratio-9-16" id="previewCanvas">
              <img id="previewBgImg" alt="Video Frame" />
              <div class="live-cap-layer" id="liveCapLayer">
                <span class="live-cap-pill" id="liveCapText">Loading...</span>
              </div>
            </div>
          </div>
        </div>

        <div id="qsvgLiveStageWrap" style="display:none; flex-direction:column; gap:11px;">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
            <div>
              <strong style="font-size:15px;">Live Vector Stage</strong>
              <div id="qsvgMetaPill" style="font-size:11px; color:var(--dim); font-family:var(--font-mono);">9:16 &bull; ready</div>
            </div>
            <div style="display:flex; gap:6px;">
              <button type="button" class="btn btn-sm" id="btnQsvgReplay" onclick="replayQsvgLiveDraw()" disabled>Replay Live Draw</button>
              <button type="button" class="btn btn-sm" onclick="runQwenSvgGenerate()">Regenerate</button>
            </div>
          </div>
          <div id="qsvgLiveProgress" style="display:none; font-size:11.5px; color:#fbbf24; font-family:var(--font-mono); padding:7px 10px; border-radius:8px; background:rgba(245,158,11,0.08); border:1px solid rgba(245,158,11,0.28);"></div>
          <div class="qsvg-stage" id="qsvgPreviewStage">
            <div style="text-align:center; color:var(--dim); font-size:12.5px; max-width:250px;">
              Describe your scene on the left &amp; click <strong>Draw SVG Live</strong> to watch vector paths sketch live.
            </div>
          </div>
          <div id="qsvgSourcesBar" style="display:none; font-size:11px; color:var(--muted); font-family:var(--font-mono);"></div>
          <div style="display:flex; gap:7px; flex-wrap:wrap;">
            <button type="button" class="btn btn-sm" id="btnQsvgPlayAudio" onclick="playQsvgAudioChime()" disabled>Preview CodeAudio</button>
            <button type="button" class="btn btn-sm" id="btnQsvgDownload" onclick="downloadCurrentSvg()" disabled>Download .SVG</button>
            <button type="button" class="btn btn-sm" id="btnQsvgCodeToggle" onclick="toggleQsvgCode()" disabled>Inspect Code</button>
          </div>
          <div id="qsvgCodeWrap" style="display:none;">
            <pre id="qsvgCodePre" style="max-height:220px; overflow:auto; font-size:11px; line-height:1.45; padding:10px; border-radius:9px; border:1px solid var(--border); background:#050507; color:#d4d4d8; white-space:pre-wrap; word-break:break-word;"></pre>
          </div>
        </div>

        <div id="visualizeStageWrap" style="display:none; flex-direction:column; gap:11px;">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
            <div>
              <strong style="font-size:15px;">Interactive 3D &amp; Explainer Stage</strong>
              <div id="vizMetaPill" style="font-size:11px; color:var(--dim); font-family:var(--font-mono);">turbofan-studio &bull; 3D WebGL ready</div>
            </div>
            <button type="button" class="btn btn-sm" onclick="loadVisualizePreview()">Reload Stage</button>
          </div>
          <div style="position:relative; width:100%; aspect-ratio:16/10; border-radius:12px; overflow:hidden; border:1px solid var(--border); background:#090b0f;">
            <iframe id="vizPreviewFrame" title="Interactive Visualize Stage" sandbox="allow-scripts allow-same-origin" style="width:100%; height:100%; border:0; background:#090b0f;"></iframe>
          </div>
          <div id="vizStepScrubber" style="display:flex; gap:6px; flex-wrap:wrap;"></div>
          <div id="vizSourcesBar" style="display:none; font-size:11px; color:var(--muted); font-family:var(--font-mono);"></div>
        </div>

        <div class="progress-wrap" id="progressWrap">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; font-size:12.5px;">
            <span id="jobMsg" style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">Preparing render...</span>
            <strong id="jobPct">0%</strong>
          </div>
          <div class="bar-bg"><div class="bar-fg" id="jobBar"></div></div>
          <div id="jobControlsRow" style="display:flex; gap:8px; margin-top:10px;">
            <button type="button" class="btn btn-sm" id="btnPauseJob" onclick="togglePauseCurrentJob()" style="flex:1;">Pause</button>
            <button type="button" class="btn btn-sm" id="btnStopJob" onclick="stopCurrentJob()" style="flex:1; color:var(--red); border-color:rgba(239,68,68,0.45);">Stop</button>
          </div>
        </div>

        <div id="outputsBox"></div>
      </aside>
            </main>
          </div>
        </div>

        <!-- VIEW 1B: PROJECTS & EXPORT FOLDER LOOKBOOK -->
        <div class="view-pane" id="viewSaved">
          <div style="display:flex; justify-content:space-between; align-items:flex-end; gap:12px; flex-wrap:wrap; margin-bottom:18px;">
            <div>
              <h2 style="font-size:22px; font-weight:700; letter-spacing:-0.025em;">Projects Library</h2>
              <p style="font-size:13px; color:var(--muted); margin-top:3px;">Frosted folder archive of your rendered videos, synced automatically with your local save directory.</p>
            </div>
            <div style="display:flex; gap:8px; flex-wrap:wrap;">
              <button type="button" class="btn btn-sm" onclick="changeExportFolder()">Change Save Folder</button>
              <button type="button" class="btn btn-primary btn-sm" onclick="openSavedFolder('', '')">Open Save Folder</button>
            </div>
          </div>
          <div class="card" style="padding:14px 18px; margin-bottom:16px; display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap;">
            <div>
              <div style="font-size:10.5px; text-transform:uppercase; letter-spacing:0.07em; color:var(--dim); font-family:var(--font-mono);">Active Save Directory</div>
              <div id="savedFolderBanner" style="font-size:12.5px; font-family:var(--font-mono); color:var(--green); margin-top:4px; word-break:break-all;">Loading folder path...</div>
            </div>
            <button type="button" class="btn btn-sm" onclick="loadSavedWorks()">Refresh</button>
          </div>
          <div id="savedWorksGrid" class="folder-grid"></div>
        </div>

        <!-- VIEW 2: IN-APP TEMPLATE STORE -->
        <div class="view-pane" id="viewStore">
          <div style="display:flex; justify-content:space-between; align-items:flex-end; gap:14px; flex-wrap:wrap; margin-bottom:18px;">
            <div>
              <h2 style="font-size:21px; font-weight:600; letter-spacing:-0.02em;">Template Store</h2>
              <p style="font-size:13px; color:var(--muted); margin-top:2px;">Browse creator workflow packs and unlock new templates directly inside CineCut Studio.</p>
            </div>
            <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
              <input id="storeSearch" class="input" type="text" placeholder="Search templates..." style="width:230px;" oninput="renderStoreCatalog()" />
              <span class="badge" style="padding:7px 10px;">Pricing: N/A</span>
            </div>
          </div>

          <div class="card" style="margin-bottom:18px; padding:16px;">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap;">
              <div>
                <div style="font-size:13.5px; font-weight:600;">Unlock Pack with a License Key</div>
                <div style="font-size:12px; color:var(--muted);">Purchased a new pack? Enter your license key to add it to your Studio immediately.</div>
              </div>
              <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
                <input id="storeRedeemKey" class="input" type="text" placeholder="CCUT-XXXX-XXXX-XXXX" style="width:240px; font-family:monospace;" />
                <button type="button" class="btn btn-primary btn-sm" onclick="redeemLicenseInStore()">Apply License Key</button>
              </div>
            </div>
          </div>

          <div class="folder-grid" id="inAppStoreGrid"></div>
        </div>

        <!-- VIEW 3: ACCOUNT -->
        <div class="view-pane" id="viewAccount">
          <div style="margin-bottom:18px;">
            <h2 style="font-size:21px; font-weight:600; letter-spacing:-0.02em;">Account</h2>
            <p style="font-size:13px; color:var(--muted); margin-top:2px;">Manage your CineCut Studio profile, active license key, and unlocked templates.</p>
          </div>
          <div class="grid-2">
            <div class="card">
              <div style="font-size:14px; font-weight:600; margin-bottom:12px;">License Details</div>
              <div style="display:flex; flex-direction:column; gap:10px; font-size:13px;">
                <div style="display:flex; justify-content:space-between; border-bottom:1px solid var(--border); padding-bottom:8px;">
                  <span style="color:var(--muted);">Customer Name</span>
                  <strong id="accNameVal">-</strong>
                </div>
                <div style="display:flex; justify-content:space-between; border-bottom:1px solid var(--border); padding-bottom:8px;">
                  <span style="color:var(--muted);">License Key</span>
                  <code id="accKeyVal">-</code>
                </div>
                <div style="display:flex; justify-content:space-between;">
                  <span style="color:var(--muted);">Status</span>
                  <span style="color:var(--green); font-weight:600;">Active</span>
                </div>
              </div>
              <div style="margin-top:16px; display:flex; gap:8px;">
                <button type="button" class="btn btn-sm" onclick="goView('store')">Buy More Templates</button>
                <button type="button" class="btn btn-sm" onclick="logoutStudio()">Sign Out</button>
              </div>
            </div>

            <div class="card">
              <div style="font-size:14px; font-weight:600; margin-bottom:12px;">Your Unlocked Templates</div>
              <div id="accTemplatesList" style="display:flex; flex-direction:column; gap:8px; font-size:13px; color:var(--muted);">
                Loading unlocked templates...
              </div>
            </div>
          </div>
        </div>

        <!-- VIEW 4: SETTINGS -->
        <div class="view-pane" id="viewSettings">
          <div style="margin-bottom:18px;">
            <h2 style="font-size:21px; font-weight:600; letter-spacing:-0.02em;">Settings</h2>
            <p style="font-size:13px; color:var(--muted); margin-top:2px;">Studio runtime configuration, app version, and output preferences.</p>
          </div>
          <div class="card" style="max-width:680px;">
            <div style="display:flex; flex-direction:column; gap:12px; font-size:13px;">
              <div style="display:flex; justify-content:space-between; border-bottom:1px solid var(--border); padding-bottom:10px;">
                <span style="color:var(--muted);">Installed Version</span>
                <strong id="setAppVersion">1.0.0</strong>
              </div>
              <div style="display:flex; justify-content:space-between; border-bottom:1px solid var(--border); padding-bottom:10px;">
                <span style="color:var(--muted);">AI Engine</span>
                <strong>CineCut Lite AI Offline Suite</strong>
              </div>
              <div style="display:flex; justify-content:space-between; border-bottom:1px solid var(--border); padding-bottom:10px; align-items:center;">
                <span style="color:var(--muted);">Automatic Updates</span>
                <div style="display:flex; align-items:center; gap:8px;">
                  <span id="setUpdateStatusText">Mandatory updates enabled</span>
                  <button type="button" class="btn btn-sm" onclick="checkMandatoryUpdate(true)">Check Now</button>
                </div>
              </div>
              <div style="display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap;">
                <span style="color:var(--muted);">Saved Works Folder</span>
                <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                  <code id="setExportDirText" style="word-break:break-all;">Downloads/CineCut Studio</code>
                  <button type="button" class="btn btn-sm" onclick="changeExportFolder()">Change Folder</button>
                  <button type="button" class="btn btn-sm" onclick="openSavedFolder('', '')">Open Folder</button>
                </div>
              </div>
            </div>
          </div>

          <div class="card" style="max-width:680px; margin-top:16px;">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:12px; margin-bottom:14px; flex-wrap:wrap;">
              <div>
                <div style="font-size:14.5px; font-weight:600;">PC &amp; Browser Permissions</div>
                <div style="font-size:12px; color:var(--muted);">Required so drag &amp; drop, public link downloads, and render alerts work smoothly.</div>
              </div>
              <button type="button" class="btn btn-primary btn-sm" onclick="requestAllPermissions()">Request PC Permissions</button>
            </div>
            <div id="permsList" style="display:flex; flex-direction:column; gap:10px; font-size:13px;">
              <div style="color:var(--muted);">Checking permissions...</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>

  <div class="toast" id="toast"></div>

  <script>
    let allClips = [];
    let selectedClips = new Set();
    let templates = [];
    let activeTplId = null;
    let storeCatalog = [];
    let activeLicInfo = {};

    function showToast(msg) {
      const t = document.getElementById('toast');
      t.textContent = msg; t.style.display = 'block';
      clearTimeout(window._tt);
      window._tt = setTimeout(() => t.style.display = 'none', 3200);
    }

    let previewDebounce = null;
    let previewReqSeq = 0;
    let activeJobId = null;
    let activeJobPaused = false;
    let activePollTimer = null;

    const SAMPLE_CAPTIONS = {
      'te|native': 'ఈ కథ చివరి మలుపు మిమ్మల్ని ఆశ్చర్యపరుస్తుంది!',
      'te|romanized': 'Ee katha chivari twist miss avvakandi!',
      'hi|native': 'इस कहानी का आखिरी मोड़ आपके होश उड़ा देगा!',
      'hi|romanized': 'Is kahani ka climax miss mat karna!',
      'ta|native': 'இந்த கதையின் கடைசி திருப்பம் உங்களை அசத்தும்!',
      'ta|romanized': 'Indha kadhaiyin climax miss pannadheenga!',
      'ml|native': 'ഈ കഥയുടെ അവസാന ട്വിസ്റ്റ് നിങ്ങളെ ഞെട്ടിക്കും!',
      'ml|romanized': 'Ee kadhayude climax miss cheyyaruthu!',
      'kn|native': 'ಈ ಕಥೆಯ ಕೊನೆಯ ತಿರುವು ನಿಮ್ಮನ್ನು ಅಚ್ಚರಿಗೊಳಿಸುತ್ತದೆ!',
      'kn|romanized': 'Ee katheya climax miss madbedi!',
      'en|native': 'Wait for the turning point in this story.',
      'en|romanized': 'Wait for the turning point in this story.',
      'auto|native': 'Wait for what happens in the next scene!',
      'auto|romanized': 'Wait for what happens in the next scene!',
    };

    function renderInstantCaptionOverlay() {
      const lang = (document.getElementById('cfgLanguage') || {}).value || 'te';
      const script = (document.getElementById('cfgScript') || {}).value || 'native';
      const capToggle = (document.getElementById('cfgCaptionsToggle') || {}).value || 'on';
      const preset = (capToggle === 'off') ? 'none' : ((document.getElementById('cfgPreset') || {}).value || 'slumart');
      const scale = parseFloat((document.getElementById('cfgCapSize') || {}).value || '1.0') || 1.0;
      const pos = (document.getElementById('cfgPos') || {}).value || 'bottom';
      const aspect = (document.getElementById('cfgAspect') || {}).value || '9:16';
      const customTxt = ((document.getElementById('cfgSampleCap') || {}).value || '').trim();

      const canvas = document.getElementById('previewCanvas');
      const layer = document.getElementById('liveCapLayer');
      const pill = document.getElementById('liveCapText');
      if (!canvas || !layer || !pill) return;

      canvas.classList.remove('ratio-9-16', 'ratio-1-1', 'ratio-16-9');
      canvas.classList.add(aspect === '16:9' ? 'ratio-16-9' : (aspect === '1:1' ? 'ratio-1-1' : 'ratio-9-16'));

      if (preset === 'none') {
        layer.style.display = 'none';
        const subEl = document.getElementById('previewStatusSub');
        if (subEl && subEl.textContent !== 'Extracting frame...') {
          subEl.textContent = 'Live preview ready (' + aspect + ' · Clean No Captions)';
        }
        return;
      }
      layer.style.display = 'flex';
      layer.style.alignItems = pos === 'top' ? 'flex-start' : (pos === 'middle' ? 'center' : 'flex-end');
      layer.style.paddingTop = pos === 'top' ? '12%' : '8%';
      layer.style.paddingBottom = (pos === 'bottom' || pos === 'smart') ? '13%' : '8%';

      const txt = customTxt || SAMPLE_CAPTIONS[lang + '|' + script] || SAMPLE_CAPTIONS['en|native'];
      pill.textContent = txt;

      const basePx = aspect === '16:9' ? 17 : 14;
      pill.style.fontSize = Math.round(basePx * scale) + 'px';

      // Match all 10 backend caption preset styles cleanly (0ms)
      pill.style.fontFamily = preset === 'cinematic' ? 'Georgia, serif' : 'Inter, Arial, sans-serif';
      pill.style.fontWeight = preset === 'cinematic' ? '600' : (preset === 'tiktok' || preset === 'netflix_bar' ? '700' : '800');
      pill.style.textTransform = ['hormozi', 'mrbeast', 'neon_crimson', 'royal_purple'].includes(preset) && (lang === 'en' || script === 'romanized') ? 'uppercase' : 'none';
      pill.style.border = 'none';
      if (preset === 'slumart') {
        pill.style.color = '#F5B90B';
        pill.style.background = 'transparent';
        pill.style.padding = '2px 6px';
        pill.style.borderRadius = '4px';
        pill.style.textShadow = '-2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000, 2px 2px 0 #000, 0 3px 6px rgba(0,0,0,0.95)';
      } else if (preset === 'hormozi') {
        pill.style.color = '#FFE600';
        pill.style.background = 'transparent';
        pill.style.padding = '2px 6px';
        pill.style.borderRadius = '4px';
        pill.style.textShadow = '-2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000, 2px 2px 0 #000, 0 3px 6px rgba(0,0,0,0.95)';
      } else if (preset === 'mrbeast') {
        pill.style.color = '#00FFFF';
        pill.style.background = 'transparent';
        pill.style.padding = '2px 6px';
        pill.style.borderRadius = '4px';
        pill.style.textShadow = '-2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000, 2px 2px 0 #000, 0 3px 6px rgba(0,0,0,0.95)';
      } else if (preset === 'tiktok') {
        pill.style.color = '#FAFAFA';
        pill.style.background = 'rgba(9,9,11,0.72)';
        pill.style.padding = '4px 10px';
        pill.style.borderRadius = '6px';
        pill.style.textShadow = '0 1px 3px #000';
      } else if (preset === 'netflix_bar') {
        pill.style.color = '#FFFFFF';
        pill.style.background = 'rgba(9,9,11,0.88)';
        pill.style.padding = '5px 14px';
        pill.style.borderRadius = '4px';
        pill.style.textShadow = 'none';
      } else if (preset === 'neon_crimson') {
        pill.style.color = '#FFFFFF';
        pill.style.background = 'transparent';
        pill.style.padding = '2px 6px';
        pill.style.borderRadius = '4px';
        pill.style.textShadow = '0 0 8px #EF4444, -2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000, 2px 2px 0 #000';
      } else if (preset === 'emerald_pulse') {
        pill.style.color = '#4ADE80';
        pill.style.background = 'transparent';
        pill.style.padding = '2px 6px';
        pill.style.borderRadius = '4px';
        pill.style.textShadow = '-2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000, 2px 2px 0 #000';
      } else if (preset === 'royal_purple') {
        pill.style.color = '#A855F7';
        pill.style.background = 'transparent';
        pill.style.padding = '2px 6px';
        pill.style.borderRadius = '4px';
        pill.style.textShadow = '-2px -2px 0 #12071F, 2px -2px 0 #12071F, -2px 2px 0 #12071F, 2px 2px 0 #12071F';
      } else if (preset === 'outline_mono') {
        pill.style.color = '#FFFFFF';
        pill.style.background = 'transparent';
        pill.style.padding = '2px 6px';
        pill.style.borderRadius = '4px';
        pill.style.textShadow = '-2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000, 2px 2px 0 #000';
      } else {
        pill.style.color = '#FEF3C7';
        pill.style.background = 'transparent';
        pill.style.padding = '2px 6px';
        pill.style.borderRadius = '4px';
        pill.style.textShadow = '0 2px 6px rgba(0,0,0,0.95)';
      }

      const subEl = document.getElementById('previewStatusSub');
      if (subEl && subEl.textContent !== 'Extracting frame...') {
        subEl.textContent = 'Live preview ready (' + aspect + ' · ' + Math.round(scale * 100) + '%)';
      }
    }

    function onCaptionsToggleChanged() {
      const t = (document.getElementById('cfgCaptionsToggle') || {}).value || 'on';
      const pEl = document.getElementById('cfgPreset');
      const wrap = document.getElementById('cfgPresetWrap');
      if (t === 'off') {
        if (pEl) { pEl.dataset.prevPreset = pEl.value !== 'none' ? pEl.value : (pEl.dataset.prevPreset || 'slumart'); pEl.value = 'none'; }
        if (wrap) wrap.style.opacity = '0.45';
      } else {
        if (pEl && pEl.value === 'none') { pEl.value = pEl.dataset.prevPreset || 'slumart'; }
        if (wrap) wrap.style.opacity = '1';
      }
      renderInstantCaptionOverlay();
    }

    function onPresetChanged() {
      const pEl = document.getElementById('cfgPreset');
      const tEl = document.getElementById('cfgCaptionsToggle');
      if (pEl) pEl.dataset.userPicked = '1';
      if (pEl && tEl) {
        tEl.value = (pEl.value === 'none') ? 'off' : 'on';
      }
      onCaptionsToggleChanged();
    }

    function syncRecapLangMix(val) {
      const scEl = document.getElementById('cfgScript');
      if (scEl) scEl.value = (val === 'tinglish') ? 'romanized' : 'native';
      invalidateStaleScriptIfChanged();
      renderInstantCaptionOverlay();
    }

    function getStep2ValidationError() {
      const clips = Array.from(selectedClips);
      const links = _parseInputLinks();
      const movieNm = ((document.getElementById('movieTitleInput') || {}).value || '').trim();
      const t = templates.find(x => x.id === activeTplId);
      if (t && t.template_type === 'qwen_svg') {
        const qp = ((document.getElementById('qsvgPrompt') || {}).value || '').trim();
        if (!qp && !qsvgLastSvg) {
          return 'Enter a visual prompt or generate your SVG artwork first.';
        }
        return '';
      }
      if (t && t.template_type === 'visualize') {
        const vp = ((document.getElementById('vizPresetSel') || {}).value || 'turbofan-studio').trim();
        const vt = ((document.getElementById('vizPromptInput') || {}).value || '').trim();
        if (vp === 'custom' && !vt) {
          return 'Enter a custom educational concept or switch to a 3D CAD preset.';
        }
        return '';
      }
      const isRecap = Boolean(t && t.template_type === 'movie_recap');

      if (isRecap) {
        if (!clips.length && !links.length) {
          return 'Upload a movie file or paste a YouTube / Drive link first.';
        }
        if (!movieNm) {
          return 'Enter the Movie Name so AI & OCR Title Finder can match the film.';
        }
      const narrMode = ((document.getElementById('recapNarratorMode') || {}).value || 'natural');
      if (isRecap && (narrMode === 'uploaded_announcer' || narrMode === 'live_dubbing')) {
        const annClip = ((document.getElementById('recapAnnouncerClip') || {}).value || '').trim();
        const annUrl = ((document.getElementById('recapAnnouncerUrl') || {}).value || '').trim();
        if (!annClip && !annUrl && (clips.length + links.length) < 2) {
          return narrMode === 'live_dubbing'
            ? 'Record & merge your Live Dubbing clips above first (or switch to Natural / AI Voices).'
            : 'Select your recorded Narration file or paste a link (or switch to Natural / AI Voices).';
        }
      }
        return '';
      }

      const revMode = ((document.getElementById('reviewNarratorMode') || {}).value || 'uploaded_announcer');
      const trollAnnClip = ((document.getElementById('trollAnnouncerClipSel') || {}).value || '').trim();
      const trollAnnUrl = ((document.getElementById('trollAnnouncerUrlInput') || {}).value || '').trim();
      const trollMovClip = ((document.getElementById('trollMovieClipSel') || {}).value || '').trim();
      const trollMovUrl = ((document.getElementById('trailerLinkInput') || {}).value || '').trim();
      if (revMode === 'uploaded_announcer' && !trollAnnClip && !trollAnnUrl) {
        return 'Upload your Announcer / Reviewer video in Clip 1, paste a link, or switch Voice Source to AI/Natural.';
      }
      if (revMode !== 'uploaded_announcer' && !trollMovClip && !trollMovUrl && !movieNm) {
        return 'Upload your Movie / Trailer video in Clip 2, paste a link, or enter Movie Name first.';
      }
      return '';
    }

    function refreshStep2Gate(showWarning) {
      const err = getStep2ValidationError();
      const hintEl = document.getElementById('step2ValidationHint');
      const nextBtn = document.getElementById('btnNextStep2');
      const renderBtn = document.getElementById('btnRenderVideo');
      if (nextBtn) {
        nextBtn.disabled = Boolean(err);
        nextBtn.style.opacity = err ? '0.45' : '1';
      }
      if (renderBtn) {
        renderBtn.disabled = Boolean(err);
        renderBtn.style.opacity = err ? '0.45' : '1';
      }
      if (hintEl) {
        const t = templates.find(x => x.id === activeTplId);
        const isSvg = Boolean(t && (t.template_type === 'qwen_svg' || t.template_type === 'visualize'));
        if (err && !isSvg && (showWarning || selectedClips.size > 0 || _parseInputLinks().length > 0 || ((document.getElementById('movieTitleInput') || {}).value || '').trim())) {
          hintEl.style.display = 'block';
          hintEl.textContent = err;
        } else {
          hintEl.style.display = 'none';
        }
      }
      return !err;
    }

    function goStep(n) {
      if (n === 1) {
        backToTemplatesLookbook();
        return;
      }
      if (n === 3 && !refreshStep2Gate(true)) {
        const msg = getStep2ValidationError();
        if (msg) showToast(msg);
        [2, 3].forEach(i => {
          const tb = document.getElementById('tab' + i);
          const pn = document.getElementById('pane' + i);
          if (tb) tb.classList.toggle('active', i === 2);
          if (pn) pn.classList.toggle('active', i === 2);
        });
        return;
      }
      [2, 3].forEach(i => {
        const tb = document.getElementById('tab' + i);
        const pn = document.getElementById('pane' + i);
        if (tb) tb.classList.toggle('active', i === n);
        if (pn) pn.classList.toggle('active', i === n);
      });
      renderInstantCaptionOverlay();
      refreshStep2Gate(false);
      if (n === 3) refreshPreviewFrame(true);
    }

    function scheduleAutoPreview(frameNeedsReload) {
      renderInstantCaptionOverlay();
      if (!frameNeedsReload) return;
      clearTimeout(previewDebounce);
      previewDebounce = setTimeout(() => refreshPreviewFrame(true), 140);
    }

    function _currentScriptSig() {
      const clips = Array.from(selectedClips || []).join(',');
      const links = _parseInputLinks().join(',');
      const lang = (document.getElementById('cfgLanguage') || document.getElementById('recapScriptLang') || {}).value || 'te';
      const mix = (document.getElementById('recapLangMix') || {}).value || 'natural_mix';
      const sc = (document.getElementById('cfgScript') || {}).value || 'native';
      const tone = (document.getElementById('recapScriptTone') || {}).value || 'viral_hook';
      const part = (document.getElementById('recapPartMode') || {}).value || 'part1_cliffhanger';
      const mv = ((document.getElementById('movieTitleInput') || {}).value || '').trim();
      const yr = ((document.getElementById('movieYearInput') || {}).value || '').trim();
      const dur = _getTargetDurationSeconds();
      return [clips, links, mv, yr, lang, mix, sc, tone, part, dur].join('|');
    }

    function invalidateStaleScriptIfChanged() {
      if (!generatedScriptData || !generatedScriptData._sig) return;
      if (generatedScriptData._sig !== _currentScriptSig()) {
        generatedScriptData = null;
        const badge = document.getElementById('scriptLockBadge');
        const btn = document.getElementById('btnGenerateScript');
        if (badge) {
          badge.textContent = 'Settings Changed — Regenerate Script';
          badge.style.color = '#fbbf24';
        }
        if (btn && !activeScriptJobId) btn.textContent = 'Regenerate Script';
        const box = document.getElementById('generatedScriptBox');
        if (box) box.style.display = 'none';
      }
    }

    function bindAutoPreviewControls() {
      if (window._autoPrevBound) return;
      window._autoPrevBound = true;
      ['cfgLanguage', 'cfgScript', 'cfgPreset', 'cfgCapSize', 'cfgPos'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.addEventListener('change', () => {
          if (id === 'cfgLanguage') syncRecapScriptLang(el.value);
          if (id === 'cfgScript') {
            const lm = document.getElementById('recapLangMix');
            if (lm) {
              if (el.value === 'romanized' && lm.value !== 'tinglish') lm.value = 'tinglish';
              else if (el.value === 'native' && lm.value === 'tinglish') lm.value = 'natural_mix';
            }
          }
          invalidateStaleScriptIfChanged();
          renderInstantCaptionOverlay();
        });
      });
      ['recapLangMix', 'recapScriptTone', 'recapPartMode', 'recapOcrTitle', 'cfgDurationVal', 'cfgDurationUnit'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.addEventListener('change', () => invalidateStaleScriptIfChanged());
      });
      ['cfgAspect', 'cfgBgMode'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.addEventListener('change', () => scheduleAutoPreview(true));
      });
      const sampleEl = document.getElementById('cfgSampleCap');
      if (sampleEl) sampleEl.addEventListener('input', () => renderInstantCaptionOverlay());
      ['movieTitleInput', 'movieYearInput', 'movieIndustryInput', 'sourceLinkInput', 'recapAnnouncerUrl'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.addEventListener('input', () => { refreshStep2Gate(false); invalidateStaleScriptIfChanged(); });
      });
      ['recapNarratorMode', 'recapAnnouncerClip', 'reviewNarratorMode'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.addEventListener('change', () => refreshStep2Gate(false));
      });
      refreshStep2Gate(false);
    }

    async function getClientFingerprint() {
      const raw = [navigator.userAgent, navigator.platform, screen.width + 'x' + screen.height, Intl.DateTimeFormat().resolvedOptions().timeZone].join('|');
      try {
        if (window.crypto && window.crypto.subtle && window.crypto.subtle.digest) {
          const buf = await window.crypto.subtle.digest('SHA-256', new TextEncoder().encode(raw));
          return Array.from(new Uint8Array(buf)).map(b => b.toString(16).padStart(2, '0')).join('');
        }
      } catch (_) {}
      let h1 = 0x811c9dc5, h2 = 0x9e3779b9;
      for (let i = 0; i < raw.length; i++) {
        h1 = Math.imul(h1 ^ raw.charCodeAt(i), 0x01000193) >>> 0;
        h2 = Math.imul(h2 ^ raw.charCodeAt(i), 0x85ebca6b) >>> 0;
      }
      return ('00000000' + h1.toString(16)).slice(-8) + ('00000000' + h2.toString(16)).slice(-8);
    }

    async function bootWithSplash() {
      const started = Date.now();
      let licensed = false;
      let licInfo = null;
      try {
        const fp = await getClientFingerprint();
        const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
        const timer = ctrl ? setTimeout(() => ctrl.abort(), 6000) : null;
        try {
          const res = await fetch('/api/license/status', {
            headers: { 'X-Device-Fingerprint': fp },
            signal: ctrl ? ctrl.signal : undefined
          });
          const data = await res.json();
          licensed = Boolean(data.licensed);
          licInfo = data;
        } finally {
          if (timer) clearTimeout(timer);
        }
      } catch (_) {}
      finally {
        const splashEl = document.getElementById('splashOverlay');
        if (splashEl) splashEl.style.display = 'none';
      }

      if (licensed) {
        await enterStudio(licInfo);
      } else {
        document.getElementById('authGate').style.display = 'grid';
        if (licInfo && licInfo.reason) {
          document.getElementById('gateErr').textContent = licInfo.reason;
        }
      }
      checkMandatoryUpdate(false);
      if (!window._updPollTimer) {
        window._updPollTimer = setInterval(() => checkMandatoryUpdate(false), 60000);
      }
    }

    async function checkMandatoryUpdate(manualCheck) {
      try {
        const res = await fetch('/api/app/update-status' + (manualCheck ? '?force=1' : ''));
        const data = await res.json();
        window._isDesktopApp = !!(data && data.can_restart);
        const stTxt = document.getElementById('setUpdateStatusText');
        if (data.update_available) {
          const modal = document.getElementById('mandatoryUpdateModal');
          const meta = document.getElementById('updateModalMeta');
          if (meta) {
            const verTag = data.remote_version ? ('v' + data.remote_version) : 'New Patch';
            const shaTag = data.remote_sha ? (' (' + data.remote_sha + ')') : '';
            meta.textContent = verTag + shaTag + ' — Mandatory Update Available';
          }
          if (modal) modal.style.display = 'grid';
          if (stTxt) stTxt.textContent = 'Update ready (' + (data.remote_version ? ('v' + data.remote_version + ' · ') : '') + (data.remote_sha || 'new') + ')';
        } else {
          if (stTxt) {
            const verLbl = data.local_version ? ('v' + data.local_version + ' · ') : '';
            stTxt.textContent = 'Up to date (' + verLbl + (data.local_sha || 'latest') + ')';
          }
          if (manualCheck) showToast('CineCut Studio is up to date.');
        }
      } catch (_) {}
    }

    async function applyMandatoryRestartUpdate() {
      const btn = document.getElementById('mandatoryUpdateBtn');
      const st = document.getElementById('updateModalStatus');
      if (btn) { btn.disabled = true; btn.textContent = 'Downloading update & restarting...'; }
      if (st) st.textContent = 'Applying sealed update package cleanly...';
      try {
        const res = await fetch('/api/app/restart-update', { method: 'POST' });
        const data = await res.json();
        if (data && data.managed) {
          if (st) st.textContent = 'Update applied! Relaunching CineCut Studio window...';
        } else {
          if (st) st.textContent = 'Update installed! Reloading studio...';
          setTimeout(() => window.location.reload(), 1600);
        }
      } catch (err) {
        if (st) st.textContent = 'Update error — please close and reopen CineCut Studio.';
        if (btn) { btn.disabled = false; btn.textContent = 'Restart to Update'; }
      }
    }

    async function submitGateLogin() {
      const name = document.getElementById('gateName').value.trim();
      const key = document.getElementById('gateKey').value.trim();
      const errEl = document.getElementById('gateErr');
      const btn = document.getElementById('gateSubmitBtn');
      if (!name || !key) {
        errEl.textContent = 'Enter both your Name and License Key / 10-digit PIN.';
        return;
      }
      errEl.textContent = '';
      if (btn) { btn.disabled = true; btn.textContent = 'Verifying...'; }
      try {
        const fp = await getClientFingerprint();
        const res = await fetch('/api/license/verify', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Device-Fingerprint': fp },
          body: JSON.stringify({
            name,
            license_key: key,
            fingerprint: fp,
            hostname: navigator.platform || 'Desktop App',
            os_platform: navigator.platform || 'Desktop'
          })
        });
        let data = {};
        try { data = await res.json(); } catch (_) {}
        if (!res.ok) {
          errEl.textContent = data.detail || ('Verification failed (' + res.status + ')');
          return;
        }
        errEl.textContent = '';
        await enterStudio({ account_name: name, license_key: data.order_id || key });
        document.getElementById('authGate').style.display = 'none';
      } catch (err) {
        errEl.textContent = 'Connection error: ' + (err && err.message ? err.message : String(err));
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = 'Continue to Studio'; }
      }
    }

    function goView(view) {
      const map = { create: 'viewCreate', saved: 'viewSaved', store: 'viewStore', account: 'viewAccount', settings: 'viewSettings' };
      const navMap = { create: 'navCreate', saved: 'navSaved', store: 'navStore', account: 'navAccount', settings: 'navSettings' };
      Object.entries(map).forEach(([k, id]) => {
        const vp = document.getElementById(id);
        const nb = document.getElementById(navMap[k]);
        if (vp) vp.classList.toggle('active', k === view);
        if (nb) nb.classList.toggle('active', k === view);
      });
      if (view === 'create') backToTemplatesLookbook();
      if (view === 'saved') loadSavedWorks();
      if (view === 'store' && !storeCatalog.length) loadStoreCatalog();
      if (view === 'account') renderAccountPanel();
      if (view === 'settings') loadSettingsInfo();
    }

    async function enterStudio(licInfo) {
      activeLicInfo = licInfo || {};
      document.getElementById('studioShell').style.display = 'block';
      if (licInfo && (licInfo.account_name || licInfo.license_key)) {
        document.getElementById('licOwnerBadge').textContent = licInfo.account_name || licInfo.license_key;
      }
      renderAccountPanel();
      await Promise.all([loadClips(), loadTemplates(), loadStoreCatalog(), loadSavedWorks(), checkAllPermissions(false)]);
      initDropzone();
      bindAutoPreviewControls();
      scheduleAutoPreview(true);
      if (!window._hbTimer) {
        window._hbTimer = setInterval(async () => {
          try {
            const fp = await getClientFingerprint();
            const r = await fetch('/api/license/heartbeat', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json', 'X-Device-Fingerprint': fp },
              body: JSON.stringify({ delta_seconds: 60, fingerprint: fp })
            });
            if (r.status === 401 || r.status === 403) {
              const d = await r.json();
              document.getElementById('studioShell').style.display = 'none';
              document.getElementById('authGate').style.display = 'grid';
              document.getElementById('gateErr').textContent = d.detail || 'Session ended. Please re-enter your license key.';
            }
          } catch (_) {}
        }, 60000);
      }
    }

    function renderAccountPanel() {
      document.getElementById('accNameVal').textContent = activeLicInfo.account_name || 'Creator';
      document.getElementById('accKeyVal').textContent = activeLicInfo.license_key || '-';
      const list = document.getElementById('accTemplatesList');
      if (!templates.length) {
        list.innerHTML = '<div>No unlocked templates loaded yet. Visit the Template Store to add packs.</div>';
        return;
      }
      list.innerHTML = templates.map(t => `
        <div style="display:flex; justify-content:space-between; align-items:center; padding:8px 10px; border:1px solid var(--border); border-radius:8px; background:var(--bg);">
          <span style="color:var(--text); font-weight:500;">${t.name}</span>
          <button type="button" class="btn btn-sm" onclick="selectTpl('${t.id}'); goView('create'); goStep(1);">Open</button>
        </div>
      `).join('');
    }

    async function loadStoreCatalog() {
      try {
        const res = await fetch('/api/store/catalog');
        const data = await res.json();
        storeCatalog = data.products || [];
        renderStoreCatalog();
      } catch (_) {}
    }

    function _ffPocketArtwork(kind) {
      if (kind === 'visualize') {
        return `
          <div class="ff-pocket">
            <div class="ff-art ff-art-l"><svg width="56" height="56" viewBox="0 0 64 64"><circle cx="32" cy="32" r="20" fill="none" stroke="#38bdf8" stroke-width="2"/><ellipse cx="32" cy="32" rx="20" ry="8" fill="none" stroke="#38bdf8" stroke-width="1.5" opacity="0.7"/></svg></div>
            <div class="ff-art ff-art-c"><svg width="58" height="58" viewBox="0 0 64 64"><polygon points="32,12 52,24 52,44 32,54 12,44 12,24" fill="none" stroke="#f97316" stroke-width="2.5"/><line x1="32" y1="33" x2="32" y2="54" stroke="#f97316" stroke-width="2"/><line x1="32" y1="33" x2="52" y2="24" stroke="#f97316" stroke-width="2"/><line x1="32" y1="33" x2="12" y2="24" stroke="#f97316" stroke-width="2"/></svg></div>
            <div class="ff-art ff-art-r"><svg width="56" height="56" viewBox="0 0 64 64"><path d="M12 40 L24 28 L38 36 L52 18" fill="none" stroke="#34d399" stroke-width="2.5" stroke-linecap="round"/><circle cx="52" cy="18" r="3.5" fill="#34d399"/></svg></div>
          </div>`;
      }
      if (kind === 'qwen_svg') {
        return `
          <div class="ff-pocket">
            <div class="ff-art ff-art-l"><svg width="56" height="56" viewBox="0 0 64 64"><circle cx="32" cy="30" r="18" fill="#f59e0b" opacity="0.85"/><path d="M10 48 Q32 24 54 48" stroke="#fafafa" stroke-width="2.5" fill="none"/></svg></div>
            <div class="ff-art ff-art-c"><svg width="58" height="58" viewBox="0 0 64 64"><rect x="14" y="14" width="36" height="36" rx="10" fill="none" stroke="#fbbf24" stroke-width="2.5"/><circle cx="32" cy="32" r="9" fill="#fafafa" opacity="0.9"/></svg></div>
            <div class="ff-art ff-art-r"><svg width="56" height="56" viewBox="0 0 64 64"><polygon points="32,12 52,48 12,48" fill="none" stroke="#38bdf8" stroke-width="2.5"/></svg></div>
          </div>`;
      }
      if (kind === 'movie_review') {
        return `
          <div class="ff-pocket">
            <div class="ff-art ff-art-l"><svg width="56" height="56" viewBox="0 0 64 64"><rect x="12" y="16" width="40" height="30" rx="6" fill="none" stroke="#f87171" stroke-width="2.5"/><polygon points="28,25 40,31 28,37" fill="#f87171"/></svg></div>
            <div class="ff-art ff-art-c"><svg width="58" height="58" viewBox="0 0 64 64"><circle cx="32" cy="24" r="9" fill="#fafafa" opacity="0.85"/><path d="M16 50 C18 36 46 36 48 50" fill="#fafafa" opacity="0.45"/></svg></div>
            <div class="ff-art ff-art-r"><svg width="56" height="56" viewBox="0 0 64 64"><path d="M14 36 L24 22 L34 38 L44 18 L52 34" fill="none" stroke="#fbbf24" stroke-width="2.5" stroke-linecap="round"/></svg></div>
          </div>`;
      }
      return `
        <div class="ff-pocket">
          <div class="ff-art ff-art-l"><svg width="56" height="56" viewBox="0 0 64 64"><rect x="12" y="14" width="40" height="36" rx="5" fill="none" stroke="#94a3b8" stroke-width="2"/><line x1="20" y1="14" x2="20" y2="50" stroke="#94a3b8" stroke-width="2"/><line x1="44" y1="14" x2="44" y2="50" stroke="#94a3b8" stroke-width="2"/></svg></div>
          <div class="ff-art ff-art-c"><svg width="58" height="58" viewBox="0 0 64 64"><circle cx="32" cy="30" r="15" fill="#fbbf24" opacity="0.82"/><polygon points="28,23 40,30 28,37" fill="#09090b"/></svg></div>
          <div class="ff-art ff-art-r"><svg width="56" height="56" viewBox="0 0 64 64"><path d="M12 36 Q20 18 28 36 T44 36 T54 36" fill="none" stroke="#a78bfa" stroke-width="2.5" stroke-linecap="round"/></svg></div>
        </div>`;
    }

    function renderStoreCatalog() {
      const grid = document.getElementById('inAppStoreGrid');
      if (!grid) return;
      const q = (document.getElementById('storeSearch').value || '').trim().toLowerCase();
      const unlockedIds = new Set(templates.map(t => t.id));
      const items = storeCatalog.filter(p => !q || (p.name + ' ' + p.tagline).toLowerCase().includes(q));
      grid.innerHTML = items.map((p, idx) => {
        const owned = (p.template_ids || []).every(id => unlockedIds.has(id));
        const cnt = (p.template_ids || []).length || 1;
        const artKind = (p.template_ids || []).includes('tpl_visualize_studio') ? 'visualize' : ((p.template_ids || []).includes('tpl_qwen_svg_studio') ? 'qwen_svg' : ((p.template_ids || []).includes('tpl_movie_review_troll') ? 'movie_review' : 'movie_recap'));
        return `
          <div class="ff-folder ${owned ? 'active' : ''}" onmousemove="ffTilt(event, this)" onmouseleave="ffReset(this)">
            <div class="ff-shell">
              <div class="ff-tab">${p.badge || 'PACK'} &bull; 0${idx + 1}</div>
              <div class="ff-clip"></div>
              <div class="ff-back">
                ${_ffPocketArtwork(artKind)}
                <div class="ff-front" style="display:flex; flex-direction:column; justify-content:space-between; min-height:175px;">
                  <div>
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
                      <div class="ff-title" style="font-size:15px;">${p.name}</div>
                      ${owned ? '<span class="badge" style="color:var(--green); border-color:rgba(34,197,94,0.45);">Unlocked</span>' : ''}
                    </div>
                    <div class="ff-desc">${p.tagline}</div>
                  </div>
                  <div style="margin-top:12px;">
                    <div class="ff-meta" style="margin-top:0; margin-bottom:10px;">
                      <span>PRICE: N/A</span>
                      <span>${cnt} WORKFLOW${cnt > 1 ? 'S' : ''}</span>
                    </div>
                    ${owned
                      ? `<button type="button" class="btn btn-primary btn-sm" style="width:100%;" onclick="event.stopPropagation(); goView('create')">Open in Templates</button>`
                      : `<button type="button" class="btn btn-sm" style="width:100%;" onclick="event.stopPropagation(); buyTemplateInApp('${p.id}')">Enter License Key</button>`
                    }
                  </div>
                </div>
              </div>
            </div>
          </div>
        `;
      }).join('');
    }

    async function buyTemplateInApp(productId) {
      const inp = document.getElementById('storeRedeemKey');
      if (inp) { inp.focus(); inp.scrollIntoView({ behavior: 'smooth', block: 'center' }); }
      showToast('Pricing is N/A (not decided yet) — enter a License Key above to unlock.');
    }

    async function redeemLicenseInStore(forcedKey) {
      const key = (forcedKey || document.getElementById('storeRedeemKey').value || '').trim();
      const name = activeLicInfo.account_name || document.getElementById('gateName').value.trim() || 'Creator';
      if (!key) { showToast('Enter a license key first.'); return; }
      try {
        const fp = await getClientFingerprint();
        const res = await fetch('/api/license/verify', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Device-Fingerprint': fp },
          body: JSON.stringify({ name, license_key: key, fingerprint: fp, hostname: navigator.platform || 'Desktop App', os_platform: navigator.platform || 'Desktop' })
        });
        const data = await res.json();
        if (!res.ok) { showToast(data.detail || 'Could not apply license key'); return; }
        activeLicInfo = { account_name: name, license_key: data.order_id || key };
        await loadTemplates();
        renderStoreCatalog();
        renderAccountPanel();
        showToast('Templates updated from license key!');
      } catch (err) {
        showToast('Error applying license key: ' + (err && err.message ? err.message : err));
      }
    }
    const redeemCertificateInStore = redeemLicenseInStore;

    async function loadSettingsInfo() {
      try {
        const [appRes, savesRes] = await Promise.all([fetch('/api/app/latest'), fetch('/api/studio/saves')]);
        const data = await appRes.json();
        const savesData = await savesRes.json();
        if (data.version) document.getElementById('setAppVersion').textContent = data.version;
        if (savesData.export_dir) {
          const el = document.getElementById('setExportDirText');
          if (el) el.textContent = savesData.export_dir;
        }
      } catch (_) {}
      await checkAllPermissions(false);
    }

    async function loadSavedWorks() {
      try {
        const res = await fetch('/api/studio/saves');
        const data = await res.json();
        const banner = document.getElementById('savedFolderBanner');
        const setEl = document.getElementById('setExportDirText');
        if (banner && data.export_dir) banner.textContent = data.export_dir;
        if (setEl && data.export_dir) setEl.textContent = data.export_dir;
        const grid = document.getElementById('savedWorksGrid');
        if (!grid) return;
        const works = data.works || [];
        window._savedWorksList = works;
        if (!works.length) {
          grid.innerHTML = `<div class="card" style="grid-column:1/-1; color:var(--muted); font-size:13px;">No saved renders yet. Your exported videos will automatically appear here and inside <code>${data.export_dir || 'Downloads/CineCut Studio'}</code>.</div>`;
          return;
        }
        grid.innerHTML = works.map((w, idx) => `
          <div class="ff-folder" onmousemove="ffTilt(event, this)" onmouseleave="ffReset(this)">
            <div class="ff-shell">
              <div class="ff-tab">${(w.template_name || 'PROJECT').slice(0, 14).toUpperCase()} &bull; ${w.duration || 0}s</div>
              <div class="ff-clip"></div>
              <div class="ff-back">
                ${_ffPocketArtwork((w.template_name || '').toLowerCase().includes('svg') ? 'qwen_svg' : 'movie_recap')}
                <div class="ff-front" style="display:flex; flex-direction:column; gap:10px;">
                  <div style="display:flex; justify-content:space-between; gap:8px; align-items:center;">
                    <strong class="ff-title" style="font-size:14.5px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${w.title || w.filename}</strong>
                    <span class="badge mono">${w.duration || 0}s &bull; ${w.size_mb || 0} MB</span>
                  </div>
                  <video controls preload="metadata" src="${w.video_url}" onclick="event.stopPropagation()" style="width:100%; max-height:195px; border-radius:9px; background:#000; border:1px solid rgba(255,255,255,0.08);"></video>
                  <div style="font-size:10.5px; color:var(--green); background:rgba(0,0,0,0.45); border:1px solid var(--border); padding:6px 8px; border-radius:7px; word-break:break-all; font-family:var(--font-mono);">
                    Saved at: ${w.saved_path}
                  </div>
                  <div style="display:flex; gap:6px; flex-wrap:wrap;">
                    <button type="button" class="btn btn-primary btn-sm" onclick="event.stopPropagation(); saveWorkByIdx(${idx}, true)">Save Copy As...</button>
                    <button type="button" class="btn btn-sm" onclick="event.stopPropagation(); openWorkByIdx(${idx})">Open Folder</button>
                  </div>
                  <div id="savedMsg_${idx}" style="font-size:11.5px; color:var(--green);"></div>
                </div>
              </div>
            </div>
          </div>
        `).join('');
      } catch (_) {}
    }

    function saveWorkByIdx(idx, chooseFolder) {
      const w = (window._savedWorksList || [])[idx];
      if (!w) return;
      saveOutputToPC(w.filename || '', w.download_url || '', !!chooseFolder, 'savedMsg_' + idx);
    }

    function openWorkByIdx(idx) {
      const w = (window._savedWorksList || [])[idx];
      if (!w) return;
      openSavedFolder(w.saved_path || '', w.filename || '');
    }

    async function changeExportFolder() {
      try {
        const res = await fetch('/api/studio/saves/export-dir', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ pick: true })
        });
        const data = await res.json();
        if (data.status === 'success' && data.export_dir) {
          const banner = document.getElementById('savedFolderBanner');
          const setEl = document.getElementById('setExportDirText');
          if (banner) banner.textContent = data.export_dir;
          if (setEl) setEl.textContent = data.export_dir;
          showToast('Save folder updated to: ' + data.export_dir);
        }
      } catch (_) {}
    }

    async function openSavedFolder(savedPath, filename) {
      try {
        const res = await fetch('/api/studio/saves/open-folder', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ path: savedPath || '', filename: filename || '' })
        });
        const data = await res.json();
        if (res.ok) showToast('Opened: ' + (data.opened || 'Save Folder'));
      } catch (_) {}
    }

    async function saveOutputToPC(filename, downloadUrl, chooseFolder, msgElId) {
      const msgEl = msgElId ? document.getElementById(msgElId) : null;
      try {
        const res = await fetch('/api/studio/saves/download', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ filename, choose_folder: !!chooseFolder })
        });
        const data = await res.json();
        if (data.status === 'cancelled') return;
        if (res.ok && data.saved_path) {
          if (msgEl) msgEl.textContent = 'Saved to: ' + data.saved_path;
          showToast('Video saved to: ' + data.saved_path);
          loadSavedWorks();
          if (!window._isDesktopApp && !chooseFolder && downloadUrl) {
            const a = document.createElement('a');
            a.href = downloadUrl;
            a.download = filename || 'CineCut-Output.mp4';
            document.body.appendChild(a);
            a.click();
            a.remove();
          }
          return;
        }
      } catch (_) {}
      if (downloadUrl) {
        window.open(downloadUrl, '_blank');
      }
    }

    function initDropzone() {
      const dz = document.getElementById('dropzone');
      if (!dz || dz.dataset.bound) return;
      dz.dataset.bound = '1';
      ['dragenter', 'dragover'].forEach(ev => dz.addEventListener(ev, e => {
        e.preventDefault(); e.stopPropagation();
        dz.classList.add('drag-active');
      }));
      ['dragleave', 'drop'].forEach(ev => dz.addEventListener(ev, e => {
        e.preventDefault(); e.stopPropagation();
        dz.classList.remove('drag-active');
      }));
      dz.addEventListener('drop', e => {
        const files = e.dataTransfer && e.dataTransfer.files;
        if (files && files.length) uploadClips(files);
      });
    }

    function _parseInputLinks() {
      const raw = (document.getElementById('sourceLinkInput').value || '').trim();
      if (!raw) return [];
      return raw.split(/[\\r\\n]+/).map(s => s.trim()).filter(Boolean);
    }

    function updatePastedLinksHint() {
      const links = _parseInputLinks();
      const st = document.getElementById('linkImportStatus');
      if (!st) return;
      if (links.length) {
        st.style.color = 'var(--green)';
        st.textContent = `${links.length} link(s) queued — click Next directly (downloads automatically on Render).`;
      } else {
        st.style.color = 'var(--muted)';
        st.textContent = '';
      }
    }

    async function pasteLinksFromClipboard() {
      try {
        const txt = await navigator.clipboard.readText();
        if (txt && txt.trim()) {
          const box = document.getElementById('sourceLinkInput');
          box.value = box.value.trim() ? (box.value.trim() + '\\n' + txt.trim()) : txt.trim();
          updatePastedLinksHint();
          showToast('Link pasted & queued.');
        }
      } catch (_) {
        showToast('Allow clipboard permission or press Cmd/Ctrl+V inside the link box.');
      }
    }

    async function importLinksToClips() {
      const links = _parseInputLinks();
      const st = document.getElementById('linkImportStatus');
      if (!links.length) { showToast('Paste at least one link first.'); return; }
      let okCount = 0;
      for (let i = 0; i < links.length; i++) {
        const u = links[i];
        st.style.color = 'var(--muted)';
        st.textContent = `Checking & importing (${i + 1}/${links.length})...`;
        try {
          const chk = await fetch('/api/studio/check-media-url', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url_or_query: u })
          });
          const chkData = await chk.json();
          if (!chk.ok) {
            st.style.color = 'var(--red)';
            st.textContent = chkData.detail || 'Rejected link.';
            showToast(chkData.detail || 'Link rejected');
            return;
          }
          st.textContent = `Downloading link (${i + 1}/${links.length})...`;
          const res = await fetch('/api/studio/import-media-url', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url_or_query: u, folder: 'Imported Links' })
          });
          const data = await res.json();
          if (!res.ok) {
            st.style.color = 'var(--red)';
            st.textContent = data.detail || 'Download failed';
            showToast(data.detail || 'Download failed');
            return;
          }
          if (data.file && data.file.name) selectedClips.add(data.file.name);
          okCount += 1;
        } catch (err) {
          st.style.color = 'var(--red)';
          st.textContent = 'Import error: ' + err;
          return;
        }
      }
      await loadClips();
      scheduleAutoPreview(true);
      st.style.color = 'var(--green)';
      st.textContent = `Imported ${okCount} clip(s) into your list.`;
      document.getElementById('sourceLinkInput').value = '';
      showToast(`Imported ${okCount} clip(s)!`);
    }

    async function downloadPublicDriveInBrowser() {
      const links = _parseInputLinks();
      const st = document.getElementById('linkImportStatus');
      if (!links.length) { showToast('Paste a Google Drive link first.'); return; }
      const target = links[0];
      st.style.color = 'var(--muted)';
      st.textContent = 'Checking Google Drive visibility...';
      const chk = await fetch('/api/studio/check-media-url', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url_or_query: target })
      });
      const data = await chk.json();
      if (!chk.ok) {
        st.style.color = 'var(--red)';
        st.textContent = data.detail || 'Private Google Drive links are rejected.';
        showToast(data.detail || 'Private link rejected');
        return;
      }
      const dlUrl = data.direct_browser_url || target;
      st.style.color = 'var(--green)';
      st.textContent = 'Public link verified! Downloading via browser — drop saved file above.';
      window.open(dlUrl, '_blank', 'noopener');
    }

    async function checkAllPermissions(askUser) {
      const box = document.getElementById('permsList');
      const banner = document.getElementById('step2PermBanner');
      try {
        const endpoint = askUser ? '/api/system/permissions/request' : '/api/system/permissions';
        const res = await fetch(endpoint, { method: askUser ? 'POST' : 'GET' });
        const sys = await res.json();
        const items = [...(sys.permissions || [])];

        let notifSt = ('Notification' in window) ? Notification.permission : 'granted';
        if (askUser && 'Notification' in window && Notification.permission === 'default') {
          try { notifSt = await Notification.requestPermission(); } catch (_) {}
        }
        items.push({
          id: 'browser_notifications',
          label: 'Render Completion Notifications',
          description: 'Sends a desktop notification when long exports finish rendering.',
          status: notifSt === 'granted' ? 'granted' : (notifSt === 'denied' ? 'denied' : 'needs_prompt'),
          hint: notifSt === 'denied' ? 'Enable notifications for this app/localhost in your browser settings.' : ''
        });

        let clipSt = 'needs_prompt';
        try {
          if (navigator.permissions && navigator.permissions.query) {
            const p = await navigator.permissions.query({ name: 'clipboard-read' });
            clipSt = p.state === 'granted' ? 'granted' : (p.state === 'denied' ? 'denied' : 'needs_prompt');
          }
        } catch (_) { clipSt = 'granted'; }
        items.push({
          id: 'clipboard_access',
          label: 'Clipboard Quick-Paste Permission',
          description: 'Lets the Paste Link button read copied YouTube or Drive URLs directly.',
          status: clipSt,
          hint: clipSt === 'denied' ? 'Allow clipboard access in browser site permissions or paste with Cmd/Ctrl+V.' : ''
        });

        const osIssues = (sys.permissions || []).some(i => i.status !== 'granted');
        if (banner) {
          banner.style.display = osIssues ? 'flex' : 'none';
        }
        if (box) {
          box.innerHTML = items.map(i => `
            <div style="padding:10px 12px; border:1px solid var(--border); border-radius:9px; background:var(--bg); display:flex; justify-content:space-between; align-items:flex-start; gap:12px;">
              <div>
                <div style="font-weight:600; color:var(--text);">${i.label}</div>
                <div style="font-size:12px; color:var(--muted); margin-top:2px;">${i.description}</div>
                ${i.hint ? `<div style="font-size:11.5px; color:var(--red); margin-top:4px;">${i.hint}</div>` : ''}
              </div>
              <span class="perm-pill ${i.status === 'granted' ? 'perm-ok' : 'perm-warn'}">
                ${i.status === 'granted' ? 'Granted' : (i.status === 'denied' ? 'Blocked' : 'Ask')}
              </span>
            </div>
          `).join('');
        }
      } catch (_) {}
    }

    async function requestAllPermissions() {
      showToast('Checking & requesting PC and browser permissions...');
      await checkAllPermissions(true);
      showToast('Permissions updated.');
    }

    async function logoutStudio() {
      await fetch('/api/license/logout', { method: 'POST' });
      document.getElementById('studioShell').style.display = 'none';
      document.getElementById('authGate').style.display = 'grid';
    }

    async function loadClips() {
      const res = await fetch('/api/studio/clips');
      const data = await res.json();
      allClips = (data.files || []).filter(f => f.media_type === 'video' || f.media_type === 'audio' || (f.name || '').match(/\\.(mp4|mov|mkv|webm|avi|m4v|mp3|wav|m4a)$/i));
      const validNames = new Set(allClips.map(f => f.name));
      Array.from(selectedClips).forEach(n => { if (!validNames.has(n)) selectedClips.delete(n); });
      renderClips();
    }

    function renderClips() {
      const box = document.getElementById('clipsGrid');
      const annSel = document.getElementById('recapAnnouncerClip');
      const prevAnn = annSel ? annSel.value : '';
      if (annSel) {
        annSel.innerHTML = '<option value="">Auto-detect (2nd clip, merged dub, or audio file)</option>' +
          allClips.map(f => `<option value="${f.name.replace(/"/g, '&quot;')}">${f.name} (${Math.round(f.duration || 0)}s)</option>`).join('');
        if (prevAnn && allClips.some(f => f.name === prevAnn)) annSel.value = prevAnn;
      }
      ['trollAnnouncerClipSel', 'trollMovieClipSel'].forEach(selId => {
        const sEl = document.getElementById(selId);
        if (!sEl) return;
        const prev = sEl.value;
        const baseOpt = selId === 'trollAnnouncerClipSel'
          ? '<option value="">None / Use Link or AI Voice</option>'
          : '<option value="">Auto-search Trailer (or choose clip)</option>';
        sEl.innerHTML = baseOpt + allClips.map(f => `<option value="${f.name.replace(/"/g, '&quot;')}">${f.name} (${Math.round(f.duration || 0)}s)</option>`).join('');
        if (prev && allClips.some(f => f.name === prev)) sEl.value = prev;
      });
      document.getElementById('selCountLabel').textContent = `${selectedClips.size} clip(s) selected`;
      if (!allClips.length) {
        box.style.display = 'none';
        box.innerHTML = '';
        return;
      }
      box.style.display = 'grid';
      box.innerHTML = allClips.map(f => {
        const on = selectedClips.has(f.name);
        const enc = encodeURIComponent(f.name);
        const escHtml = f.name.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
        return `
          <div class="clip-chip ${on ? 'selected' : ''}" onclick="toggleClip(decodeURIComponent('${enc}'))">
            <button type="button" class="clip-del-btn" title="Remove clip" onclick="deleteSingleClip(decodeURIComponent('${enc}'), event)">&times;</button>
            <div class="clip-name">${escHtml}</div>
            <div class="clip-meta">${Math.round(f.duration || 0)}s</div>
          </div>
        `;
      }).join('');
    }

    function toggleClip(name) {
      if (selectedClips.has(name)) selectedClips.delete(name);
      else selectedClips.add(name);
      renderClips();
      refreshStep2Gate(false);
      scheduleAutoPreview(true);
    }

    async function deleteSingleClip(name, ev) {
      if (ev) ev.stopPropagation();
      selectedClips.delete(name);
      allClips = allClips.filter(f => f.name !== name);
      renderClips();
      refreshStep2Gate(false);
      try {
        await fetch('/api/studio/clips/' + encodeURIComponent(name), { method: 'DELETE' });
      } catch (_) {}
      scheduleAutoPreview(true);
    }

    async function clearSelectedClips() {
      const visibleNames = allClips.map(f => f.name);
      selectedClips.clear();
      allClips = [];
      renderClips();
      refreshStep2Gate(false);
      try {
        await fetch('/api/studio/clips/clear', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ names: visibleNames })
        });
      } catch (_) {}
      const img = document.getElementById('previewFrameImg');
      if (img) { img.removeAttribute('src'); img.style.display = 'none'; }
      scheduleAutoPreview(true);
      showToast('Clips cleared.');
    }

    async function uploadTrollSlotClip(slotKind, fileList) {
      if (!fileList || !fileList.length) return;
      const fd = new FormData();
      fd.append('files', fileList[0]);
      showToast(`Uploading ${slotKind === 'announcer' ? 'Announcer' : 'Movie'} clip...`);
      const res = await fetch('/api/editor/upload-multiple', { method: 'POST', body: fd });
      if (res.ok) {
        const data = await res.json();
        const item = (data.uploaded || [])[0];
        const fname = item ? (typeof item === 'string' ? item : item.name) : '';
        await loadClips();
        const selId = (slotKind === 'announcer') ? 'trollAnnouncerClipSel' : 'trollMovieClipSel';
        const sel = document.getElementById(selId);
        if (sel && fname) sel.value = fname;
        refreshStep2Gate(false);
        scheduleAutoPreview(true);
        showToast(`${slotKind === 'announcer' ? 'Announcer' : 'Movie'} clip ready!`);
      } else {
        showToast('Upload failed.');
      }
    }

    function clearTrollSlot(slotKind) {
      const sel = document.getElementById(slotKind === 'announcer' ? 'trollAnnouncerClipSel' : 'trollMovieClipSel');
      const urlEl = document.getElementById(slotKind === 'announcer' ? 'trollAnnouncerUrlInput' : 'trailerLinkInput');
      if (sel) sel.value = '';
      if (urlEl) urlEl.value = '';
      refreshStep2Gate(false);
      scheduleAutoPreview(true);
    }

    async function pasteIntoField(inputId) {
      try {
        const txt = await navigator.clipboard.readText();
        const el = document.getElementById(inputId);
        if (el && txt && txt.trim()) {
          el.value = txt.trim();
          refreshStep2Gate(false);
          scheduleAutoPreview(true);
          showToast('Pasted link!');
        }
      } catch (_) {
        showToast('Allow clipboard access or paste with Cmd/Ctrl+V.');
      }
    }

    async function uploadClips(fileList) {
      if (!fileList || !fileList.length) return;
      const fd = new FormData();
      for (const f of fileList) fd.append('files', f);
      showToast(`Uploading ${fileList.length} clip(s)...`);
      const res = await fetch('/api/editor/upload-multiple', { method: 'POST', body: fd });
      if (res.ok) {
        const data = await res.json();
        (data.uploaded || []).forEach(u => selectedClips.add(typeof u === 'string' ? u : u.name));
        await loadClips();
        scheduleAutoPreview(true);
        showToast(`Added ${(data.uploaded || []).length} clip(s)!`);
      } else {
        showToast('Upload failed.');
      }
    }

    async function loadTemplates() {
      const res = await fetch('/api/studio/templates');
      const data = await res.json();
      templates = data.templates || [];
      if (templates.length && !templates.some(t => t.id === activeTplId)) {
        activeTplId = templates[0].id;
      }
      renderTemplates();
      renderAccountPanel();
      renderStoreCatalog();
    }

    function openTemplateStudio(tid) {
      selectTpl(tid);
      const lb = document.getElementById('templatesLookbookPane');
      const wb = document.getElementById('templateStudioWorkbench');
      if (lb) lb.style.display = 'none';
      if (wb) wb.style.display = 'block';
      goStep(2);
      const t = templates.find(x => x.id === tid);
      if (t && t.template_type === 'qwen_svg') {
        initQwenSvgView();
      } else if (t && t.template_type === 'visualize') {
        initVisualizeView();
      } else {
        scheduleAutoPreview(true);
      }
    }

    function backToTemplatesLookbook() {
      const lb = document.getElementById('templatesLookbookPane');
      const wb = document.getElementById('templateStudioWorkbench');
      if (wb) wb.style.display = 'none';
      if (lb) lb.style.display = 'block';
    }

    function renderTemplates() {
      const box = document.getElementById('tplCardsBox');
      box.innerHTML = templates.map((t, idx) => {
        const ttype = t.template_type || 'movie_recap';
        const badgeTxt = ttype === 'visualize' ? 'VISUALIZE 3D' : (ttype === 'qwen_svg' ? 'QWEN-SVG 1.5B' : (ttype === 'movie_recap' ? 'MOVIE RECAP' : 'MOVIE REVIEW'));
        const tabLabel = ttype === 'visualize' ? `0${idx + 1} · VISUALIZE` : (ttype === 'qwen_svg' ? `0${idx + 1} · SVG AI` : (ttype === 'movie_recap' ? `0${idx + 1} · RECAP` : `0${idx + 1} · TROLLS`));
        const activeCls = t.id === activeTplId ? 'active' : '';
        return `
          <button type="button" class="ff-folder ${activeCls}" onclick="openTemplateStudio('${t.id}')" onmousemove="ffTilt(event, this)" onmouseleave="ffReset(this)">
            <div class="ff-shell">
              <div class="ff-tab">${tabLabel}</div>
              <div class="ff-clip"></div>
              <div class="ff-back">
                ${_ffPocketArtwork(ttype)}
                <div class="ff-front">
                  <div class="ff-title">${t.name}</div>
                  <div class="ff-desc">${t.description || ''}</div>
                  <div class="ff-meta">
                    <span>${badgeTxt}</span>
                    <span>Open Studio &rarr;</span>
                  </div>
                </div>
              </div>
            </div>
          </button>
        `;
      }).join('');
      applySelectedTemplateUI();
    }

    function selectTpl(tid) {
      activeTplId = tid;
      renderTemplates();
      scheduleAutoPreview(true);
    }

    function applySelectedTemplateUI() {
      const t = templates.find(x => x.id === activeTplId);
      if (!t) return;
      const ttype = t.template_type || 'movie_recap';
      const isRecap = (ttype === 'movie_recap');
      const isQwenSvg = (ttype === 'qwen_svg');
      const isViz = (ttype === 'visualize');
      const isStandalone = (isQwenSvg || isViz);
      const wbTitle = document.getElementById('wbTemplateTitle');
      const wbBadge = document.getElementById('wbTemplateBadge');
      if (wbTitle) wbTitle.textContent = t.name;
      if (wbBadge) wbBadge.textContent = isViz ? 'VISUALIZE 3D' : (isQwenSvg ? 'QWEN-SVG 1.5B' : (isRecap ? 'RECAP ENGINE' : 'TROLL STUDIO'));
      document.getElementById('tplExplainText').textContent = t.explanation || t.description || '';

      // Dynamically transform Step 2 & Right Preview Panel based on active template!
      if (document.getElementById('recapSourceWrap')) {
        document.getElementById('recapSourceWrap').style.display = isRecap ? 'block' : 'none';
      }
      if (document.getElementById('trollDualDeck')) {
        document.getElementById('trollDualDeck').style.display = (!isRecap && !isStandalone) ? 'grid' : 'none';
      }
      document.getElementById('recapOptionsPanel').style.display = isRecap ? 'block' : 'none';
      document.getElementById('reviewOptionsPanel').style.display = (!isRecap && !isStandalone) ? 'block' : 'none';
      if (document.getElementById('wbStepper')) {
        document.getElementById('wbStepper').style.display = isStandalone ? 'none' : 'grid';
      }
      if (document.getElementById('pane2Footer')) {
        document.getElementById('pane2Footer').style.display = isStandalone ? 'none' : 'flex';
      }
      if (document.getElementById('commonMovieMetaRow')) {
        document.getElementById('commonMovieMetaRow').style.display = isStandalone ? 'none' : 'grid';
      }
      if (document.getElementById('qsvgTemplatePanel')) {
        document.getElementById('qsvgTemplatePanel').style.display = isQwenSvg ? 'block' : 'none';
      }
      if (document.getElementById('visualizeTemplatePanel')) {
        document.getElementById('visualizeTemplatePanel').style.display = isViz ? 'block' : 'none';
      }
      if (document.getElementById('videoStageSection')) {
        document.getElementById('videoStageSection').style.display = isStandalone ? 'none' : 'block';
      }
      if (document.getElementById('qsvgLiveStageWrap')) {
        document.getElementById('qsvgLiveStageWrap').style.display = isQwenSvg ? 'flex' : 'none';
      }
      if (document.getElementById('visualizeStageWrap')) {
        document.getElementById('visualizeStageWrap').style.display = isViz ? 'flex' : 'none';
      }

      if (isViz) {
        initVisualizeView();
        document.getElementById('step2Heading').textContent = 'Visualize Interactive 3D & Explainer Studio';
        document.getElementById('step2Sub').textContent = 'Interactive 3D WebGL CAD engineering models & custom Engine C diagrams exported directly as step-by-step MP4 lessons.';
        if (document.getElementById('tab2Lbl')) document.getElementById('tab2Lbl').textContent = 'Model & Topic';
        if (document.getElementById('tab3Lbl')) document.getElementById('tab3Lbl').textContent = 'Interactive Export';
      } else if (isQwenSvg) {
        initQwenSvgView();
        document.getElementById('step2Heading').textContent = 'Qwen-SVG AI Studio';
        document.getElementById('step2Sub').textContent = 'Open-world visual research, live stroke-by-stroke SVG drawing, and video export at any timestamp length.';
        if (document.getElementById('tab2Lbl')) document.getElementById('tab2Lbl').textContent = 'Prompt & Visual Style';
        if (document.getElementById('tab3Lbl')) document.getElementById('tab3Lbl').textContent = 'Ratio & MP4 Render';
      } else {
        if (document.getElementById('tab2Lbl')) document.getElementById('tab2Lbl').textContent = 'Clips & Studio Config';
        if (document.getElementById('tab3Lbl')) document.getElementById('tab3Lbl').textContent = 'Captions & Export';
        toggleRecapAnnouncerBox();
        document.getElementById('step2Heading').textContent = isRecap
          ? 'Movie Source & Recap Engine Options'
          : 'Two-Clip Troll Studio (Announcer + Movie Clip)';
        document.getElementById('step2Sub').textContent = isRecap
          ? 'Movie Recap does not require an announcer clip — pick AI Narrator or supply your own voiceover.'
          : 'Upload or link Clip 1 (Announcer/Facecam) + Clip 2 (Movie/Trailer) with keyword & timestamp meme drops.';
        if (!isRecap) {
          onReviewNarratorChanged();
          refreshTrollVaultShelf();
        }
      }

      // Sync Step 3 defaults from selected template
      const defLang = t.language || 'te';
      document.getElementById('cfgLanguage').value = defLang;
      if (document.getElementById('recapScriptLang')) {
        document.getElementById('recapScriptLang').value = (defLang === 'auto' ? 'te' : defLang);
      }
      if (document.getElementById('recapNarratorMode') && isRecap) {
        const nm = t.narrator_mode || 'natural';
        document.getElementById('recapNarratorMode').value = (nm === 'ai_voiceover' ? 'ai_voiceover' : 'natural');
      }
      document.getElementById('cfgScript').value = t.script_style || 'native';
      const cpEl = document.getElementById('cfgPreset');
      const cpVal = ((document.getElementById('cfgCaptionsToggle') || {}).value === 'off') ? 'none' : ((cpEl && cpEl.dataset.userPicked) ? cpEl.value : (t.caption_preset || 'slumart'));
      if (cpEl) cpEl.value = cpVal;
      if (document.getElementById('cfgCaptionsToggle')) {
        document.getElementById('cfgCaptionsToggle').value = (cpVal === 'none') ? 'off' : 'on';
      }
      document.getElementById('cfgCapSize').value = String(t.caption_scale || '1.0');
      document.getElementById('cfgPos').value = t.caption_position || (isRecap ? 'bottom' : 'smart');
      document.getElementById('cfgAspect').value = t.aspect_ratio || '9:16';
      document.getElementById('cfgAudio').value = (t.music_track === 'none') ? 'none' : 'auto_smart';

      const secs = parseInt(t.target_duration || (isRecap ? 240 : 60), 10);
      const valEl = document.getElementById('cfgDurationVal');
      const unitEl = document.getElementById('cfgDurationUnit');
      const rValEl = document.getElementById('recapDurationVal');
      const rUnitEl = document.getElementById('recapDurationUnit');
      let dVal = secs;
      let dUnit = 'seconds';
      if (secs >= 3600 && secs % 3600 === 0) {
        dUnit = 'hours';
        dVal = secs / 3600;
      } else if (secs >= 120) {
        dUnit = 'minutes';
        dVal = Math.round((secs / 60) * 10) / 10;
      }
      if (valEl && unitEl) { unitEl.value = dUnit; valEl.value = dVal; }
      if (rValEl && rUnitEl) { rUnitEl.value = dVal; rUnitEl.value = dUnit; }
      renderInstantCaptionOverlay();
      updateScriptLockState();
      refreshStep2Gate(false);
    }

    function syncDurationInputs(source) {
      const s2v = document.getElementById('recapDurationVal');
      const s2u = document.getElementById('recapDurationUnit');
      const s3v = document.getElementById('cfgDurationVal');
      const s3u = document.getElementById('cfgDurationUnit');
      if (source === 'step2' && s2v && s2u && s3v && s3u) {
        s3v.value = s2v.value;
        s3u.value = s2u.value;
      } else if (source === 'step3' && s2v && s2u && s3v && s3u) {
        s2v.value = s3v.value;
        s2u.value = s3u.value;
      }
      invalidateStaleScriptIfChanged();
    }

    document.addEventListener('keydown', (ev) => {
      if (ev.code !== 'Space') return;
      const tag = (document.activeElement && document.activeElement.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
      const dubBox = document.getElementById('liveDubbingBox');
      if (dubBox && dubBox.style.display !== 'none') {
        ev.preventDefault();
        toggleDubVideoOnly();
      }
    });

    function _getTargetDurationSeconds() {
      const t = templates.find(x => x.id === activeTplId);
      if (t && t.template_type === 'visualize') {
        const vVal = parseFloat((document.getElementById('vizDurVal') || {}).value || '18') || 18;
        const vUnit = (document.getElementById('vizDurUnit') || {}).value || 'seconds';
        const vMult = vUnit === 'minutes' ? 60 : 1;
        return Math.max(4, Math.min(1800, Math.round(vVal * vMult)));
      }
      if (t && t.template_type === 'qwen_svg') {
        const qVal = parseFloat((document.getElementById('qsvgDurVal') || {}).value || '10') || 10;
        const qUnit = (document.getElementById('qsvgDurUnit') || {}).value || 'seconds';
        const qMult = qUnit === 'hours' ? 3600 : (qUnit === 'minutes' ? 60 : 1);
        return Math.max(2, Math.min(14400, Math.round(qVal * qMult)));
      }
      const rawVal = parseFloat((document.getElementById('cfgDurationVal') || {}).value || '60') || 60;
      const unit = (document.getElementById('cfgDurationUnit') || {}).value || 'seconds';
      const mult = unit === 'hours' ? 3600 : (unit === 'minutes' ? 60 : 1);
      return Math.max(15, Math.min(14400, Math.round(rawVal * mult)));
    }

    let generatedScriptData = null;
    let dubSessionId = 'dub_' + Math.random().toString(36).slice(2, 10);
    let dubTakes = [];
    let dubRecorder = null;
    let dubChunks = [];
    let dubStream = null;
    let dubRecording = false;
    let voiceCatalog = {
      natural: [
        { id: 'nat_srinivas', label: 'Srinivas (Real Human Male — Natural Spoken)' },
        { id: 'nat_bhavana', label: 'Bhavana (Real Human Female — Warm Host)' },
        { id: 'nat_karthik', label: 'Karthik (Real Human Male — Calm Storyteller)' },
        { id: 'nat_lakshmi', label: 'Lakshmi (Real Human Female — Clear Narration)' },
        { id: 'nat_pranay', label: 'Pranay (Real Human Male — Deep Cinema)' },
        { id: 'nat_sravani', label: 'Sravani (Real Human Female — Expressive)' }
      ],
      ai_voiceover: [
        { id: 'ai_recap_male', label: 'CineCut AI Recap Male (Mohan Studio)' },
        { id: 'ai_recap_female', label: 'CineCut AI Story Female (Shruti Studio)' },
        { id: 'ai_google_brisk', label: 'CineCut AI Brisk (Google Native)' },
        { id: 'ai_thriller_male', label: 'CineCut AI Thriller (Deep Mohan Tone)' },
        { id: 'ai_bright_female', label: 'CineCut AI Spark (Upbeat Shruti Female)' },
        { id: 'ai_express_male', label: 'CineCut AI Express (Fast Mohan Recap)' }
      ]
    };

    let customTrollCues = [];

    function renderCustomTrollCues() {
      const list = document.getElementById('customTrollCuesList');
      if (!list) return;
      if (!customTrollCues.length) {
        list.innerHTML = '';
        return;
      }
      list.innerHTML = customTrollCues.map((c, idx) => `
        <div class="troll-cue-row">
          <div><strong>At:</strong> ${(c.when || 'Auto Beat').replace(/</g, '&lt;')} &rarr; <strong>Meme:</strong> ${(c.query || '').replace(/</g, '&lt;')}</div>
          <button type="button" class="btn btn-sm" style="padding:2px 7px;" onclick="removeCustomTrollCue(${idx})">&times;</button>
        </div>
      `).join('');
    }

    function addCustomTrollCue() {
      const wEl = document.getElementById('cueWhenInput');
      const qEl = document.getElementById('cueQueryInput');
      const w = ((wEl && wEl.value) || '').trim();
      const q = ((qEl && qEl.value) || '').trim();
      if (!q && !w) {
        showToast('Enter scene/timestamp or specific meme/dialogue first.');
        return;
      }
      customTrollCues.push({ when: w || 'Best match beat', query: q || w, emotion: 'laugh' });
      if (wEl) wEl.value = '';
      if (qEl) qEl.value = '';
      renderCustomTrollCues();
      showToast('Added targeted troll cue!');
    }

    function removeCustomTrollCue(idx) {
      customTrollCues.splice(idx, 1);
      renderCustomTrollCues();
    }

    function collectTrollPrefs() {
      const celeb = ((document.getElementById('trollCeleb') || {}).value || '').trim();
      const movie = ((document.getElementById('trollMovie') || {}).value || '').trim();
      const sit = ((document.getElementById('trollSituation') || {}).value || '').trim();
      const era = ((document.getElementById('trollEra') || {}).value || 'any');
      const tType = ((document.getElementById('trollType') || {}).value || 'all');
      const tLang = ((document.getElementById('trollLanguage') || {}).value || 'auto');
      return {
        troll_language: tLang,
        troll_type: tType,
        troll_era: era,
        troll_celeb: celeb,
        troll_movie: movie,
        troll_situation: sit,
        custom_troll_cues: customTrollCues.slice(0, 8),
      };
    }

    async function scoutTargetedMemeNow() {
      const prefs = collectTrollPrefs();
      const cueTxt = (customTrollCues[0] && customTrollCues[0].query) || '';
      const q = prefs.troll_situation || cueTxt || prefs.troll_celeb || prefs.troll_movie;
      if (!q) {
        showToast('Enter a celebrity, movie, dialogue, or situation first.');
        return;
      }
      const btn = document.getElementById('btnScoutMeme');
      if (btn) { btn.disabled = true; btn.textContent = 'Finding Meme...'; }
      try {
        const res = await fetch('/api/studio/trolls/scout', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            query: cueTxt || prefs.troll_situation,
            celeb: prefs.troll_celeb,
            movie: prefs.troll_movie,
            era: prefs.troll_era,
            situation: prefs.troll_situation,
            troll_type: prefs.troll_type,
            language: prefs.troll_language === 'auto' ? ((document.getElementById('reviewScriptLang') || {}).value || 'all') : prefs.troll_language,
          })
        });
        const data = await res.json();
        if (res.ok && data.troll) {
          showToast('Cached meme ready: ' + (data.troll.title || 'Meme clip'));
          await refreshTrollVaultShelf(data.troll.url);
        } else {
          showToast(data.detail || 'No matching meme clip found right now.');
        }
      } catch (err) {
        showToast('Scout failed: ' + (err && err.message ? err.message : err));
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = 'Find & Cache Meme Clip'; }
      }
    }

    async function refreshTrollVaultShelf(autoplayUrl) {
      const shelf = document.getElementById('trollVaultShelf');
      const player = document.getElementById('trollMemePreviewPlayer');
      if (!shelf) return;
      try {
        const lang = (document.getElementById('trollLanguage') || {}).value || 'auto';
        const qLang = lang === 'auto' ? ((document.getElementById('reviewScriptLang') || {}).value || 'all') : lang;
        const r = await fetch('/api/studio/trolls?language=' + encodeURIComponent(qLang));
        const d = await r.json();
        const items = (d.trolls || []).slice(0, 14);
        shelf.innerHTML = items.map(it => {
          const titleEsc = (it.title || 'Meme').replace(/</g, '&lt;').replace(/"/g, '&quot;');
          const urlEsc = (it.url || '').replace(/"/g, '&quot;');
          return `<button type="button" class="btn btn-sm" style="font-size:11px; padding:4px 8px;" onclick="previewTrollMeme('${urlEsc}', '${titleEsc}')">${titleEsc}</button>`;
        }).join('') || '<span style="font-size:11.5px; color:var(--muted);">No cached memes yet — enter a celeb/dialogue above and click Find &amp; Cache Meme Clip.</span>';
        if (autoplayUrl && player) {
          player.src = autoplayUrl;
          player.style.display = 'block';
        }
      } catch (_) {}
    }

    function previewTrollMeme(url, title) {
      const player = document.getElementById('trollMemePreviewPlayer');
      if (player && url) {
        player.src = url;
        player.style.display = 'block';
        player.play().catch(() => {});
        showToast('Previewing meme: ' + (title || 'Clip'));
      }
    }

    function onReviewNarratorChanged() {
      const sel = document.getElementById('reviewNarratorMode');
      const vRow = document.getElementById('reviewVoiceRow');
      const annBadge = document.getElementById('trollAnnouncerStatusBadge');
      const m = sel ? sel.value : 'uploaded_announcer';
      if (vRow) vRow.style.display = (m === 'natural' || m === 'ai_voiceover') ? 'block' : 'none';
      if (annBadge) annBadge.textContent = (m === 'uploaded_announcer') ? 'Required (or switch to AI Voice)' : 'AI Voice Active (Optional)';
      populateVoiceDropdown();
      refreshStep2Gate(false);
    }

    function populateVoiceDropdown() {
      [
        { modeId: 'recapNarratorMode', wrapId: 'recapVoiceSelectWrap', selId: 'recapVoiceId' },
        { modeId: 'reviewNarratorMode', wrapId: 'reviewVoiceRow', selId: 'reviewVoiceId' }
      ].forEach(cfg => {
        const modeEl = document.getElementById(cfg.modeId);
        const vWrap = document.getElementById(cfg.wrapId);
        const vSel = document.getElementById(cfg.selId);
        if (!modeEl || !vSel || !vWrap) return;
        const m = modeEl.value || 'natural';
        if (m === 'natural' || m === 'ai_voiceover') {
          vWrap.style.display = 'block';
          const list = voiceCatalog[m] || voiceCatalog.natural;
          const prev = vSel.value;
          vSel.innerHTML = list.map(v => `<option value="${v.id}">${v.label}</option>`).join('');
          if (list.some(v => v.id === prev)) vSel.value = prev;
        } else {
          vWrap.style.display = 'none';
        }
      });
    }

    function onNarratorModeChanged() {
      toggleRecapAnnouncerBox();
      populateVoiceDropdown();
      refreshStep2Gate(false);
    }

    function toggleRecapAnnouncerBox() {
      const sel = document.getElementById('recapNarratorMode');
      const box = document.getElementById('recapAnnouncerBox');
      const dubBox = document.getElementById('liveDubbingBox');
      if (!sel) return;
      if (box) box.style.display = (sel.value === 'uploaded_announcer' || sel.value === 'live_dubbing') ? 'block' : 'none';
      if (dubBox) {
        const showDub = (sel.value === 'live_dubbing');
        dubBox.style.display = showDub ? 'block' : 'none';
        if (showDub) loadDubbingVideoSource();
      }
      populateVoiceDropdown();
    }

    function syncRecapScriptLang(val) {
      const cfgL = document.getElementById('cfgLanguage');
      const recL = document.getElementById('recapScriptLang');
      const revL = document.getElementById('reviewScriptLang');
      if (cfgL && val && cfgL.value !== val) cfgL.value = val;
      if (recL && val && val !== 'auto' && recL.value !== val) recL.value = val;
      if (revL && val && val !== 'auto' && revL.value !== val) revL.value = val;
      invalidateStaleScriptIfChanged();
      renderInstantCaptionOverlay();
    }

    async function previewSelectedVoice(panelKind) {
      const isRev = (panelKind === 'review');
      const mode = (document.getElementById(isRev ? 'reviewNarratorMode' : 'recapNarratorMode') || {}).value || 'natural';
      const voiceId = (document.getElementById(isRev ? 'reviewVoiceId' : 'recapVoiceId') || {}).value || '';
      const lang = (document.getElementById(isRev ? 'reviewScriptLang' : 'recapScriptLang') || document.getElementById('cfgLanguage') || {}).value || 'te';
      const btn = document.getElementById(isRev ? 'btnPreviewReviewVoice' : 'btnPreviewVoice');
      const aud = document.getElementById(isRev ? 'reviewVoiceSampleAudio' : 'voiceSampleAudio');
      if (btn) { btn.disabled = true; btn.textContent = 'Loading...'; }
      try {
        const res = await fetch('/api/studio/voice-preview', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ voice_mode: mode, voice_id: voiceId, language: lang })
        });
        const data = await res.json();
        if (res.ok && data.audio_url && aud) {
          aud.src = data.audio_url + '?t=' + Date.now();
          aud.style.display = 'block';
          aud.play().catch(() => {});
        } else {
          showToast(data.detail || 'Could not preview voice right now');
        }
      } catch (e) {
        showToast('Preview error: ' + (e.message || e));
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = 'Play Sample'; }
      }
    }

    function updateScriptLockState() {
      const sel = document.getElementById('recapNarratorMode');
      const badge = document.getElementById('scriptLockBadge');
      const ready = Boolean(generatedScriptData && Array.isArray(generatedScriptData.beats) && generatedScriptData.beats.length);
      if (badge) {
        badge.textContent = ready ? `Script Ready (${generatedScriptData.beats.length} scenes)` : 'Script Not Generated';
        badge.style.color = ready ? 'var(--green)' : 'var(--muted)';
        badge.style.borderColor = ready ? 'rgba(34,197,94,0.45)' : 'var(--border)';
      }
      if (sel) {
        ['teleprompter_captions', 'uploaded_announcer', 'live_dubbing'].forEach(optVal => {
          const opt = Array.from(sel.options).find(o => o.value === optVal);
          if (opt) {
            opt.disabled = !ready;
            if (optVal === 'teleprompter_captions') opt.textContent = ready ? 'Teleprompter Captions Only (No AI Voice)' : 'Teleprompter Captions Only (Generate Script First)';
            if (optVal === 'uploaded_announcer') opt.textContent = ready ? 'Manual Narration Upload (Unlocked)' : 'Manual Narration Upload (Generate Script First)';
            if (optVal === 'live_dubbing') opt.textContent = ready ? 'Live Teleprompter Dubbing Studio (Unlocked)' : 'Live Teleprompter Dubbing Studio (Generate Script First)';
          }
        });
        if (!ready && ['teleprompter_captions', 'uploaded_announcer', 'live_dubbing'].includes(sel.value)) {
          sel.value = 'natural';
          onNarratorModeChanged();
        }
      }
    }

    function formatTsShort(sec) {
      const s = Math.max(0, Math.round(Number(sec) || 0));
      return String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0');
    }

    function renderGeneratedScriptUI() {
      const box = document.getElementById('generatedScriptBox');
      const list = document.getElementById('scriptBeatList');
      const dlBtn = document.getElementById('btnDownloadScript');
      const metaEl = document.getElementById('scriptReadyMeta');
      if (!box || !list || !generatedScriptData || !generatedScriptData.beats) return;
      box.style.display = 'block';
      if (dlBtn) dlBtn.style.display = 'inline-flex';
      if (metaEl) {
        const srcs = Array.isArray(generatedScriptData.story_sources) ? generatedScriptData.story_sources : [];
        const estS = Number(generatedScriptData.estimated_duration_sec || 0);
        const durTag = estS > 10 ? ` · Est ~${formatTsShort(estS)}` : '';
        metaEl.textContent = srcs.length
          ? `Story + Scene Sync (${srcs.join(' + ')})${durTag} — Edit any scene line below, download (.txt / .srt), Save As, or Dub Live!`
          : `Script Ready${durTag} — Edit any scene line below, download (.txt / .srt), export Teleprompter Captions Only, or Dub Live!`;
      }
      list.innerHTML = generatedScriptData.beats.map((b, idx) => `
        <div class="script-beat-row" id="scriptBeatRow_${idx}">
          <div class="script-beat-meta">
            <span>Scene ${b.index} (${b.chapter_label || 'Scene'})</span>
            <span>${formatTsShort(b.scene_start)} &ndash; ${formatTsShort(b.scene_end)}</span>
          </div>
          <textarea class="input" rows="2" style="font-size:12px; padding:6px 8px;" onchange="updateBeatText(${idx}, this.value)">${String(b.narration || '').replace(/</g, '&lt;')}</textarea>
        </div>
      `).join('');
      updateScriptLockState();
      syncDubTeleprompter();
    }

    function updateBeatText(idx, val) {
      if (!generatedScriptData || !generatedScriptData.beats[idx]) return;
      generatedScriptData.beats[idx].narration = String(val || '').trim();
    }

    let lastMergedAudioUrl = '';

    function _inferMovieTitle() {
      const inp = document.getElementById('movieTitleInput');
      let nm = (inp && inp.value || '').trim();
      if (nm) return nm;
      const firstClip = Array.from(selectedClips)[0] || '';
      if (firstClip) {
        const clean = firstClip.replace(/\\.[^.]+$/, '').replace(/^(?:url_rev_|recap_)?[a-f0-9]{8,12}_/i, '').replace(/[._]+/g, ' ').trim();
        if (clean) {
          if (inp) inp.value = clean;
          return clean;
        }
      }
      return 'Movie';
    }

    let activeScriptJobId = null;
    let activeScriptPollTimer = null;
    let queuedScriptDownload = null;

    async function cancelActiveScriptJob() {
      const jid = activeScriptJobId;
      activeScriptJobId = null;
      queuedScriptDownload = null;
      if (activeScriptPollTimer) { clearInterval(activeScriptPollTimer); activeScriptPollTimer = null; }
      const btn = document.getElementById('btnGenerateScript');
      const msgEl = document.getElementById('scriptGenMsg');
      if (btn) { btn.disabled = false; btn.textContent = generatedScriptData ? 'Regenerate Script' : 'Generate AI Script'; }
      if (msgEl) msgEl.textContent = 'Script generation stopped.';
      if (jid) {
        try { await fetch('/api/studio/jobs/' + jid + '/cancel', { method: 'POST' }); } catch (_) {}
      }
      showToast('Script generation stopped.');
    }

    async function generateStep2Script(autoDownloadFmt, saveAsDialog) {
      const clips = Array.from(selectedClips);
      const links = _parseInputLinks();
      if (!clips.length && !links.length) {
        showToast('Upload a movie file or paste a video link first.');
        return;
      }
      // Single-flight guard: NEVER spawn duplicate concurrent script jobs when Download/Save As is clicked mid-generation!
      if (activeScriptJobId) {
        if (autoDownloadFmt) {
          queuedScriptDownload = { fmt: autoDownloadFmt, saveAs: Boolean(saveAsDialog) };
          showToast('Script is already generating — download will start once ready...');
        } else {
          showToast('Script generation already in progress...');
        }
        return;
      }
      if (autoDownloadFmt) {
        queuedScriptDownload = { fmt: autoDownloadFmt, saveAs: Boolean(saveAsDialog) };
      } else {
        queuedScriptDownload = null;
      }
      const movieNm = _inferMovieTitle();
      const btn = document.getElementById('btnGenerateScript');
      const wrap = document.getElementById('scriptGenStatusWrap');
      const msgEl = document.getElementById('scriptGenMsg');
      const pctEl = document.getElementById('scriptGenPct');
      const barEl = document.getElementById('scriptGenBar');
      if (btn) { btn.disabled = true; btn.textContent = 'Generating Script...'; }
      if (wrap) wrap.style.display = 'block';
      if (msgEl) msgEl.textContent = 'Analyzing video frames & story arc...';
      if (pctEl) pctEl.textContent = '5%';
      if (barEl) barEl.style.width = '5%';

      try {
        const fp = await getClientFingerprint();
        const res = await fetch('/api/studio/generate-script', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Device-Fingerprint': fp },
          body: JSON.stringify({
            clips,
            review_url: links[0] || '',
            review_urls: links,
            movie_name: movieNm,
            industry: (document.getElementById('movieIndustryInput') || {}).value.trim() || 'South Korea',
            release_year: (document.getElementById('movieYearInput') || {}).value.trim() || '2026',
            language: (document.getElementById('recapScriptLang') || {}).value || 'te',
            script_style: (document.getElementById('cfgScript') || {}).value || 'native',
            part_mode: (document.getElementById('recapPartMode') || {}).value || 'part1_cliffhanger',
            script_tone: (document.getElementById('recapScriptTone') || {}).value || 'viral_hook',
            lang_mix: (document.getElementById('recapLangMix') || {}).value || 'natural_mix',
            target_duration: _getTargetDurationSeconds(),
            enable_title_card: ((document.getElementById('recapOcrTitle') || {}).value === 'on'),
          })
        });
        const startData = await res.json();
        if (!res.ok || !startData.job_id) {
          throw new Error(startData.detail || 'Could not start script generation.');
        }
        const jid = startData.job_id;
        activeScriptJobId = jid;
        if (activeScriptPollTimer) { clearInterval(activeScriptPollTimer); activeScriptPollTimer = null; }
        let lastShownPct = 5;
        activeScriptPollTimer = setInterval(async () => {
          if (activeScriptJobId !== jid) {
            if (activeScriptPollTimer) { clearInterval(activeScriptPollTimer); activeScriptPollTimer = null; }
            return;
          }
          try {
            const jr = await fetch('/api/studio/jobs/' + jid);
            const jd = await jr.json();
            const job = jd.job || jd;
            if (activeScriptJobId !== jid) return;
            const rawPct = Number(job.progress_pct || 0);
            lastShownPct = Math.max(lastShownPct, rawPct);
            if (msgEl) msgEl.textContent = job.current_step || job.status;
            if (pctEl) pctEl.textContent = lastShownPct + '%';
            if (barEl) barEl.style.width = lastShownPct + '%';
            if (job.status === 'completed' && job.script_result) {
              clearInterval(activeScriptPollTimer);
              activeScriptPollTimer = null;
              activeScriptJobId = null;
              generatedScriptData = job.script_result;
              if (generatedScriptData) generatedScriptData._sig = _currentScriptSig();
              renderGeneratedScriptUI();
              if (btn) { btn.disabled = false; btn.textContent = 'Regenerate Script'; }
              showToast('Script ready! Download (.txt / .srt), Captions-Only, or Dub Live.');
              const qDl = queuedScriptDownload;
              queuedScriptDownload = null;
              if (qDl && qDl.fmt) downloadGeneratedScript(qDl.fmt, qDl.saveAs);
            } else if (job.status === 'failed' || job.status === 'cancelled') {
              clearInterval(activeScriptPollTimer);
              activeScriptPollTimer = null;
              activeScriptJobId = null;
              queuedScriptDownload = null;
              if (btn) { btn.disabled = false; btn.textContent = 'Generate AI Script'; }
              showToast(job.error || 'Script generation failed');
            }
          } catch (_) {}
        }, 750);
      } catch (err) {
        activeScriptJobId = null;
        queuedScriptDownload = null;
        if (btn) { btn.disabled = false; btn.textContent = 'Generate AI Script'; }
        showToast(err.message || 'Script error');
      }
    }

    let lastScriptSavedPath = '';

    async function revealExportedScript() {
      if (!lastScriptSavedPath) return;
      try {
        await fetch('/api/studio/saves/open-folder', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ path: lastScriptSavedPath })
        });
      } catch (_) {}
    }

    function _buildScriptExportPayload(fmt) {
      const modeFmt = (fmt === 'srt') ? 'srt' : 'txt';
      const movieNm = (_inferMovieTitle() || 'Movie').replace(/[^A-Za-z0-9_-]+/g, '_') || 'Movie';
      let outContent = '';
      if (modeFmt === 'srt') {
        const toSrtTs = (sec) => {
          const t = Math.max(0, Number(sec) || 0);
          const h = String(Math.floor(t / 3600)).padStart(2, '0');
          const m = String(Math.floor((t % 3600) / 60)).padStart(2, '0');
          const s = String(Math.floor(t % 60)).padStart(2, '0');
          return `${h}:${m}:${s},000`;
        };
        outContent = generatedScriptData.beats.map((b, i) =>
          `${i + 1}\\n${toSrtTs(b.scene_start)} --> ${toSrtTs(Math.max((Number(b.scene_start) || 0) + 1.5, Number(b.scene_end) || 5))}\\n${b.narration || ''}\\n`
        ).join('\\n');
      } else {
        const lines = [`${movieNm} — Timed Narration Script`, '====================================================', ''];
        generatedScriptData.beats.forEach(b => {
          lines.push(`Scene ${b.index} [${formatTsShort(b.scene_start)} - ${formatTsShort(b.scene_end)}] (${b.chapter_label || 'Scene'})`);
          lines.push(b.narration || '');
          if (b.is_cliffhanger && b.cta_narration) lines.push(`[CTA]: ${b.cta_narration}`);
          lines.push('');
        });
        outContent = lines.join('\\n');
      }
      return { modeFmt, fname: `${movieNm}_Narration_Script.${modeFmt}`, outContent };
    }

    async function copyGeneratedScript() {
      if (!generatedScriptData || !generatedScriptData.beats || !generatedScriptData.beats.length) {
        showToast('Generate AI Script first.');
        return;
      }
      const { outContent } = _buildScriptExportPayload('txt');
      try {
        await navigator.clipboard.writeText(outContent);
        showToast('Full narration script copied to clipboard!');
      } catch (_) {
        showToast('Use Download Script (.txt) or select text inside scenes.');
      }
    }

    function _triggerClientBlobDownload(filename, textContent) {
      try {
        const blob = new Blob(['\uFEFF' + textContent], { type: 'text/plain;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 4000);
      } catch (_) {}
    }

    async function downloadGeneratedScript(fmt, saveAsDialog) {
      if (!generatedScriptData || !generatedScriptData.beats || !generatedScriptData.beats.length) {
        generateStep2Script(fmt || 'txt', Boolean(saveAsDialog));
        return;
      }
      const { fname, outContent } = _buildScriptExportPayload(fmt);
      const stBox = document.getElementById('scriptExportStatus');
      const stTxt = document.getElementById('scriptExportPathTxt');
      try {
        const fp = await getClientFingerprint();
        const res = await fetch('/api/studio/script/export', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Device-Fingerprint': fp },
          body: JSON.stringify({ filename: fname, content: outContent, save_as: Boolean(saveAsDialog) })
        });
        const data = await res.json();
        if (res.ok && data.status === 'cancelled') {
          showToast('Save As cancelled — click Download Script (.txt) to save straight to Downloads.');
          return;
        }
        if (res.ok && data.saved_path) {
          lastScriptSavedPath = data.saved_path;
          if (stBox) stBox.style.display = 'flex';
          if (stTxt) stTxt.textContent = `Saved to: ${data.saved_path}`;
          const genBox = document.getElementById('generatedScriptBox');
          if (genBox && genBox.style.display !== 'none' && stBox) stBox.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          showToast(`Script saved to ${data.saved_path}`);
          if ((!saveAsDialog && !window._isDesktopApp) || data.dialog_fallback) {
            _triggerClientBlobDownload(data.filename || fname, outContent);
          }
          return;
        }
        // Fallback client Blob download even if backend export returned non-OK
        _triggerClientBlobDownload(fname, outContent);
        showToast((data && data.detail) || `Downloaded ${fname}`);
      } catch (err) {
        _triggerClientBlobDownload(fname, outContent);
        showToast(`Downloaded ${fname}`);
      }
    }

    async function downloadDubbedAudio() {
      if (!lastMergedAudioUrl) {
        showToast('Merge your dubbing takes first.');
        return;
      }
      const movieNm = ((document.getElementById('movieTitleInput') || {}).value || 'Movie').trim().replace(/[^A-Za-z0-9_-]+/g, '_') || 'Movie';
      const fname = `${movieNm}_Live_Dubbing.wav`;
      try {
        const fp = await getClientFingerprint();
        const res = await fetch('/api/studio/dubbing/export', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Device-Fingerprint': fp },
          body: JSON.stringify({ audio_url: lastMergedAudioUrl, filename: fname })
        });
        const data = await res.json();
        if (res.ok && data.saved_path) {
          lastScriptSavedPath = data.saved_path;
          showToast(`Dubbing audio saved to ${data.saved_path}`);
          return;
        }
        showToast((data && data.detail) || 'Could not save dubbed audio');
      } catch (err) {
        showToast('Dub download error: ' + (err && err.message ? err.message : err));
      }
    }

    function loadDubbingVideoSource() {
      const vid = document.getElementById('dubVideoPlayer');
      if (!vid) return;
      const clip = (generatedScriptData && generatedScriptData.resolved_clip) || Array.from(selectedClips)[0] || '';
      const links = _parseInputLinks();
      const srcUrl = '/api/studio/stream-clip?name=' + encodeURIComponent(clip) + '&review_url=' + encodeURIComponent(links[0] || '');
      if (vid.dataset.srcLoaded !== srcUrl) {
        vid.src = srcUrl;
        vid.dataset.srcLoaded = srcUrl;
      }
      syncDubTeleprompter();
    }

    function syncDubTeleprompter() {
      const vid = document.getElementById('dubVideoPlayer');
      const metaEl = document.getElementById('dubTeleprompterMeta');
      const txtEl = document.getElementById('dubTeleprompterText');
      if (!generatedScriptData || !generatedScriptData.beats || !generatedScriptData.beats.length) return;
      const t = vid ? (vid.currentTime || 0) : 0;
      const beats = generatedScriptData.beats;
      let activeIdx = beats.findIndex(b => t >= b.scene_start && t <= b.scene_end);
      if (activeIdx < 0) activeIdx = Math.max(0, beats.findIndex(b => b.scene_start >= t));
      if (activeIdx < 0) activeIdx = beats.length - 1;
      const cur = beats[activeIdx];
      if (metaEl) metaEl.textContent = `Scene ${cur.index}/${beats.length}  |  [${formatTsShort(cur.scene_start)} - ${formatTsShort(cur.scene_end)}]`;
      if (txtEl) txtEl.textContent = cur.narration || '';
      beats.forEach((_, idx) => {
        const r = document.getElementById('scriptBeatRow_' + idx);
        if (r) r.classList.toggle('active-cue', idx === activeIdx);
      });
    }

    function jumpDubScene(delta) {
      const vid = document.getElementById('dubVideoPlayer');
      if (!vid || !generatedScriptData || !generatedScriptData.beats || !generatedScriptData.beats.length) return;
      const beats = generatedScriptData.beats;
      const t = vid.currentTime || 0;
      let curIdx = beats.findIndex(b => t >= b.scene_start && t <= b.scene_end);
      if (curIdx < 0) curIdx = 0;
      const nextIdx = Math.max(0, Math.min(beats.length - 1, curIdx + delta));
      vid.currentTime = Number(beats[nextIdx].scene_start || 0);
      syncDubTeleprompter();
    }

    function toggleDubVideoOnly() {
      const vid = document.getElementById('dubVideoPlayer');
      if (!vid) return;
      if (vid.paused) vid.play().catch(() => {});
      else vid.pause();
    }

    async function toggleDubPlayRecord() {
      const vid = document.getElementById('dubVideoPlayer');
      const btn = document.getElementById('btnDubPlayRec');
      const badge = document.getElementById('dubRecBadge');
      if (!dubRecording) {
        try {
          dubStream = await navigator.mediaDevices.getUserMedia({ audio: true });
          dubChunks = [];
          const opts = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? { mimeType: 'audio/webm;codecs=opus' } : undefined;
          dubRecorder = new MediaRecorder(dubStream, opts);
          dubRecorder.ondataavailable = (ev) => { if (ev.data && ev.data.size > 0) dubChunks.push(ev.data); };
          dubRecorder.onstop = async () => {
            const blob = new Blob(dubChunks, { type: dubRecorder.mimeType || 'audio/webm' });
            if (dubStream) dubStream.getTracks().forEach(tr => tr.stop());
            dubStream = null;
            if (blob.size < 400) return;
            const takeIdx = dubTakes.length + 1;
            const fd = new FormData();
            fd.append('file', blob, `take_${takeIdx}.webm`);
            fd.append('session_id', dubSessionId);
            fd.append('take_idx', String(takeIdx));
            try {
              const r = await fetch('/api/studio/dubbing/upload-take', { method: 'POST', body: fd });
              const d = await r.json();
              if (r.ok && d.take_file) {
                dubTakes.push({ take_file: d.take_file, url: URL.createObjectURL(blob), idx: takeIdx });
                renderDubTakesList();
                showToast(`Saved Dubbing Take #${takeIdx}`);
              }
            } catch (err) {
              showToast('Could not upload take: ' + (err.message || err));
            }
          };
          dubRecorder.start(250);
          dubRecording = true;
          if (vid && vid.paused) vid.play().catch(() => {});
          if (btn) btn.textContent = 'Pause & Save Take';
          if (badge) { badge.textContent = 'Recording Live...'; badge.style.color = '#f87171'; }
        } catch (err) {
          showToast('Microphone permission denied or unavailable: ' + (err.message || err));
        }
      } else {
        dubRecording = false;
        if (vid && !vid.paused) vid.pause();
        if (dubRecorder && dubRecorder.state !== 'inactive') dubRecorder.stop();
        if (btn) btn.textContent = 'Play & Record Take';
        if (badge) { badge.textContent = `Idle (${dubTakes.length + 1} take saved)`; badge.style.color = 'var(--green)'; }
      }
    }

    function renderDubTakesList() {
      const box = document.getElementById('dubTakesList');
      if (!box) return;
      box.innerHTML = dubTakes.map((tk, i) => `
        <div class="dub-take-row">
          <span>Take #${tk.idx} (${tk.take_file})</span>
          <div style="display:flex; gap:6px; align-items:center;">
            <audio controls src="${tk.url}" style="height:26px; width:170px;"></audio>
            <button type="button" class="btn btn-sm" onclick="removeDubTake(${i})">Delete</button>
          </div>
        </div>
      `).join('');
    }

    function removeDubTake(i) {
      dubTakes.splice(i, 1);
      renderDubTakesList();
    }

    async function mergeLiveDubbingTakes() {
      if (!dubTakes.length) {
        showToast('Record at least one dubbing take first.');
        return;
      }
      const btn = document.getElementById('btnDubMerge');
      if (btn) { btn.disabled = true; btn.textContent = 'Merging...'; }
      try {
        const res = await fetch('/api/studio/dubbing/merge', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ session_id: dubSessionId, takes: dubTakes.map(t => t.take_file) })
        });
        const d = await res.json();
        if (!res.ok || !d.clip_name) throw new Error(d.detail || 'Merge failed');
        const annSel = document.getElementById('recapAnnouncerClip');
        if (annSel) {
          const opt = document.createElement('option');
          opt.value = d.clip_name;
          opt.textContent = `Merged Live Dubbing (${d.duration}s)`;
          annSel.appendChild(opt);
          annSel.value = d.clip_name;
        }
        const mBox = document.getElementById('dubMergedBox');
        const mLbl = document.getElementById('dubMergedLabel');
        const mAud = document.getElementById('dubMergedAudio');
        if (mBox) mBox.style.display = 'block';
        if (mLbl) mLbl.textContent = `Merged ${d.takes_merged} takes cleanly (${d.duration}s) — attached as project narration!`;
        if (mAud && d.audio_url) { lastMergedAudioUrl = d.audio_url; mAud.src = d.audio_url + '?t=' + Date.now(); }
        refreshStep2Gate(false);
        showToast(`Merged ${d.takes_merged} dubbing clips (${d.duration}s)!`);
      } catch (err) {
        showToast('Merge failed: ' + (err.message || err));
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = 'Merge All Clips & Attach'; }
      }
    }

    async function refreshPreviewFrame(quiet) {
      renderInstantCaptionOverlay();
      const reqSeq = ++previewReqSeq;
      const t = templates.find(x => x.id === activeTplId);
      const isQwenSvg = Boolean(t && t.template_type === 'qwen_svg');
      if (isQwenSvg) return;
      const isRecap = t && t.template_type === 'movie_recap';
      const fgClip = isRecap
        ? (Array.from(selectedClips)[0] || '')
        : (((document.getElementById('trollMovieClipSel') || {}).value || '').trim() || ((document.getElementById('trollAnnouncerClipSel') || {}).value || '').trim());
      const links = _parseInputLinks();
      const revUrl = isRecap
        ? (links[0] || '')
        : (((document.getElementById('trailerLinkInput') || {}).value || '').trim() || ((document.getElementById('trollAnnouncerUrlInput') || {}).value || '').trim());
      const imgEl = document.getElementById('previewBgImg');
      const subEl = document.getElementById('previewStatusSub');
      if (!fgClip && !revUrl) {
        if (imgEl) imgEl.style.display = 'none';
        return;
      }
      if (subEl && !quiet) subEl.textContent = 'Extracting frame...';
      try {
        const res = await fetch('/api/studio/preview-template', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            foreground_clip: fgClip,
            review_url: revUrl,
            language: document.getElementById('cfgLanguage').value,
            script_style: document.getElementById('cfgScript').value,
            caption_preset: document.getElementById('cfgPreset').value,
            caption_scale: parseFloat(document.getElementById('cfgCapSize').value || '1.0'),
            caption_position: document.getElementById('cfgPos').value,
            aspect_ratio: document.getElementById('cfgAspect').value,
            bg_removal_mode: isRecap ? 'none' : document.getElementById('cfgBgMode').value,
            sample_text: '',
          })
        });
        const data = await res.json();
        if (reqSeq !== previewReqSeq) return;
        if (res.ok && data.image_url && imgEl) {
          imgEl.src = data.image_url + '?t=' + Date.now();
          imgEl.style.display = 'block';
        }
        renderInstantCaptionOverlay();
      } catch (_) {
        renderInstantCaptionOverlay();
      }
    }
    const previewCaptionsOnVideo = refreshPreviewFrame;

    async function renderVideo() {
      if (!refreshStep2Gate(true)) {
        const err = getStep2ValidationError();
        goStep(2);
        showToast(err || 'Complete required inputs in Step 2 before rendering.');
        return;
      }
      const t = templates.find(x => x.id === activeTplId);
      const isQwenSvg = Boolean(t && t.template_type === 'qwen_svg');
      const isViz = Boolean(t && t.template_type === 'visualize');
      const isRecap = t && t.template_type === 'movie_recap';
      const effAspect = isViz ? ((document.getElementById('vizAspect') || {}).value || '16:9') : (isQwenSvg ? ((document.getElementById('qsvgAspect') || {}).value || '9:16') : document.getElementById('cfgAspect').value);
      const trollAnnClip = ((document.getElementById('trollAnnouncerClipSel') || {}).value || '').trim();
      const trollAnnUrl = ((document.getElementById('trollAnnouncerUrlInput') || {}).value || '').trim();
      const trollMovClip = ((document.getElementById('trollMovieClipSel') || {}).value || '').trim();
      const trollMovUrl = ((document.getElementById('trailerLinkInput') || {}).value || '').trim();
      const clips = isRecap ? Array.from(selectedClips) : (trollAnnClip ? [trollAnnClip] : []);
      const links = isRecap ? _parseInputLinks() : (trollAnnUrl ? [trollAnnUrl] : []);
      const revUrl = isRecap ? (links[0] || '') : trollAnnUrl;
      const movieNm = document.getElementById('movieTitleInput').value.trim();
      invalidateStaleScriptIfChanged();
      const targetDurSec = _getTargetDurationSeconds();

      if (activePollTimer) clearInterval(activePollTimer);
      activeJobId = null;
      activeJobPaused = false;

      const pw = document.getElementById('progressWrap');
      pw.style.display = 'block';
      document.getElementById('outputsBox').innerHTML = '';
      document.getElementById('jobMsg').style.color = 'var(--text)';
      document.getElementById('jobMsg').textContent = 'Queuing AI pipeline...';
      document.getElementById('jobPct').textContent = '2%';
      document.getElementById('jobBar').style.width = '2%';
      document.getElementById('jobControlsRow').style.display = 'flex';
      document.getElementById('btnPauseJob').textContent = 'Pause';
      document.getElementById('btnStopJob').disabled = false;

      try {
        const res = await fetch('/api/studio/batch-generate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            template_id: activeTplId,
            template_overrides: {
              caption_preset: (isQwenSvg || isViz) ? 'none' : (((document.getElementById('cfgCaptionsToggle') || {}).value === 'off') ? 'none' : document.getElementById('cfgPreset').value),
              caption_scale: parseFloat(document.getElementById('cfgCapSize').value || '1.0'),
              caption_position: document.getElementById('cfgPos').value,
              aspect_ratio: effAspect,
              music_track: document.getElementById('cfgAudio').value,
              target_duration: targetDurSec,
              narrator_mode: isRecap ? document.getElementById('recapNarratorMode').value : document.getElementById('reviewNarratorMode').value,
              voice_id: (document.getElementById(isRecap ? 'recapVoiceId' : 'reviewVoiceId') || {}).value || '',
              script_tone: isRecap && document.getElementById('recapScriptTone') ? document.getElementById('recapScriptTone').value : 'viral_hook',
              lang_mix: (document.getElementById(isRecap ? 'recapLangMix' : 'reviewLangMix') || {}).value || 'natural_mix',
              custom_beats: (isRecap && generatedScriptData && Array.isArray(generatedScriptData.beats)) ? generatedScriptData.beats : null,
              enable_title_card: isRecap ? (document.getElementById('recapOcrTitle').value === 'on') : false,
              part_mode: isRecap ? document.getElementById('recapPartMode').value : 'full_movie',
              reframe_mode: isRecap ? document.getElementById('recapReframeMode').value : 'dynamic',
              announcer_clip: isRecap ? (document.getElementById('recapAnnouncerClip') ? document.getElementById('recapAnnouncerClip').value : '') : trollAnnClip,
              local_trailer_file: isRecap ? '' : trollMovClip,
              troll_prefs: isRecap ? null : collectTrollPrefs(),
            },
            clips,
            variation_count: 1,
            language: document.getElementById('cfgLanguage').value,
            script_style: document.getElementById('cfgScript').value,
            review_url: revUrl,
            review_urls: links,
            announcer_clip: isRecap ? (document.getElementById('recapAnnouncerClip') ? document.getElementById('recapAnnouncerClip').value : '') : trollAnnClip,
            announcer_url: isRecap ? (document.getElementById('recapAnnouncerUrl') ? document.getElementById('recapAnnouncerUrl').value.trim() : '') : trollAnnUrl,
            local_trailer_file: isRecap ? '' : trollMovClip,
            narrator_mode: isRecap ? document.getElementById('recapNarratorMode').value : document.getElementById('reviewNarratorMode').value,
            voice_id: (document.getElementById(isRecap ? 'recapVoiceId' : 'reviewVoiceId') || {}).value || '',
            script_tone: isRecap && document.getElementById('recapScriptTone') ? document.getElementById('recapScriptTone').value : 'viral_hook',
            lang_mix: (document.getElementById(isRecap ? 'recapLangMix' : 'reviewLangMix') || {}).value || 'natural_mix',
            custom_beats: (isRecap && generatedScriptData && Array.isArray(generatedScriptData.beats)) ? generatedScriptData.beats : null,
            svg_code: isQwenSvg ? (qsvgLastSvg || '') : '',
            svg_prompt: (document.getElementById('qsvgPrompt') || {}).value || '',
            svg_style: qsvgActiveStyle || 'realistic_vector',
            svg_title: (document.getElementById('qsvgTitle') || {}).value || '',
            svg_subtitle: (document.getElementById('qsvgSubtitle') || {}).value || '',
            svg_audio: ((document.getElementById('qsvgAudioEnable') || {}).value || '1') === '1',
            svg_research_web: ((document.getElementById('qsvgResearchWeb') || {}).value || '1') === '1',
            svg_mode: ((document.getElementById('qsvgAnimMode') || {}).value || 'storyboard'),
            viz_preset: ((document.getElementById('vizPresetSel') || {}).value || 'turbofan-studio'),
            viz_topic: ((document.getElementById('vizPromptInput') || {}).value || '').trim(),
            viz_theme: ((document.getElementById('vizThemeSel') || {}).value || 'dark'),
            troll_prefs: isRecap ? null : collectTrollPrefs(),
            movie_name: movieNm,
            release_year: document.getElementById('movieYearInput').value.trim(),
            industry: document.getElementById('movieIndustryInput').value.trim(),
            trailer_url: isRecap ? '' : document.getElementById('trailerLinkInput').value.trim(),
            bg_removal_mode: isRecap ? 'none' : document.getElementById('cfgBgMode').value,
            troll_frequency: isRecap ? 'none' : document.getElementById('cfgTrollFreq').value,
          })
        });
        const data = await res.json();
        if (!res.ok) {
          const msg = data.detail || 'Render failed to start';
          document.getElementById('jobMsg').style.color = 'var(--red)';
          document.getElementById('jobMsg').textContent = msg;
          document.getElementById('jobPct').textContent = 'Error';
          document.getElementById('jobControlsRow').style.display = 'none';
          showToast(msg);
          return;
        }
        const jobObj = data.job || data;
        const jid = data.job_id || jobObj.job_id;
        if (!jid) {
          showToast('Invalid job response');
          return;
        }
        activeJobId = jid;
        pollJob(jid);
      } catch (err) {
        document.getElementById('jobMsg').style.color = 'var(--red)';
        document.getElementById('jobMsg').textContent = 'Connection error: ' + (err && err.message ? err.message : err);
        document.getElementById('jobControlsRow').style.display = 'none';
      }
    }

    async function togglePauseCurrentJob() {
      if (!activeJobId) return;
      const action = activeJobPaused ? 'resume' : 'pause';
      try {
        const res = await fetch('/api/studio/jobs/' + activeJobId + '/control', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ action })
        });
        if (res.ok) {
          activeJobPaused = !activeJobPaused;
          document.getElementById('btnPauseJob').textContent = activeJobPaused ? 'Resume' : 'Pause';
          showToast(activeJobPaused ? 'Render paused' : 'Render resumed');
        }
      } catch (_) {}
    }

    async function stopCurrentJob() {
      if (!activeJobId) return;
      document.getElementById('btnStopJob').disabled = true;
      document.getElementById('jobMsg').textContent = 'Stopping render...';
      try {
        await fetch('/api/studio/jobs/' + activeJobId + '/control', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ action: 'cancel' })
        });
        showToast('Stopping render...');
      } catch (_) {}
    }

    function pollJob(jobId) {
      if (activePollTimer) clearInterval(activePollTimer);
      activePollTimer = setInterval(async () => {
        try {
          const res = await fetch(`/api/studio/jobs/${jobId}`);
          if (!res.ok) {
            if (res.status === 404) {
              clearInterval(activePollTimer);
              document.getElementById('jobMsg').style.color = 'var(--red)';
              document.getElementById('jobMsg').textContent = 'Render job lost or server restarted.';
              document.getElementById('jobControlsRow').style.display = 'none';
            }
            return;
          }
          const payload = await res.json();
          const job = payload.job || payload;
          const msgEl = document.getElementById('jobMsg');
          msgEl.style.color = job.status === 'failed' ? 'var(--red)' : 'var(--text)';
          msgEl.textContent = job.current_step || job.status;
          document.getElementById('jobPct').textContent = `${job.progress_pct || 0}%`;
          document.getElementById('jobBar').style.width = `${job.progress_pct || 0}%`;
          activeJobPaused = (job.status === 'paused');
          const pauseBtn = document.getElementById('btnPauseJob');
          if (pauseBtn) pauseBtn.textContent = activeJobPaused ? 'Resume' : 'Pause';

          if (['completed', 'partial', 'failed', 'cancelled'].includes(job.status)) {
            clearInterval(activePollTimer);
            activePollTimer = null;
            document.getElementById('jobControlsRow').style.display = 'none';
            renderOutputs(job);
          }
        } catch (_) {}
      }, 800);
    }

    function seekOutputVideo(vidId, deltaSec) {
      const v = document.getElementById(vidId);
      if (!v) return;
      const d = isFinite(v.duration) ? v.duration : 99999;
      v.currentTime = Math.max(0, Math.min(d, (v.currentTime || 0) + deltaSec));
    }

    function toggleOutputVideo(vidId) {
      const v = document.getElementById(vidId);
      if (!v) return;
      if (v.paused) v.play();
      else v.pause();
    }

    function cycleOutputSpeed(vidId, btn) {
      const v = document.getElementById(vidId);
      if (!v) return;
      const speeds = [1, 1.5, 2, 0.5];
      const next = speeds[(speeds.indexOf(v.playbackRate) + 1) % speeds.length];
      v.playbackRate = next;
      if (btn) btn.textContent = next + 'x';
    }

    function renderOutputs(job) {
      const box = document.getElementById('outputsBox');
      const vars = job.variations || [];
      window._lastRenderedVars = vars;
      box.innerHTML = vars.map((v, i) => {
        const vidId = `outVid_${job.job_id || 'x'}_${i}`;
        if (v.status === 'completed') {
          const savedNotice = v.saved_path
            ? `<div style="font-size:11.5px; color:var(--green); background:var(--surface); border:1px solid var(--border); padding:7px 9px; border-radius:6px; margin-bottom:8px; word-break:break-all; font-family:monospace;">Saved to: ${v.saved_path}</div>`
            : '';
          return `
            <div class="out-card">
              <div style="font-size:12.5px; font-weight:600; color:var(--green);">Rendered (${Math.round(v.duration || 0)}s)</div>
              <video id="${vidId}" controls preload="metadata" src="${v.video_url}"></video>
              <div class="vid-ctrl-row">
                <button type="button" class="btn btn-sm" onclick="seekOutputVideo('${vidId}', -10)">&laquo; -10s</button>
                <button type="button" class="btn btn-sm" onclick="toggleOutputVideo('${vidId}')">Play / Pause</button>
                <button type="button" class="btn btn-sm" onclick="seekOutputVideo('${vidId}', 10)">+10s &raquo;</button>
                <button type="button" class="btn btn-sm" onclick="cycleOutputSpeed('${vidId}', this)">1x</button>
              </div>
              ${savedNotice}
              <div style="display:flex; gap:6px; flex-wrap:wrap;">
                <button type="button" class="btn btn-primary btn-sm" onclick="saveRenderedByIdx(${i}, false)">Download MP4</button>
                <button type="button" class="btn btn-sm" onclick="saveRenderedByIdx(${i}, true)">Save As...</button>
                <button type="button" class="btn btn-sm" onclick="downloadGeneratedScript('txt')">Download Script (.txt)</button>
                ${lastMergedAudioUrl ? '<button type="button" class="btn btn-sm" onclick="downloadDubbedAudio()">Download Dub (.wav)</button>' : ''}
                <button type="button" class="btn btn-sm" onclick="openRenderedByIdx(${i})">Open Folder</button>
              </div>
              <div id="dlStatus_${i}" style="font-size:11.5px; color:var(--green); margin-top:6px;"></div>
            </div>
          `;
        }
        if (job.status === 'cancelled' || v.status === 'cancelled') {
          return `<div class="out-card" style="color:var(--muted);">Render Stopped by User.</div>`;
        }
        return `<div class="out-card" style="color:var(--red);">Render Failed: ${v.error || job.error || 'Unknown error'}</div>`;
      }).join('');
      loadSavedWorks();
    }

    function saveRenderedByIdx(i, chooseFolder) {
      const v = (window._lastRenderedVars || [])[i];
      if (!v) return;
      saveOutputToPC(v.output_video || '', v.download_url || '', !!chooseFolder, 'dlStatus_' + i);
    }

    function openRenderedByIdx(i) {
      const v = (window._lastRenderedVars || [])[i];
      if (!v) return;
      openSavedFolder(v.saved_path || '', v.output_video || '');
    }

    // --- 4-Panel Movie Intelligence Studio (Evidence Provenance Workspace) ---
    let _miWorkspace = null;
    let _miMode = 'full_recap';
    let _miSelectedSegId = '';

    function _miFmtMs(ms) {
      const s = Math.max(0, Math.floor((ms || 0) / 1000));
      const m = Math.floor(s / 60);
      const r = s % 60;
      return String(m).padStart(2, '0') + ':' + String(r).padStart(2, '0');
    }

    function openMovieIntelModal() {
      let ov = document.getElementById('miModalOverlay');
      if (!ov) {
        ov = document.createElement('div');
        ov.id = 'miModalOverlay';
        ov.style.cssText = 'position:fixed;inset:0;z-index:9999;background:rgba(0,0,0,0.78);display:flex;align-items:center;justify-content:center;padding:18px;';
        ov.innerHTML = `
          <div style="width:min(1260px,96vw);height:min(820px,92vh);background:#0f1115;border:1px solid #2b2f3a;border-radius:12px;display:flex;flex-direction:column;overflow:hidden;color:#e5e7eb;font-size:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;padding:12px 16px;border-bottom:1px solid #222630;gap:10px;flex-wrap:wrap;">
              <div>
                <div style="font-size:14px;font-weight:700;">Movie Intelligence Studio</div>
                <div id="miMetaSub" style="font-size:11px;color:#9ca3af;">Structured SQLite memory · Dual timelines · Claim-level evidence provenance</div>
              </div>
              <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                <select id="miProjectSelect" onchange="loadMiProject(this.value)" style="background:#171a21;border:1px solid #2b2f3a;color:#e5e7eb;padding:5px 8px;border-radius:6px;font-size:11.5px;"></select>
                <button type="button" class="btn btn-primary btn-sm" id="miRunBtn" onclick="runMiAnalysis()">Analyze Selected Clip</button>
                <button type="button" class="btn btn-sm" onclick="switchMiMode('full_recap')" id="miTabRecap">Full Recap</button>
                <button type="button" class="btn btn-sm" onclick="switchMiMode('scene_by_scene')" id="miTabScene">Scene-by-Scene</button>
                <button type="button" class="btn btn-sm" onclick="document.getElementById('miModalOverlay').style.display='none'">Close</button>
              </div>
            </div>
            <div id="miProgressRow" style="display:none;padding:6px 16px;border-bottom:1px solid #222630;background:#14171f;font-size:11.5px;color:#93c5fd;"></div>
            <div style="flex:1;display:grid;grid-template-columns:1.1fr 0.85fr 1fr 1.25fr;gap:10px;padding:12px;overflow:hidden;">
              <div style="border:1px solid #222630;border-radius:8px;padding:10px;overflow:auto;background:#13161d;">
                <div style="font-weight:600;margin-bottom:8px;">1. Proof Frame Viewer</div>
                <div id="miFramePanel" style="color:#9ca3af;">Select any narration line to inspect its proof frame and timestamp.</div>
              </div>
              <div style="border:1px solid #222630;border-radius:8px;padding:10px;overflow:auto;background:#13161d;">
                <div style="font-weight:600;margin-bottom:8px;">2. Character Registry</div>
                <div id="miCharPanel" style="color:#9ca3af;">No characters loaded.</div>
              </div>
              <div style="border:1px solid #222630;border-radius:8px;padding:10px;overflow:auto;background:#13161d;">
                <div style="font-weight:600;margin-bottom:8px;">3. Event &amp; Timeline Proof</div>
                <div id="miEventPanel" style="color:#9ca3af;">No event selected.</div>
              </div>
              <div style="border:1px solid #222630;border-radius:8px;padding:10px;overflow:auto;background:#13161d;">
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
                  <span style="font-weight:600;">4. Narration &amp; Claims</span>
                  <span id="miScoreBadge" style="font-size:11px;padding:2px 7px;border-radius:999px;background:#1f2937;color:#93c5fd;">—</span>
                </div>
                <div id="miNarrPanel" style="color:#9ca3af;">Click "Analyze Selected Clip" to build structured movie memory.</div>
              </div>
            </div>
          </div>
        `;
        document.body.appendChild(ov);
      }
      ov.style.display = 'flex';
      refreshMiMoviesList();
    }

    async function refreshMiMoviesList(selectId) {
      try {
        const res = await fetch('/api/studio/intelligence/movies');
        const data = await res.json();
        const sel = document.getElementById('miProjectSelect');
        if (!sel) return;
        const movies = data.movies || [];
        sel.innerHTML = movies.length
          ? movies.map(m => `<option value="${m.movie_id}">${m.title} (${m.processing_status})</option>`).join('')
          : '<option value="">No indexed movies yet</option>';
        const target = selectId || (movies[0] && movies[0].movie_id) || '';
        if (target) {
          sel.value = target;
          loadMiProject(target);
        }
      } catch (e) {}
    }

    async function runMiAnalysis() {
      const btn = document.getElementById('miRunBtn');
      const prow = document.getElementById('miProgressRow');
      const clips = (typeof selectedClips !== 'undefined' && selectedClips) ? Array.from(selectedClips) : [];
      const movieName = (document.getElementById('recapMovieName') || {}).value || (document.getElementById('inputMovieName') || {}).value || '';
      const relYear = (document.getElementById('recapReleaseYear') || {}).value || (document.getElementById('inputReleaseYear') || {}).value || '';
      const industry = (document.getElementById('recapIndustry') || {}).value || 'Tollywood (Telugu)';
      if (!clips.length) {
        if (prow) { prow.style.display = 'block'; prow.textContent = 'Select a movie clip in Step 2 first.'; }
        return;
      }
      if (btn) btn.disabled = true;
      if (prow) { prow.style.display = 'block'; prow.textContent = 'Starting 8-stage Movie Intelligence pipeline...'; }
      try {
        const r = await fetch('/api/studio/intelligence/analyze', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ clips, movie_name: movieName, release_year: relYear, industry, language: 'en', spoiler_policy: 'part1' }),
        });
        const j = await r.json();
        if (!r.ok) throw new Error(j.detail || 'Failed to start analysis');
        const poll = setInterval(async () => {
          try {
            const sr = await fetch('/api/studio/jobs/' + j.job_id);
            const sj = await sr.json();
            if (prow) prow.textContent = `[${sj.progress_pct || 0}%] ${sj.current_step || ''}`;
            if (sj.status === 'completed') {
              clearInterval(poll);
              if (btn) btn.disabled = false;
              if (prow) prow.style.display = 'none';
              await refreshMiMoviesList(sj.movie_id);
            } else if (sj.status === 'failed') {
              clearInterval(poll);
              if (btn) btn.disabled = false;
              if (prow) prow.textContent = 'Error: ' + (sj.error || sj.current_step || 'failed');
            }
          } catch (e) { clearInterval(poll); if (btn) btn.disabled = false; }
        }, 1200);
      } catch (e) {
        if (btn) btn.disabled = false;
        if (prow) prow.textContent = 'Error: ' + e.message;
      }
    }

    async function loadMiProject(movieId) {
      if (!movieId) return;
      try {
        const r = await fetch('/api/studio/intelligence/' + encodeURIComponent(movieId) + '/workspace');
        if (!r.ok) return;
        _miWorkspace = await r.json();
        const segs = (_miMode === 'scene_by_scene' ? _miWorkspace.narrations_scene : _miWorkspace.narrations_recap) || [];
        _miSelectedSegId = (segs[0] && segs[0].segment_id) || '';
        renderMiWorkspace();
      } catch (e) {}
    }

    function switchMiMode(mode) {
      _miMode = mode;
      if (!_miWorkspace) return;
      const segs = (_miMode === 'scene_by_scene' ? _miWorkspace.narrations_scene : _miWorkspace.narrations_recap) || [];
      _miSelectedSegId = (segs[0] && segs[0].segment_id) || '';
      renderMiWorkspace();
    }

    function selectMiSegment(segId) {
      _miSelectedSegId = segId;
      renderMiWorkspace();
    }

    async function reviewMiSegment(segId, status) {
      if (!_miWorkspace || !_miWorkspace.movie) return;
      const editedEl = document.getElementById('miEdit_' + segId.replace(/[^a-zA-Z0-9_]/g, '_'));
      const editedText = (status === 'human_edited' && editedEl) ? editedEl.value : undefined;
      await fetch('/api/studio/intelligence/' + encodeURIComponent(_miWorkspace.movie.movie_id) + '/narration/' + encodeURIComponent(segId) + '/review', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status, edited_text: editedText }),
      });
      await loadMiProject(_miWorkspace.movie.movie_id);
    }

    function renderMiWorkspace() {
      if (!_miWorkspace) return;
      const mov = _miWorkspace.movie || {};
      const sub = document.getElementById('miMetaSub');
      if (sub) sub.textContent = `${mov.title || 'Movie'} · ${(_miWorkspace.shots || []).length} shots · ${(_miWorkspace.events_playback || []).length} events · ${(_miWorkspace.characters || []).length} characters · Status: ${mov.processing_status}`;

      const chars = _miWorkspace.characters || [];
      const charPanel = document.getElementById('miCharPanel');
      if (charPanel) {
        const badgeColor = { verified: '#22c55e', probable: '#eab308', candidate: '#60a5fa', disputed: '#ef4444', unknown: '#6b7280' };
        charPanel.innerHTML = chars.length ? chars.map(c => `
          <div style="padding:7px;margin-bottom:6px;border:1px solid #222630;border-radius:6px;background:#0f1115;">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
              <strong style="color:#f3f4f6;">${c.display_name}</strong>
              <span style="font-size:10px;padding:1px 6px;border-radius:999px;border:1px solid ${badgeColor[c.identity_status] || '#6b7280'};color:${badgeColor[c.identity_status] || '#9ca3af'};">${c.identity_status}</span>
            </div>
            <div style="font-size:10.5px;color:#9ca3af;margin-top:3px;">Gender: ${c.gender} · Conf: ${(c.identity_confidence || 0).toFixed(2)}</div>
          </div>
        `).join('') : '<div style="color:#9ca3af;">No characters extracted yet.</div>';
      }

      const segs = (_miMode === 'scene_by_scene' ? _miWorkspace.narrations_scene : _miWorkspace.narrations_recap) || [];
      const evEval = (_miWorkspace.evaluations || []).find(e => e.mode === _miMode) || {};
      const sb = document.getElementById('miScoreBadge');
      if (sb) {
        sb.textContent = evEval.total_score != null
          ? `${evEval.total_score}/100 ${evEval.hard_rejected ? '(HARD REJECTED)' : '(PASSED)'}`
          : '—';
        sb.style.color = evEval.hard_rejected ? '#f87171' : '#4ade80';
      }

      const narrPanel = document.getElementById('miNarrPanel');
      if (narrPanel) {
        narrPanel.innerHTML = segs.map(sg => {
          const active = sg.segment_id === _miSelectedSegId;
          const safeId = sg.segment_id.replace(/[^a-zA-Z0-9_]/g, '_');
          const statusCol = sg.quality_status === 'approved' ? '#4ade80' : (sg.quality_status === 'rejected' ? '#f87171' : '#fbbf24');
          const claimsHtml = (sg.claims || []).map(cl => `<div style="font-size:10.5px;color:${cl.status === 'supported' ? '#86efac' : (cl.status === 'inferred' ? '#fde68a' : '#fca5a5')};">• [${cl.status}] ${cl.claim_text}</div>`).join('');
          return `
            <div onclick="selectMiSegment('${sg.segment_id}')" style="cursor:pointer;padding:8px;margin-bottom:7px;border:1px solid ${active ? '#3b82f6' : '#222630'};border-radius:6px;background:${active ? '#162033' : '#0f1115'};">
              <div style="display:flex;justify-content:space-between;font-size:10.5px;color:#9ca3af;margin-bottom:3px;">
                <span>#${sg.segment_index} · ${_miFmtMs(sg.start_ms)}–${_miFmtMs(sg.end_ms)} · ${sg.section}</span>
                <span style="color:${statusCol};font-weight:600;">${sg.quality_status}</span>
              </div>
              <div style="color:#f3f4f6;line-height:1.4;">${sg.narration_text}</div>
              ${active ? `<div style="margin-top:6px;">${claimsHtml}
                <textarea id="miEdit_${safeId}" rows="2" onclick="event.stopPropagation()" style="width:100%;margin-top:6px;background:#0b0d12;color:#f3f4f6;border:1px solid #2b2f3a;border-radius:5px;padding:5px;font-size:11px;">${sg.narration_text}</textarea>
                <div style="display:flex;gap:5px;margin-top:5px;" onclick="event.stopPropagation()">
                  <button type="button" class="btn btn-sm" onclick="reviewMiSegment('${sg.segment_id}', 'approved')">Approve</button>
                  <button type="button" class="btn btn-sm" onclick="reviewMiSegment('${sg.segment_id}', 'human_edited')">Save Edit</button>
                  <button type="button" class="btn btn-sm" onclick="reviewMiSegment('${sg.segment_id}', 'rejected')">Reject</button>
                </div>
              </div>` : ''}
            </div>
          `;
        }).join('');
      }

      const selSeg = segs.find(s => s.segment_id === _miSelectedSegId) || segs[0];
      const evPanel = document.getElementById('miEventPanel');
      const frPanel = document.getElementById('miFramePanel');
      if (selSeg) {
        const evs = (_miWorkspace.events_playback || []).filter(e => (selSeg.story_event_ids || []).includes(e.event_id));
        const evdMap = Object.fromEntries((_miWorkspace.evidence || []).map(x => [x.evidence_id, x]));
        const linkedEvd = (selSeg.evidence_ids || []).map(id => evdMap[id]).filter(Boolean);
        if (evPanel) {
          evPanel.innerHTML = (evs.map(e => `
            <div style="padding:7px;margin-bottom:7px;border:1px solid #222630;border-radius:6px;background:#0f1115;">
              <div><strong style="color:#f3f4f6;">${e.event_type}</strong> · Playback #${e.playback_order} / Story #${e.story_order} ${e.is_flashback ? '<span style="color:#f59e0b;">[FLASHBACK]</span>' : ''}</div>
              <div style="color:#d1d5db;margin-top:3px;">${e.summary}</div>
              <div style="color:#9ca3af;font-size:10.5px;margin-top:4px;">Location: ${e.location || '—'} · Visual: ${e.visual_observation || '—'}</div>
            </div>
          `).join('')) + `<div style="font-weight:600;margin:8px 0 4px;">Linked Evidence (${linkedEvd.length})</div>` +
          linkedEvd.map(x => `<div style="font-size:10.5px;padding:5px;margin-bottom:4px;border:1px solid #1f2937;border-radius:5px;background:#0b0d12;"><strong style="color:#93c5fd;">${x.evidence_type}</strong> (${x.is_external ? 'external' : 'footage'}): ${x.description}</div>`).join('');
        }
        const shots = _miWorkspace.shots || [];
        const matchShot = shots.find(sh => selSeg.start_ms >= sh.start_ms && selSeg.start_ms <= sh.end_ms) || shots[0];
        if (frPanel) {
          frPanel.innerHTML = matchShot
            ? `<img src="/api/studio/intelligence/${encodeURIComponent(mov.movie_id)}/frame/${encodeURIComponent(matchShot.shot_id)}" style="width:100%;border-radius:6px;border:1px solid #222630;margin-bottom:8px;" onerror="this.style.display='none'" />
               <div style="color:#f3f4f6;font-weight:600;">Shot ${matchShot.shot_index} · ${_miFmtMs(matchShot.start_ms)}–${_miFmtMs(matchShot.end_ms)}</div>
               <div style="font-size:11px;color:#9ca3af;margin-top:4px;">Mode: ${matchShot.sampling_mode} · Motion: ${matchShot.motion_energy} · Transition: ${matchShot.transition_type}</div>
               <div style="font-size:11px;color:#d1d5db;margin-top:4px;">${matchShot.visual_description}</div>`
            : '<div style="color:#9ca3af;">No cached frame available.</div>';
        }
      }
    }

    // --- 21st.dev Frosted Folder Lookbook Tilt & Specular Sheen ---
    function ffTilt(e, el) {
      if (!el || !e) return;
      const r = el.getBoundingClientRect();
      const x = Math.max(0, Math.min(1, (e.clientX - r.left) / (r.width || 1)));
      const y = Math.max(0, Math.min(1, (e.clientY - r.top) / (r.height || 1)));
      el.style.setProperty('--mx', (x * 100).toFixed(1) + '%');
      el.style.setProperty('--my', (y * 100).toFixed(1) + '%');
      const rx = ((0.5 - y) * 5).toFixed(2);
      const ry = ((x - 0.5) * 6).toFixed(2);
      el.style.transform = `translateY(-4px) rotateX(${rx}deg) rotateY(${ry}deg)`;
    }
    function ffReset(el) {
      if (!el) return;
      el.style.transform = '';
    }

    // --- Qwen-SVG Multimodal Pure-Code Studio ---
    let qsvgStylesCatalog = [];
    let qsvgActiveStyle = 'realistic_vector';
    let qsvgLastSvg = '';
    let qsvgFramesSvg = [];
    let qsvgSeqTimer = null;
    let qsvgLastMeta = {};

    async function initQwenSvgView() {
      const grid = document.getElementById('qsvgStyleGrid');
      if (!grid) return;
      if (!qsvgStylesCatalog.length) {
        try {
          const r = await fetch('/api/studio/qwen-svg/styles');
          const d = await r.json();
          qsvgStylesCatalog = d.styles || [];
        } catch (_) {
          qsvgStylesCatalog = [
            { key: 'realistic_vector', label: 'Realistic Gradient Vector', desc: 'Layered volumetric glow & specular rims', accent: ['#f59e0b', '#fbbf24'] },
            { key: 'cinematic_noir', label: 'Cinematic Noir Spotlight', desc: 'Dramatic film spotlight cones', accent: ['#ef4444', '#fb7185'] },
            { key: 'frosted_glass', label: '21st.dev Frosted Glass', desc: 'Polycarbonate cards & mesh orbs', accent: ['#e4e4e7', '#a1a1aa'] },
            { key: 'anime_cel', label: 'Anime / Mass Cel-Shaded', desc: 'Bold outlines & starburst action planes', accent: ['#f97316', '#facc15'] },
            { key: 'minimal_swiss', label: 'Minimal Swiss Editorial', desc: 'Precision editorial hairlines', accent: ['#fafafa', '#d4d4d8'] },
            { key: 'cyber_neon', label: 'Cyber Neon Bloom', desc: 'Chromatic neon horizon grid', accent: ['#06b6d4', '#ec4899'] },
          ];
        }
      }
      renderQsvgStyles();
    }

    function renderQsvgStyles() {
      const grid = document.getElementById('qsvgStyleGrid');
      if (!grid) return;
      grid.innerHTML = qsvgStylesCatalog.map(s => `
        <button type="button" class="qsvg-style-card ${s.key === qsvgActiveStyle ? 'active' : ''}" onclick="selectQsvgStyle('${s.key}')">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:6px; margin-bottom:4px;">
            <strong style="font-size:12.5px;">${s.label}</strong>
            <span style="width:10px; height:10px; border-radius:999px; background:linear-gradient(135deg, ${(s.accent && s.accent[0]) || '#fff'}, ${(s.accent && s.accent[1]) || '#a1a1aa'}); flex-shrink:0;"></span>
          </div>
          <div style="font-size:11px; color:var(--muted); line-height:1.35;">${s.desc || ''}</div>
        </button>
      `).join('');
    }

    function selectQsvgStyle(key) {
      qsvgActiveStyle = key;
      renderQsvgStyles();
    }

    function applyQsvgPreset(txt) {
      const el = document.getElementById('qsvgPrompt');
      if (el) el.value = txt;
    }

    function openQwenSvgFromStep2() {
      const mName = (document.getElementById('recapMovieName')?.value || document.getElementById('reviewMovieName')?.value || '').trim();
      const mYear = (document.getElementById('recapReleaseYear')?.value || document.getElementById('reviewReleaseYear')?.value || '').trim();
      openTemplateStudio('tpl_qwen_svg_studio');
      const pEl = document.getElementById('qsvgPrompt');
      const tEl = document.getElementById('qsvgTitle');
      if (mName) {
        if (pEl && !pEl.value.trim()) pEl.value = `${mName} (${mYear || 'Cinema'}) dramatic viral recap cover art with spotlight rim`;
        if (tEl) tEl.value = mName.toUpperCase();
      }
      runQwenSvgGenerate();
    }

    function replayQsvgLiveDraw() {
      const stage = document.getElementById('qsvgPreviewStage');
      if (qsvgSeqTimer) { clearInterval(qsvgSeqTimer); qsvgSeqTimer = null; }
      if (!stage) return;
      if (qsvgFramesSvg && qsvgFramesSvg.length > 1) {
        let fIdx = 0;
        stage.innerHTML = qsvgFramesSvg[0];
        qsvgSeqTimer = setInterval(() => {
          const el = document.getElementById('qsvgPreviewStage');
          if (!el || !qsvgFramesSvg.length) { clearInterval(qsvgSeqTimer); qsvgSeqTimer = null; return; }
          fIdx = (fIdx + 1) % qsvgFramesSvg.length;
          el.innerHTML = qsvgFramesSvg[fIdx];
        }, 160);
        return;
      }
      if (!qsvgLastSvg) return;
      stage.innerHTML = '';
      void stage.offsetWidth;
      stage.innerHTML = qsvgLastSvg;
    }

    async function runQwenSvgGenerate() {
      const promptEl = document.getElementById('qsvgPrompt');
      const prompt = (promptEl ? promptEl.value : '').trim() || 'Family Guy cartoon eating golden pancakes from his plate';
      if (promptEl && !promptEl.value.trim()) promptEl.value = prompt;
      const btn = document.getElementById('btnQsvgGen');
      const status = document.getElementById('qsvgStatusMsg');
      const liveProg = document.getElementById('qsvgLiveProgress');
      const srcBar = document.getElementById('qsvgSourcesBar');
      if (btn) { btn.disabled = true; btn.textContent = 'Researching & Drawing...'; }
      const stages = [
        '1/3 Breaking prompt into objects, joints & physics...',
        '2/3 Querying Knowledge DB strokes & lighting shaders...',
        '3/3 Generating live frame-by-frame SVG animation...'
      ];
      let stIdx = 0;
      if (liveProg) { liveProg.style.display = 'block'; liveProg.textContent = stages[0]; }
      const stageTimer = setInterval(() => {
        stIdx = Math.min(stages.length - 1, stIdx + 1);
        if (liveProg) liveProg.textContent = stages[stIdx];
      }, 950);
      try {
        const res = await fetch('/api/studio/qwen-svg/generate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            prompt,
            style: qsvgActiveStyle,
            aspect_ratio: (document.getElementById('qsvgAspect') || {}).value || '9:16',
            title: document.getElementById('qsvgTitle')?.value || '',
            subtitle: document.getElementById('qsvgSubtitle')?.value || '',
            duration: _getTargetDurationSeconds(),
            enable_audio_code: (document.getElementById('qsvgAudioEnable')?.value || '1') === '1',
            research_web: ((document.getElementById('qsvgResearchWeb') || {}).value || '1') === '1',
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'SVG synthesis failed');
        qsvgLastSvg = data.svg || '';
        qsvgFramesSvg = Array.isArray(data.frames_svg) ? data.frames_svg : [];
        qsvgLastMeta = data;
        replayQsvgLiveDraw();
        const codePre = document.getElementById('qsvgCodePre');
        if (codePre) codePre.textContent = qsvgLastSvg;
        const pill = document.getElementById('qsvgMetaPill');
        if (pill) pill.textContent = `${data.aspect_ratio} · ${data.width}x${data.height} · ${data.style}`;
        ['btnQsvgReplay', 'btnQsvgPlayAudio', 'btnQsvgDownload', 'btnQsvgCodeToggle'].forEach(id => {
          const b = document.getElementById(id);
          if (b) b.disabled = false;
        });
        const srcs = data.research_sources || [];
        const rigLbl = data.rig || 'breath_tilt';
        const physLbl = data.physics || 'ambient_glow';
        const cr = data.critique_report || (data.blueprint && data.blueprint.critique_report) || {};
        const auditBadge = cr.passes_run
          ? `Critique Audit: ${cr.passes_run} passes · Fidelity ${cr.fidelity_score || 0}/100 · Color ${cr.color_score || 0}/100 (${cr.reference_source || 'Reference'})`
          : '';
        if (srcBar) {
          srcBar.style.display = 'block';
          srcBar.textContent = (auditBadge ? auditBadge + '  |  ' : '') + (srcs.length ? 'Sources: ' + srcs.join(' • ') + '  |  ' : '') + `Rig: ${rigLbl} · Physics: ${physLbl}`;
        }
        if (status) status.textContent = `Live drawing active (${Math.round(qsvgLastSvg.length / 1024)} KB SVG). Click "Render SVG Video (MP4)" for ${_getTargetDurationSeconds()}s export.`;
        refreshStep2Gate(false);
      } catch (err) {
        if (status) status.textContent = 'Error: ' + (err && err.message ? err.message : err);
        showToast('Qwen-SVG error: ' + (err && err.message ? err.message : err));
      } finally {
        clearInterval(stageTimer);
        if (liveProg) liveProg.style.display = 'none';
        if (btn) { btn.disabled = false; btn.textContent = 'Draw SVG Live'; }
      }
    }

    function toggleQsvgCode() {
      const wrap = document.getElementById('qsvgCodeWrap');
      if (!wrap) return;
      wrap.style.display = (wrap.style.display === 'none' || !wrap.style.display) ? 'block' : 'none';
    }

    function downloadCurrentSvg() {
      if (!qsvgLastSvg) return;
      const blob = new Blob([qsvgLastSvg], { type: 'image/svg+xml;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = qsvgLastMeta.svg_filename || 'cinecut_qwen_svg.svg';
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
    }

    function playQsvgAudioChime() {
      if (!qsvgLastSvg) return;
      try {
        const doc = new DOMParser().parseFromString(qsvgLastSvg, 'image/svg+xml');
        const cosines = Array.from(doc.querySelectorAll('cosine'));
        if (!cosines.length) {
          showToast('No CodeAudio <cosine> bands embedded in this SVG.');
          return;
        }
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (!AudioCtx) { showToast('WebAudio unsupported in this view.'); return; }
        const ctx = new AudioCtx();
        const now = ctx.currentTime;
        cosines.slice(0, 8).forEach(node => {
          const freq = Math.max(80, Math.min(2400, parseFloat(node.getAttribute('f') || '220')));
          const amp = Math.max(0.02, Math.min(0.28, parseFloat(node.getAttribute('a') || '0.15'))) * 0.4;
          const t0 = parseFloat(node.getAttribute('t') || '0');
          const dur = Math.max(0.2, Math.min(2.0, parseFloat(node.getAttribute('dur') || '0.8')));
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          osc.type = 'sine';
          osc.frequency.setValueAtTime(freq, now + t0);
          gain.gain.setValueAtTime(0.0001, now + t0);
          gain.gain.exponentialRampToValueAtTime(amp, now + t0 + 0.05);
          gain.gain.exponentialRampToValueAtTime(0.0001, now + t0 + dur);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(now + t0);
          osc.stop(now + t0 + dur + 0.02);
        });
        showToast('Playing C-DCT CodeAudio harmonic preview...');
      } catch (err) {
        showToast('CodeAudio preview unavailable: ' + err);
      }
    }

    async function exportQsvgToVideoAndClips() {
      if (!qsvgLastSvg) return;
      const btn = document.getElementById('btnQsvgExportMp4');
      const status = document.getElementById('qsvgStatusMsg');
      if (btn) { btn.disabled = true; btn.textContent = 'Rendering MP4...'; }
      if (status) status.textContent = 'Capturing vector animation frames to MP4...';
      try {
        const res = await fetch('/api/studio/qwen-svg/export-video', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            svg_code: qsvgLastSvg,
            aspect_ratio: document.getElementById('qsvgAspect')?.value || '9:16',
            duration: parseFloat(document.getElementById('qsvgDuration')?.value || '3.5'),
            fps: 24,
            filename_prefix: 'qsvg_cover',
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'MP4 export failed');
        const box = document.getElementById('qsvgVideoOut');
        const player = document.getElementById('qsvgVideoPlayer');
        const msg = document.getElementById('qsvgVideoOutMsg');
        if (box) box.style.display = 'block';
        if (player) player.src = data.video_url;
        if (msg) msg.textContent = `Rendered ${data.filename} (${data.duration}s) — added to Step 2 Clips!`;
        if (data.filename) {
          selectedClips.add(data.filename);
          await loadClips();
        }
        if (status) status.textContent = `Exported ${data.filename} and synced with Step 2 Clips.`;
        showToast('Qwen-SVG MP4 rendered & added to Clips!');
      } catch (err) {
        if (status) status.textContent = 'Render failed: ' + (err && err.message ? err.message : err);
        showToast('MP4 render failed');
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = 'Render MP4 & Add to Clips'; }
      }
    }

    let vizLoadedOnce = false;
    function initVisualizeView() {
      const frame = document.getElementById('vizPreviewFrame');
      if (frame && (!vizLoadedOnce || !frame.getAttribute('src'))) {
        vizLoadedOnce = true;
        loadVisualizePreview();
      }
    }

    function onVizPresetChanged() {
      const sel = document.getElementById('vizPresetSel');
      if (sel && sel.value !== 'custom') {
        loadVisualizePreview();
      }
    }

    function applyVizCustomTopic(txt) {
      const sel = document.getElementById('vizPresetSel');
      const inp = document.getElementById('vizPromptInput');
      if (sel) sel.value = 'custom';
      if (inp) inp.value = txt;
      loadVisualizePreview();
    }

    function setVizTheme(th) {
      const frame = document.getElementById('vizPreviewFrame');
      try {
        if (frame && frame.contentWindow && frame.contentWindow.__studio && typeof frame.contentWindow.__studio.setTheme === 'function') {
          frame.contentWindow.__studio.setTheme(th);
          return;
        }
      } catch (_) {}
      loadVisualizePreview();
    }

    function seekVizStageStep(idx) {
      const frame = document.getElementById('vizPreviewFrame');
      try {
        if (frame && frame.contentWindow && frame.contentWindow.__studio && typeof frame.contentWindow.__studio.seekStep === 'function') {
          frame.contentWindow.__studio.seekStep(idx);
          const btns = document.querySelectorAll('#vizStepScrubber button');
          btns.forEach((b, i) => b.classList.toggle('btn-primary', i === idx));
        }
      } catch (_) {}
    }

    async function loadVisualizePreview() {
      const preset = (document.getElementById('vizPresetSel') || {}).value || 'turbofan-studio';
      const prompt = ((document.getElementById('vizPromptInput') || {}).value || '').trim();
      const theme = (document.getElementById('vizThemeSel') || {}).value || 'dark';
      const status = document.getElementById('vizStatusMsg');
      const pill = document.getElementById('vizMetaPill');
      const btn = document.getElementById('btnVizPreview');
      const frame = document.getElementById('vizPreviewFrame');
      const scrub = document.getElementById('vizStepScrubber');
      const srcBar = document.getElementById('vizSourcesBar');
      if (preset === 'custom' && !prompt) {
        if (status) status.textContent = 'Enter a concept above (or click a topic pill) then click Load Interactive Stage.';
        return;
      }
      if (btn) { btn.disabled = true; btn.textContent = 'Loading 3D / Diagram...'; }
      if (status) status.textContent = preset === 'custom' ? 'Synthesizing custom Engine C diagram via Wikipedia + Qwen2.5-1.5B...' : `Loading 3D CAD cutaway (${preset})...`;
      try {
        const res = await fetch('/api/studio/visualize/preview', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ preset, prompt, theme }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Visualize preview failed');
        if (frame && data.preview_url) {
          frame.onload = () => {
            try {
              const st = frame.contentWindow && frame.contentWindow.__studio;
              if (st && typeof st.setTheme === 'function') st.setTheme(theme);
              if (st && Array.isArray(st.steps) && scrub) {
                scrub.innerHTML = st.steps.map((s, i) =>
                  `<button type="button" class="btn btn-sm ${i === 0 ? 'btn-primary' : ''}" onclick="seekVizStageStep(${i})">${i + 1}. ${(s.title || s.tab || ('Step ' + (i + 1))).slice(0, 22)}</button>`
                ).join('');
              }
            } catch (_) {}
          };
          frame.src = data.preview_url;
        }
        if (pill) pill.textContent = `${data.slug || preset} · ${data.mode === 'custom' ? 'Engine C Diagram' : '3D WebGL CAD'} · ${theme}`;
        if (srcBar) {
          if (data.reality_context) {
            srcBar.style.display = 'block';
            srcBar.textContent = 'Reference Context: ' + data.reality_context;
          } else {
            srcBar.style.display = 'none';
          }
        }
        if (status) status.textContent = `Interactive stage active (${data.title}). Scrub steps below preview or click Render Educational Video (MP4).`;
        refreshStep2Gate(false);
      } catch (err) {
        if (status) status.textContent = 'Visualize error: ' + (err && err.message ? err.message : err);
        showToast('Visualize error: ' + (err && err.message ? err.message : err));
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = 'Load Interactive Stage'; }
      }
    }

    bootWithSplash();
  </script>
</body>
</html>
"""
