# VoxelLive 4.0.1 — Full Source (Gift Icon + Public Overlay + Preset Sharing)

This is a complete repository source package assembled from the latest VoxelLive Android/Windows Cloudflare-ready source available in this conversation, with the Gift Icon Share Preset patch applied on top.

## Included

- Android Kotlin/Gradle application source.
- Windows desktop Python application source.
- Bundled dashboard (`app.imy`) with Gift Icon controls in the Add Gift Rule modal.
- Gift Icon settings: uploaded image/custom icon URL, Custom Text, Show Gift Information, sender selection, animation, and display duration.
- Public OBS Gift Overlay with transparent background, refined centered layout, quantity badge, Minecraft Ten Custom Text, Minecraft Seven sender line, glow/rotate/pulse effects, and no extra fallback gift emoji.
- Cloudflare Worker + Durable Object configuration and GitHub deployment workflow.
- Automatic overlay provisioning/client code and simulation event forwarding contained in the app source.
- Share Preset attachment support: the `VLXG1` format carries Gift Icon rule data and uploaded image data; legacy preset codes remain importable.
- GitHub Actions workflows for Android APK, Windows EXE, and Cloudflare Worker deployment.
- Unit tests and project documentation.

## Upload to GitHub

1. Extract this ZIP.
2. Upload the *contents* of the extracted project folder to the root of the target repository (not an extra nested wrapper folder).
3. Make sure `.github/workflows/` exists in the repository. If GitHub's web upload skips hidden folders, create these three files manually from the included files:
   - `.github/workflows/android.yml`
   - `.github/workflows/windows.yml`
   - `.github/workflows/deploy-cloudflare.yml`
4. If this is a new repository, add repository Actions secrets:
   - `CLOUDFLARE_API_TOKEN`
   - `CLOUDFLARE_ACCOUNT_ID`
   The secret values are never included in this ZIP.

## Build / deploy order

- Build APK with `Build VoxelLive Android APK` after app source changes.
- Build Windows EXE with `Build VoxelLive Windows Desktop EXE` after app source changes.
- Deploy the Worker with `Deploy VoxelLive Public Overlay` after `public-overlay/worker.js` changes.
- A Worker-only layout update does not require rebuilding the Android APK or Windows EXE.

## Preset Share behavior

- New shared preset codes use `VLXG1` and include an attachment containing the Gift Icon rule settings and uploaded icon image data.
- The Worker expires stored preset attachments after 90 days and limits each attachment payload to 4 MB.
- External image URLs are stored as URL references; only uploaded image data is embedded in the attachment.
- Older preset codes can still be imported, but do not contain Gift Icon image attachments.

## Verification performed on this package

- 39 Python unit tests passed locally.
- Python syntax compilation passed for the Android runtime modules and Windows desktop entrypoint.
- Cloudflare Worker JavaScript syntax check passed.
- Bundled dashboard JavaScript syntax check passed.
- The `app.imy` payload ZIP was validated.

These checks do not replace GitHub Actions. APK/EXE compilation and live Cloudflare/OBS end-to-end behavior must still be confirmed by running the workflows and testing the deployed application.
