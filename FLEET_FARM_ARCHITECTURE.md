# 📱 Industrial Phone Farm: Universal Multi-Platform Control

Control **1 to 1,000+ Android phones** simultaneously across all major social networks directly from a unified Web Dashboard or CLI.

---

## 🌟 Universal Social Media Coverage

| Platform | Supported Actions via Central Agent | Execution Method |
| :--- | :--- | :--- |
| **Instagram** | • Post Reel<br>• Post to Feed<br>• Post Story<br>• Send Direct Message (DM) | Native Accessibility + Deep-link Intent |
| **WhatsApp** | • Send Direct Message (by Phone #)<br>• Post WhatsApp Status (Story) | `api.whatsapp.com/send` + Accessibility auto-send |
| **Twitter / X** | • Post Tweet<br>• Post Tweet with Video/Image<br>• Send DM | `com.twitter.android` Compose Intent + auto-post |
| **LinkedIn** | • Publish Post / Article update<br>• Share Image/Video | `com.linkedin.android` Share Intent + auto-publish |
| **YouTube** | • Upload YouTube Short | `com.google.android.youtube` Shorts Flow |

---

## 🖥️ Central Mission Control Web Dashboard

Open **`http://localhost:8000/`** to access the live Mission Control UI:

- **Platform Switcher**: Instantly switch between Instagram, WhatsApp, Twitter/X, LinkedIn, and YouTube tabs.
- **Dynamic Action Selector**: Fields automatically adjust based on the action selected (e.g., recipient username/phone number for DMs, video dropdown for Reels/Stories).
- **Media File Dropdown**: Automatically lists all edited videos and images from your `output/` folder.
- **Device Selector**: Broadcast to **ALL 1,000 phones** with one click, or lock to a specific device.
- **Live Event Log**: Real-time terminal feed showing what each phone is currently executing.

---

## ⚡ How the Agent Operates When Unlocked

1. **Wake & Unlock Detection**:
   - When a job arrives via WebSocket, the APK acquires a temporary `WakeLock` (`SCREEN_BRIGHT_WAKE_LOCK | ACQUIRE_CAUSES_WAKEUP`).
   - If the screen is on swipe-to-unlock or no passcode, it automatically wakes up the screen.
2. **Native Accessibility Control**:
   - The app's `FleetAccessibilityService` uses Android's native OS capabilities:
     - `clickText("Send")` or `clickText("Post")`
     - `setText("Your viral caption or message")`
     - `dispatchGesture()` for taps and swipes
   - It operates the **genuine official apps** on real devices with authentic carrier IPs. Zero third-party web API bans!

---

## 💻 CLI Commands (Alternative to Web UI)

You can also trigger any action directly from the terminal:

### 1. Send Instagram DM
```bash
python3 fleet_cli.py dispatch --platform instagram --action send_dm \
  --recipient @artcurator \
  --text "Hey! Check out our latest street art mural 🔥"
```

### 2. Send WhatsApp Message
```bash
python3 fleet_cli.py dispatch --platform whatsapp --action whatsapp_message \
  --recipient +14155552671 \
  --text "Hello! Here is the link to our new artwork release: https://slumart.org"
```

### 3. Post to X / Twitter
```bash
python3 fleet_cli.py dispatch --platform twitter --action tweet \
  --text "Fresh 3D street mural just dropped in the slums! 🎨 Watch how it was made."
```

### 4. Post WhatsApp Status across 1,000 Phones
```bash
python3 fleet_cli.py dispatch --all --platform whatsapp --action whatsapp_status \
  --media sample_test_viral.mp4
```

### 5. Publish LinkedIn Post
```bash
python3 fleet_cli.py dispatch --platform linkedin --action linkedin_post \
  --text "Empowering communities through street art. Full story below."
```
