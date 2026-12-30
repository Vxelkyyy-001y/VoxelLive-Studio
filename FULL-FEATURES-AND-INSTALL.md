# VoxelLive 4.0.1 - Full Feature Source

This package combines the complete Android + Windows source in the Cloudflare-ready Simulation Fix archive with the Preset Gift Icon Sharing patch.

## Included feature set

- Android APK source and Windows desktop EXE source.
- TikTok LIVE event system and existing event command handling from the base source.
- Gift Icon settings and Public OBS Overlay worker.
- Cloudflare Worker deployment workflow.
- Automatic Public Overlay registration/client integration included in the base source.
- Simulation Gift event forwarding included in the base source.
- Refined centered overlay layout; extra fallback gift emoji is not rendered.
- Gift Icon fields and uploaded image data are included in Share Preset payloads.
- New preset share codes use the `VLXG1` prefix; the Worker stores share attachments with a 90-day expiry and 4 MB payload cap.
- GitHub Actions workflows for Android, Windows, and Cloudflare deployment.

## Repository setup

Upload the contents of this folder to the root of the same GitHub repository. The `.github/workflows` folder is included in this archive. Existing GitHub Secrets are not included in source files; for a new repository, add `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` under Settings -> Secrets and variables -> Actions.

## Build and deploy

1. Build APK using `Build VoxelLive Android APK`.
2. Build EXE using `Build VoxelLive Windows Desktop EXE`.
3. Deploy the Worker using `Deploy VoxelLive Public Overlay` when `public-overlay/worker.js` changes.
4. APK and EXE should be rebuilt after app payload/Python changes. They do not need to be rebuilt for Worker-only visual changes.

## Important limitations

- The Cloudflare Worker must be deployed from the `public-overlay` directory using the included Wrangler config and the repository's Cloudflare secrets.
- Share Preset image attachments expire after 90 days and are limited to 4 MB per attachment according to the Worker implementation.
- External icon URLs remain references; only uploaded image data is embedded into the share attachment.
- These files have not yet been built on GitHub Actions in this session. A green Actions run is still required to confirm APK/EXE build success.
