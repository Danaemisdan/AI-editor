# CineCut Studio — $0/Month Forever Production Hosting Blueprint

This entire production stack runs at **$0.00/month** with no VPS charges, no server sleep timeouts, and zero egress fees:

| Component | $0-Forever Host | Free Tier Limits | Why It Works |
| :--- | :--- | :--- | :--- |
| **Landing Website (`/`), Storefront & Admin Panel (`/admin`)** | **Cloudflare Workers** (`cloudflare_free_host/worker.js`) | `100,000` requests/day free forever, `0ms` sleep | Runs globally at the edge with zero monthly server cost |
| **Accounts, Rotating 10-Digit Code & Leak Alerts DB** | **Cloudflare D1 (SQLite)** (`cloudflare_free_host/schema.sql`) | `5 GB` storage + `5M` reads/day free forever | Instant SQL persistence for licenses, IPs & device fingerprints |
| **Everything-AI App Downloads (`.dmg`, `.exe`, `.AppImage`)** | **GitHub Releases** (`.github/workflows/build-desktop-all-os.yml`) | Up to **2.0 GB per file**, unlimited free downloads | CI auto-compiles macOS, Windows, and Linux standalone apps with CPU Torch + FFmpeg + AI weights |
| **Instant New-Device Leak Notifications** | **Discord Webhook / Telegram Bot API** | Unlimited free messages forever | Pings your phone whenever a license is opened on an unrecognized laptop or IP |

---

## 5-Minute Free Production Deploy

### 1. Deploy the $0 Website + Admin Panel on Cloudflare Workers & D1
```bash
cd cloudflare_free_host
npm install
npx wrangler login
npx wrangler d1 create cinecut_licensing
# Copy the returned database_id into cloudflare_free_host/wrangler.toml
npx wrangler secret put HMAC_SECRET   # enter any random passphrase
npm run init-db
npm run deploy
```
1. Grab your live URL: `https://cinecut-studio-cloud.<your-subdomain>.workers.dev`.
2. Inspect the initial 10-digit Admin Code cleanly from D1:
   ```bash
   npx wrangler d1 execute cinecut_licensing --remote --command "SELECT current_code FROM admin_auth WHERE id = 1;"
   ```
3. Put your Worker URL into `desktop_app/config.json` (`"license_server_url": "https://cinecut-studio-cloud.<your-subdomain>.workers.dev"`) BEFORE pushing a release tag so every downloaded desktop app enforces anti-leak hardware binding against your edge database.

### 2. Build & Host Everything-AI Desktop Apps on GitHub Releases ($0 Forever)
```bash
git add .
git commit -m "Release v1.0.0"
git tag v1.0.0
git push origin main --tags
```
GitHub Actions (`.github/workflows/build-desktop-all-os.yml`) builds native **macOS**, **Windows**, and **Linux** installers (`< 1.5 GB` with compact CPU PyTorch + FFmpeg + Whisper + YOLOv8n + YuNet + EasyOCR bundled cleanly) and publishes them straight to your GitHub Releases page.

### 3. Connect Download Links & Phone Leak Alerts in `/admin`
Open `https://cinecut-studio-cloud.<your-subdomain>.workers.dev/admin`, enter your 10-digit single-use passcode (it auto-rotates every login), and paste:
- **Alert Webhook URL**: your Discord/Telegram/Slack webhook URL for instant leak notifications
- **macOS / Windows / Linux CDN URLs**: your GitHub Releases asset links (`https://github.com/<user>/<repo>/releases/download/v1.0.0/...`)
