# VoxelLive Plugin Studio 0.3.1 — Source

Project ini berasal dari source VoxelLive 4.0.1 yang kamu unggah. Bagian Windows ditata menjadi aplikasi desktop **VoxelLive Plugin Studio** dengan Create Application, My Applications, editor Gift/Follow/Like/Share, Gift Catalog + search, Gift Icons, Minecraft Map, Public Overlay, Build, dan Application Permissions.

## Apa yang sudah dibuat di source ini

- Windows desktop GUI berjalan dalam jendela sendiri melalui pywebview/WebView2; bukan halaman Chrome yang dibuka manual.
- Overview menyediakan form Create Application: nama dan icon wajib.
- Workspace per aplikasi menyimpan konfigurasi pabrik dan membuat ZIP Android source pelanggan.
- Event Editor memiliki Gift, Follow, Like, Share dan command multi-line. Spasi di dalam argument command dipertahankan; satu command per baris dan `/` ditambahkan bila belum ada.
- Catalog Search mencari gift dari daftar yang diimpor (JSON) dan gift rules. Katalog realtime tetap merupakan fungsi runtime TikTokLive, bukan fetch langsung di Windows Studio.
- Gift Icon menyimpan gambar dan Custom Text per gift.
- Minecraft `.mcworld` dapat dilampirkan ke source ZIP sebagai asset.
- Menu Application Permissions memanggil Plugin Control Worker. Saat Approve, Worker membuat atau mempertahankan satu URL overlay berdasarkan **account_id VoxelLive**, tidak berdasarkan aplikasi atau username TikTok.
- Android customer app starts its own local WebSocket runtime through the foreground service when opened; the dashboard shows the live private LAN link and copyable `/connect ws://...` command for port `6464`.
- D1 schema dan Plugin Control Worker ada di `plugin-control/`; Worker ini adalah add-on terpisah, bukan pengganti `voxellive-cloud` produksi.

## Penting: batas implementasi yang belum boleh dianggap selesai

1. `Create Customer Package` menghasilkan **ZIP Android source**, bukan APK siap instal.
2. Android runtime yang diwarisi dari VoxelLive 4.0.1 masih menggunakan layar autentikasi/dasbor lama. Mode factory read-only, admin approval di layar Android, LAN-only firewall/source-subnet restriction, dan koneksi event ke Plugin Control Worker **belum selesai diintegrasikan end-to-end**. WebSocket lokal otomatis dimulai saat aplikasi dibuka dan link/command LAN ditampilkan di dashboard, tetapi pembatasan akses berdasarkan subnet masih harus ditambahkan dan diuji.
3. `factory-config.json` sudah ditanam dalam paket source dan disalin ke direktori data Android. Saat runtime mulai, konfigurasi Like/Share dibuat satu kali ke `event_system.json`; konfigurasi Gift/Follow factory belum diterapkan ke backend `server.pyc`. Karena itu jangan menganggap semua editor Studio otomatis mengubah perilaku APK saat ini.
4. Minecraft WebSocket sekarang default bind ke `0.0.0.0` agar perangkat lain di jaringan lokal dapat menjangkau port 6464. Ini bukan filter LAN-only yang ketat; jangan melakukan port-forwarding ke internet. Pembatasan koneksi berdasarkan subnet perlu ditambahkan dan diuji di Android.
5. Endpoint validasi akun VoxelCloud dalam Plugin Control Worker perlu dicocokkan dengan response Worker VoxelCloud milikmu. Integrasi ini belum diuji terhadap akun nyata.
6. TikTokLive adalah library tidak resmi dan butuh uji LIVE nyata; tidak ada klaim koneksi TikTok berhasil sebelum diuji.
7. Map `.mcworld` saat ini disertakan sebagai asset; belum diimpor otomatis ke Minecraft world folder.
8. Build Windows Setup dan Android APK belum diuji pada GitHub Actions dari repository milikmu. Status build baru diketahui setelah workflow berjalan.

## Struktur

```text
windows/                         Windows Studio GUI + local API
plugin-control/                  Worker approval + account overlay mapping
public-overlay/                  Existing OBS overlay Worker source
app/                             Android source template
GITHUB-CREATE-FILES.md            Exact GitHub Add file → Create new file recipes
DEPLOY-PLUGIN-CONTROL.md          Cloudflare setup notes
```

## Build Windows app

1. Buat repository GitHub baru, lalu upload seluruh isi folder project ini ke root repo.
2. Karena folder `.github` kadang tidak ikut saat upload, buka GitHub → **Add file → Create new file**.
3. Buat `.github/workflows/windows.yml`, lalu salin isi workflow dari `GITHUB-CREATE-FILES.md`.
4. Tab **Actions** → **Build VoxelLive Plugin Studio Windows Setup** → **Run workflow**.
5. Unduh artifact. File Setup hanya tersedia jika workflow berhasil hijau.

## Buat APK pelanggan

Di Studio, klik Create Customer Package untuk mengunduh ZIP source Android. Ekstrak dan upload isi ZIP tersebut ke repository pelanggan. Lalu buat file `.github/workflows/build-customer-apk.yml` lewat Create new file dengan isi dari `GITHUB-CREATE-FILES.md`. APK baru tersedia bila workflow Android sukses.

## Deploy Plugin Control (opsional sampai integrasi runtime selesai)

Ikuti `DEPLOY-PLUGIN-CONTROL.md`. Jangan menimpa atau mengganti Worker `voxellive-cloud` yang sudah berjalan. Gunakan Worker add-on `voxellive-plugin-control` dan D1 terpisah.
