# Gift Icon + Public OBS Overlay

## Pengaturan di VoxelLive

Pengaturan per-gift berada langsung di Dashboard → Gift Rules → Add gift / Edit. Di dalam modal yang sama dengan Gift Catalog, bagian **Gift Icon Settings** menyediakan toggle, upload gambar, Custom Text, URL icon opsional, Show Gift Information, pilihan sender, animasi, dan durasi. Pengaturan otomatis tersimpan per gift dan per akun VoxelLive.

Alamat HTTPS Cloudflare Worker dan Public Overlay URL tetap dikelola dari halaman lokal `http://127.0.0.1:8766/gift-overlay-settings` pada perangkat yang menjalankan VoxelLive.

## Font overlay

- Custom Text: Minecraft Ten v2.
- Sender (`By ...`): Minecraft Seven v2.

Worker memuat kedua WOFF2 dari domain resmi Minecraft saat overlay dibuka. File font tidak disalin atau didistribusikan ulang dalam repository. OBS Browser Source perlu koneksi internet. Bila font eksternal tidak dapat dimuat, CSS menggunakan fallback Arial/Helvetica.

## Deploy Cloudflare

Dari folder `public-overlay/`, gunakan Wrangler yang sudah login ke akun Cloudflare:

```bash
wrangler deploy
```

Worker menggunakan Durable Object bernama `OverlayRoom`; konfigurasi binding dan SQLite migration sudah ditulis di `wrangler.toml`. Setelah deploy, cek endpoint `/health` pada domain Worker. Salin origin HTTPS Worker ke halaman Gift Overlay Settings VoxelLive, lalu tekan **Create / Get Public URL**. Masukkan URL unik yang dihasilkan ke OBS sebagai Browser Source.

## Privasi dan batasan

Public Overlay URL memang dapat dibuka tanpa login untuk ditampilkan di OBS. URL tersebut hanya membaca tampilan Gift. Pengiriman event memerlukan write token privat yang disimpan dalam data lokal VoxelLive. Jangan membagikan write token.

Kontrol per-gift terintegrasi dengan modal **Add a gift rule** pada dashboard yang dibundel di `app.imy`. Halaman `/gift-overlay-settings` hanya mengatur koneksi Worker dan URL publik.
