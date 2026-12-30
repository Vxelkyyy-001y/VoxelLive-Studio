# GitHub — Add file → Create new file

Folder `.github` kadang tidak terbawa saat meng-upload ZIP melalui browser GitHub. Karena itu, buat workflow di bawah satu per satu melalui **Add file → Create new file**. Masukkan path lengkap termasuk `.github/workflows/` di kolom nama file.

## A. Build Windows Plugin Studio

**File name:** `.github/workflows/windows.yml`

```yaml
name: Build VoxelLive Plugin Studio Windows Setup

on:
  workflow_dispatch:
  push:
    branches: [main, master]
    paths:
      - 'windows/**'
      - 'plugin-control/**'
      - 'app/**'
      - 'GITHUB-CREATE-FILES.md'
      - '.github/workflows/windows.yml'

permissions:
  contents: read

jobs:
  build-windows:
    runs-on: windows-latest
    timeout-minutes: 60
    steps:
      - name: Checkout
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.12'
          architecture: x64

      - name: Install Studio dependencies
        run: python -m pip install --upgrade -r windows/requirements.txt

      - name: Python syntax check
        run: python -m py_compile windows/studio_backend.py windows/desktop_app.py

      - name: JavaScript syntax check
        shell: pwsh
        run: node --check windows/studio_web/app.js

      - name: Run source tests
        run: python -m unittest discover -s tests -v

      - name: Build desktop executable
        shell: pwsh
        run: |
          python -m PyInstaller --noconfirm --clean --onefile --windowed `
            --name VoxelLive-Plugin-Studio `
            --paths windows `
            --add-data "windows/studio_web;windows/studio_web" `
            --add-data "app;source-template/app" `
            --add-data "build.gradle.kts;source-template/build.gradle.kts" `
            --add-data "settings.gradle.kts;source-template/settings.gradle.kts" `
            --add-data "gradle.properties;source-template/gradle.properties" `
            --collect-all webview `
            windows/desktop_app.py

      - name: Install Inno Setup
        run: choco install innosetup --yes --no-progress

      - name: Create Setup.exe
        shell: pwsh
        run: |
          $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
          if (!(Test-Path $iscc)) { throw "Inno Setup compiler not found" }
          & $iscc windows/installer.iss
          if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }

      - name: Upload Windows artifacts
        uses: actions/upload-artifact@v4
        with:
          name: VoxelLive-Plugin-Studio-Windows-0.3.1
          path: |
            dist/VoxelLive-Plugin-Studio.exe
            dist/VoxelLive-Plugin-Studio-Setup.exe
          if-no-files-found: error
          retention-days: 14
```

> Windows workflow membangun aplikasi desktop. Tidak melakukan build Android APK.

---

---

## B. Build Android APK dari source utama (opsional)

Workflow ini membangun APK VoxelLive 4.0.1 dari source utama. Ini bukan APK pelanggan khusus hasil konfigurasi Create Application.

**File name:** `.github/workflows/android.yml`

```yaml
name: Build VoxelLive Android APK

on:
  workflow_dispatch:
  push:
    branches: [main, master]
    paths:
      - 'app/**'
      - 'tests/**'
      - '.github/workflows/android.yml'

permissions:
  contents: read

jobs:
  android-apk:
    runs-on: ubuntu-24.04
    timeout-minutes: 60
    steps:
      - name: Checkout
        uses: actions/checkout@v4
      - name: Set up Java 17
        uses: actions/setup-java@v4
        with:
          distribution: temurin
          java-version: '17'
      - name: Set up Python 3.14 for Chaquopy
        uses: actions/setup-python@v5
        with:
          python-version: '3.14'
      - name: Set up Android SDK
        uses: android-actions/setup-android@v4
      - name: Install Android SDK 34
        run: sdkmanager --install "platform-tools" "platforms;android-34" "build-tools;34.0.0"
      - name: Set up Gradle 8.7
        uses: gradle/actions/setup-gradle@v4
        with:
          gradle-version: '8.7'
      - name: Verify source and run tests
        run: |
          test -f app/src/main/assets/voxel_payload/app.imy
          test -f app/src/main/assets/voxel_payload/requirements-common.imy
          python -m unittest discover -s tests -v
      - name: Build debug APK
        run: gradle --no-daemon :app:assembleDebug --stacktrace
      - name: Upload APK
        uses: actions/upload-artifact@v4
        with:
          name: VoxelLive-Android-Base-APK
          path: app/build/outputs/apk/debug/app-debug.apk
          if-no-files-found: error
          retention-days: 14
```

---

## C. Deploy Plugin Control Worker

Buat file ini di repository utama Plugin Studio.

**File name:** `.github/workflows/deploy-plugin-control.yml`

```yaml
name: Deploy VoxelLive Plugin Control

on:
  workflow_dispatch:
  push:
    branches: [main, master]
    paths:
      - 'plugin-control/**'
      - '.github/workflows/deploy-plugin-control.yml'

permissions:
  contents: read

jobs:
  deploy:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - name: Checkout
        uses: actions/checkout@v4

      - name: Check Worker configuration
        run: |
          test -f plugin-control/worker.js
          test -f plugin-control/wrangler.toml
          test -f plugin-control/schema.sql
          ! grep -q 'REPLACE_WITH_D1_DATABASE_ID' plugin-control/wrangler.toml

      - name: Apply D1 schema and deploy Worker
        working-directory: plugin-control
        env:
          CLOUDFLARE_API_TOKEN: ${{ secrets.CLOUDFLARE_API_TOKEN }}
          CLOUDFLARE_ACCOUNT_ID: ${{ secrets.CLOUDFLARE_ACCOUNT_ID }}
        run: |
          npx --yes wrangler@4 d1 execute voxellive-plugin-control --remote --file=schema.sql
          npx --yes wrangler@4 deploy
```

**GitHub repository secrets yang diperlukan:**

- `CLOUDFLARE_API_TOKEN`
- `CLOUDFLARE_ACCOUNT_ID`

Jangan menaruh token ke source code atau ke chat. Lihat `DEPLOY-PLUGIN-CONTROL.md` untuk D1 dan Worker secrets.

---

## D. Deploy Public Overlay Worker (opsional)

Workflow ini hanya untuk sengaja memperbarui source Worker overlay. Jangan jalankan jika kamu hanya ingin memakai Worker overlay yang sudah aktif.

**File name:** `.github/workflows/deploy-cloudflare.yml`

```yaml
name: Deploy VoxelLive Public Overlay

on:
  workflow_dispatch:
  push:
    branches: [main, master]
    paths:
      - 'public-overlay/**'
      - '.github/workflows/deploy-cloudflare.yml'

permissions:
  contents: read

jobs:
  deploy:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - name: Checkout
        uses: actions/checkout@v4
      - name: Verify Worker files
        run: |
          test -f public-overlay/worker.js
          test -f public-overlay/wrangler.toml
      - name: Deploy Worker
        uses: cloudflare/wrangler-action@v4
        with:
          apiToken: ${{ secrets.CLOUDFLARE_API_TOKEN }}
          accountId: ${{ secrets.CLOUDFLARE_ACCOUNT_ID }}
          workingDirectory: public-overlay
          wranglerVersion: '4'
          command: deploy
```

---

## E. Build APK pelanggan hasil Create Application

Buat file ini di **repository source pelanggan hasil Create Customer Package**, bukan di repository utama Plugin Studio.

**File name:** `.github/workflows/build-customer-apk.yml`

```yaml
name: Build VoxelLive Customer APK

on:
  workflow_dispatch:
  push:
    branches: [main, master]
    paths:
      - 'app/**'
      - '*.gradle.kts'
      - 'customer.properties'
      - '.github/workflows/build-customer-apk.yml'

permissions:
  contents: read

jobs:
  android-apk:
    runs-on: ubuntu-24.04
    timeout-minutes: 75
    steps:
      - name: Checkout
        uses: actions/checkout@v4

      - name: Verify generated customer project
        run: |
          test -f settings.gradle.kts
          test -f build.gradle.kts
          test -f app/build.gradle.kts
          test -f customer.properties
          test -f app/src/main/assets/factory-config.json
          test -f app/src/main/assets/voxel_payload/app.imy

      - name: Set up Java 17
        uses: actions/setup-java@v4
        with:
          distribution: temurin
          java-version: '17'

      - name: Set up Python 3.14 for Chaquopy
        uses: actions/setup-python@v5
        with:
          python-version: '3.14'

      - name: Set up Android SDK
        uses: android-actions/setup-android@v4

      - name: Install Android SDK 34
        run: |
          sdkmanager --install "platform-tools" "platforms;android-34" "build-tools;34.0.0"

      - name: Set up Gradle 8.7
        uses: gradle/actions/setup-gradle@v4
        with:
          gradle-version: '8.7'

      - name: Build debug APK
        run: gradle --no-daemon :app:assembleDebug --stacktrace

      - name: Verify APK exists
        run: test -s app/build/outputs/apk/debug/app-debug.apk

      - name: Upload customer APK
        uses: actions/upload-artifact@v4
        with:
          name: VoxelLive-Customer-APK
          path: app/build/outputs/apk/debug/app-debug.apk
          if-no-files-found: error
          retention-days: 14
```

> Workflow ini masih perlu dibuktikan berhasil pada GitHub Actions. Source hasil generator belum berarti APK siap dipakai.

---

## Cara membuat file lewat GitHub

1. Buka repository yang tepat.
2. Klik **Add file → Create new file**.
3. Tempel path lengkap di atas ke kolom nama file, misalnya `.github/workflows/windows.yml`.
4. Tempel seluruh isi YAML untuk file tersebut ke editor.
5. Klik **Commit changes**.
6. Ulangi untuk setiap workflow yang dibutuhkan. Bagian E hanya dibuat di repository customer source.
7. Buka tab **Actions** dan jalankan workflow.

**Workflow yang diperlukan di repository utama Plugin Studio:**
- `.github/workflows/windows.yml` — wajib untuk membangun Windows Setup.
- `.github/workflows/deploy-plugin-control.yml` — saat siap mengaktifkan menu persetujuan pelanggan.
- `.github/workflows/android.yml` — opsional untuk membangun APK template utama.
- `.github/workflows/deploy-cloudflare.yml` — opsional, hanya saat sengaja memperbarui Public Overlay Worker.

**Workflow di repository masing-masing customer source:**
- `.github/workflows/build-customer-apk.yml` — untuk membangun APK hasil Create Application.
