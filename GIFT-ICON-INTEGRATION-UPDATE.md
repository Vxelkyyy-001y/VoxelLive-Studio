# Gift Icon integration update — VoxelLive 4.0.1

Gift Icon is now placed inside the existing **Add a gift rule / Edit gift rule** modal, directly after Emoji and before Minecraft commands. The old Gift command mapping remains intact.

## Included controls

- Enable Gift Icon per gift.
- Upload PNG, JPG, or WebP icon (compressed to a small WebP data URL before saving).
- Custom Text using Minecraft Ten v2.
- Optional HTTPS icon URL; if neither upload nor URL is provided, the TikTok gift image is used.
- One Show Gift Information toggle for both gift amount and sender line.
- Sender source: `{PlayerName}` handle or `{Username}` display name.
- Animation selection: Glow + Rotate + Pulse, Glow, Rotate, Pulse, or None.
- Duration setting from 1,500 to 12,000 ms.

Per-gift settings are stored in the account-specific `gift_overlay/config.json` file through the new local `/api/gift-overlay/rules` endpoints. The main dashboard gets these settings when Gift Rules load and saves them automatically when a gift rule is edited.

## Setup after uploading to GitHub

1. Upload the full repository contents, including `.github/workflows/`.
2. Build the Android APK and Windows EXE with the existing Actions workflows.
3. Deploy/redeploy `public-overlay/worker.js` to Cloudflare Workers + Durable Objects from the `public-overlay/` directory using `wrangler deploy`. This Worker update adds data-URL icon support and animation selection.
4. Run VoxelLive and open `http://127.0.0.1:8766/gift-overlay-settings` on the same device/computer. Enter the HTTPS Worker origin, enable the overlay, then create/get the unique Public Overlay URL.
5. Open Gift Rules → Add gift / Edit gift. Configure Gift Icon for the selected gift. Add the Public Overlay URL to OBS as a Browser Source.

## Verification performed

- Python unit tests: 25 passed.
- JavaScript syntax checks: `web/app.js` and `public-overlay/worker.js` passed.
- `app.imy` ZIP integrity check passed.

APK/EXE GitHub builds, live TikTok gift delivery, Cloudflare deployment, and OBS rendering have not been run here. Those require the user's GitHub/Cloudflare accounts and actual device/OBS testing. Minecraft fonts are loaded from the official Minecraft host at runtime, so OBS needs internet access and the font host must allow the request.
