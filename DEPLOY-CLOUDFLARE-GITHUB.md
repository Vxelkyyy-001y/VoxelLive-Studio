# Deploy Cloudflare untuk VoxelLive

Dokumen ini menjelaskan deployment awal Public Gift Overlay Worker dari GitHub Actions.

## File yang harus ada di root repository

- `public-overlay/worker.js`
- `public-overlay/wrangler.toml`
- `.github/workflows/deploy-cloudflare.yml`

Workflow Android dan Windows tetap berada di `.github/workflows/`.

## Sebelum menjalankan workflow

Di repository GitHub, buka **Settings → Secrets and variables → Actions → New repository secret** dan tambahkan:

- `CLOUDFLARE_API_TOKEN` — API Token Cloudflare. Simpan sebagai secret; jangan tulis di file source, commit, issue, atau chat.
- `CLOUDFLARE_ACCOUNT_ID` — Account ID dari dashboard Cloudflare (bukan Zone ID).

Gunakan token dengan izin minimum yang dibutuhkan untuk membuat/deploy Workers dan Durable Objects pada akun tersebut. Jangan gunakan Global API Key.

## Jalankan deployment pertama

1. Pastikan source project sudah ada di branch `main` atau `master` pada repository VoxelLive.
2. Buka tab **Actions**.
3. Pilih **Deploy VoxelLive Public Overlay**.
4. Tekan **Run workflow** pada branch yang berisi source.
5. Tunggu job selesai dengan tanda hijau.
6. Di Cloudflare Dashboard → **Workers & Pages**, buka Worker bernama `voxellive-public-overlay`.
7. Periksa endpoint `/health`. Respons yang diharapkan berisi `ok: true` dan nama layanan VoxelLive Public Gift Overlay.

## Catatan status integrasi aplikasi

Deployment ini menerbitkan API overlay dan halaman OBS. Ini belum otomatis membuat URL untuk akun VoxelLive saat pendaftaran/login dan belum menampilkan link di dashboard utama. Integrasi sisi aplikasi (membuat ID overlay per akun, menyimpan kredensial penulisan secara aman, mengambil ulang URL saat login, dan menampilkan tombol Copy di dashboard) merupakan tahap lanjutan setelah Worker online.

URL Worker bukan Public Overlay URL milik pengguna. Nantinya aplikasi akan menghasilkan URL overlay unik berbentuk `https://<worker-domain>/o/<overlay-id>`.
