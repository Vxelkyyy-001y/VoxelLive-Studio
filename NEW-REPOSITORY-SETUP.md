# Setup repository VoxelLive 4.0

ZIP ini berisi root repository lengkap. Buat repository GitHub dengan visibility **Private**, lalu upload semua isi folder source ke root repository.

## File/folder utama

- `.github/workflows/android.yml` — build APK Android.
- `.github/workflows/windows.yml` — build EXE Windows.
- `app/` — source Android dan payload VoxelLive.
- `windows/` — host desktop Windows.
- `tests/` — unit tests.
- `build.gradle.kts`, `settings.gradle.kts`, `gradle.properties` — konfigurasi Android/Gradle.

Tidak ada folder `bridge/` Windows Bridge lama. Jangan menghapus `app/src/main/python/local_launcher.py`, `app/src/main/python/event_system.py`, `app/src/main/assets/voxel_payload/`, atau source fitur lama yang masih digunakan.

## Jika `.github` tidak ikut terunggah

Pilih **Add file → Create new file**, lalu buat dua file berikut:

- `.github/workflows/android.yml`
- `.github/workflows/windows.yml`

Salin isi dari file workflow dengan nama yang sama di ZIP source ini.

## Jalankan build

- **Actions → Build VoxelLive Android APK → Run workflow** untuk APK.
- **Actions → Build VoxelLive Windows Desktop EXE → Run workflow** untuk EXE.

Build hanya dinyatakan berhasil jika job GitHub Actions selesai hijau dan artifact berhasil diunggah. File source ini belum merupakan APK atau EXE yang sudah dibuild.

## Toolchain

Android: Java 17, Python 3.14 untuk Chaquopy, Android SDK 34, Gradle 8.7, AGP 8.5.2, Kotlin 2.0.21, Chaquopy 17.0.0.

Windows: Python 3.14 x64, TikTokLive/Pydantic/websockets/aiohttp dependencies, PyInstaller.

## Catatan

Backend utama dalam `app.imy` menyertakan `server.pyc` terkompilasi. File itu dipertahankan dari source yang diunggah. Repository sebaiknya tetap Private dan jangan memasukkan token/credential pribadi.
