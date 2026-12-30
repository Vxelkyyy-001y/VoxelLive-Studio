# Upload source VoxelLive ke GitHub

1. Extract ZIP ini di komputer.
2. Buka folder `VoxelLive-4.0.1-Android-Windows-Full` hasil extract.
3. Upload **isi folder** tersebut ke root repository GitHub, bukan folder pembungkus dari ZIP.
4. Pastikan folder tersembunyi `.github` ikut masuk. ZIP ini sudah memuat:
   - `.github/workflows/android.yml`
   - `.github/workflows/windows.yml`
5. Jika GitHub web uploader tidak menampilkan `.github`, buat dua file tersebut secara manual dengan path persis seperti di atas dan salin isi file yang ada di folder `.github/workflows` pada source ini.
6. Buka tab **Actions**, pilih workflow APK atau EXE, lalu tekan **Run workflow**.

Build yang hijau belum otomatis membuktikan TikTok LIVE, Minecraft Bedrock, atau Public Overlay sudah diuji di perangkat. Periksa log Actions dan lakukan pengujian perangkat setelah artifact berhasil dibuat.
