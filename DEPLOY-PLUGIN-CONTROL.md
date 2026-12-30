# Deploy Plugin Control (Worker add-on)

Plugin Control adalah Worker tambahan. Jangan replace atau edit langsung Worker produksi `voxellive-cloud` tanpa meninjau source dan migrasinya.

## 1. Buat D1 database

1. Cloudflare Dashboard → **Workers & Pages → D1 SQL Database**.
2. Buat database bernama `voxellive-plugin-control`.
3. Salin Database ID dari detail database.
4. Buka `plugin-control/wrangler.toml`, ganti `REPLACE_WITH_D1_DATABASE_ID` dengan ID tersebut.

## 2. Set Worker secrets

Setelah Worker `voxellive-plugin-control` dibuat/terdeploy, atur **Settings → Variables and Secrets**:

- Secret `PLUGIN_STUDIO_ADMIN_KEY`: nilai acak panjang minimal 24 karakter.
- Secret `OVERLAY_ENCRYPTION_KEY`: nilai acak panjang minimal 32 karakter. Simpan cadangannya dengan aman; kehilangan key ini membuat encrypted overlay write token lama tidak dapat dipulihkan.

`VOXELCLOUD_URL` dan `PUBLIC_OVERLAY_URL` sudah menjadi vars di `wrangler.toml`.

## 3. GitHub secrets

Di repo utama Plugin Studio → Settings → Secrets and variables → Actions, tambahkan:

- `CLOUDFLARE_API_TOKEN`: token Cloudflare dengan izin deploy Worker dan akses D1 yang diperlukan.
- `CLOUDFLARE_ACCOUNT_ID`: Account ID Cloudflare.

Jangan simpan token ke commit atau kirim token melalui chat.

## 4. Buat workflow dengan Create new file

Ikuti bagian C pada `GITHUB-CREATE-FILES.md` dan buat `.github/workflows/deploy-plugin-control.yml`. Workflow menerapkan `schema.sql` pada D1 remote lalu deploy Worker.

## 5. Masukkan URL Worker ke Studio

Setelah deploy, buka VoxelLive Plugin Studio → Settings. Masukkan URL Worker `https://voxellive-plugin-control.<subdomain>.workers.dev` dan Admin API Key yang sama dengan secret `PLUGIN_STUDIO_ADMIN_KEY`.

## Batas integrasi saat ini

Worker ini mengharapkan endpoint validasi sesi pada `VOXELCLOUD_URL` (`/api/auth/me`, dengan fallback `/api/auth/validate`). Respons perlu mengandung `ok: true` dan ID account di salah satu field `user.id`, `user.user_id`, `user.account_id`, `data.user_id`, atau `data.account_id`. Format sebenarnya dari Worker VoxelCloud kamu belum diperiksa, jadi endpoint autentikasi harus diuji sebelum mengaktifkan approval pelanggan. Worker ini juga belum terhubung end-to-end ke runtime Android `server.pyc`.

URL overlay dibuat per `account_id`, bukan per nama aplikasi dan bukan username TikTok. Block mencegah push baru dari akun tersebut; re-approval mempertahankan URL overlay yang sudah sama.
