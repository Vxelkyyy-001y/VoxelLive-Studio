# Gift Icon ikut Share Preset

VoxelLive kini membungkus kode preset lama menjadi kode `VLXG1` yang membawa lampiran Gift Icon. Isi lampiran mencakup rule Gift Icon per preset, Custom Text, pilihan sender, animasi, durasi, URL gambar, dan gambar upload `icon_data` (WebP data URL).

## Cara kerja

1. Saat Share Preset, VoxelLive membuat kode preset legacy seperti sebelumnya.
2. VoxelLive mengirim lampiran Gift Icon dari preset aktif ke Durable Object milik Public Overlay Worker.
3. Aplikasi membuat kode gabungan `VLXG1.<legacy-code-base64url>.<public-id>.<share-id>`.
4. Saat Import, VoxelLive mengimpor preset legacy, mengambil lampiran Gift Icon dari Worker, lalu menyimpannya pada preset baru yang aktif.

Kode lampiran hanya dapat dibaca oleh orang yang menerima kode gabungan. Upload membutuhkan write token yang tersimpan lokal; token tidak dimasukkan ke dalam kode atau lampiran. Lampiran akan kedaluwarsa setelah 90 hari. Maksimum payload lampiran adalah 4 MB, maksimum 300 Gift Rules, dan gambar upload mengikuti batas gambar Gift Icon yang sudah ada.

## Kompatibilitas

- Kode preset lama tetap dapat diimpor, tetapi tidak membawa lampiran Gift Icon.
- Kode baru berawalan `VLXG1.` dan membawa Gift Icon.
- Gift Icon disimpan per preset aktif. Saat berpindah preset, VoxelLive mengaktifkan rules milik preset tersebut.
- Jika lampiran gagal diambil setelah preset legacy berhasil diimpor, aplikasi menampilkan peringatan bahwa preset masuk tetapi Gift Icon belum dipulihkan.

## Deployment

Perubahan Worker ada di `public-overlay/worker.js`, sehingga workflow `Deploy VoxelLive Public Overlay` perlu dijalankan setelah file tersebut di-commit. Dashboard berada di `app.imy`; APK dan EXE perlu dibangun ulang agar tombol Share/Import menggunakan format baru. Tidak ada migration atau Durable Object class baru.
