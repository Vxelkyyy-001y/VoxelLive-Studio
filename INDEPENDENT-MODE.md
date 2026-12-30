# VoxelLive 4.0 — Mode Independent Android dan Windows

## Android: server pada HP

```text
HP
├── VoxelLive Android APK
│   ├── Dashboard HTTP :8766 (loopback)
│   ├── Minecraft WebSocket :6464 (127.0.0.1)
│   └── data lokal aplikasi
└── Minecraft Bedrock pada HP yang sama
```

Minecraft Android terhubung memakai `/connect ws://127.0.0.1:6464`.

## Windows: laptop sebagai server, HP sebagai Minecraft client

```text
Laptop Windows
├── VoxelLive Windows EXE
│   ├── Dashboard HTTP :8766 (loopback)
│   ├── Minecraft WebSocket :6464 (LAN laptop)
│   └── %APPDATA%\VoxelLive\data
└── Browser default untuk dashboard VoxelLive

HP Android
└── Minecraft Bedrock → ws://<IP-LAN-laptop>:6464
```

Laptop dan HP harus berada di jaringan lokal yang sama. Gunakan alamat LAN yang ditampilkan VoxelLive Windows. Izinkan akses port 6464 pada Windows Private Network saja. Jangan mempublikasikan port WebSocket ini ke internet.

## Penyimpanan event

Folder data event memisahkan histori per akun kreator:

```text
VoxelLive/data/accounts/<account>/
├── follow_per_live.json
├── follow_permanent.json
├── share_per_live.json
├── share_permanent.json
├── like_counts_per_live.json
└── active_live_session.json
```

Pilihan `Per LIVE` hanya memblokir pengguna yang sudah memicu event pada LIVE aktif. Saat LIVE berakhir atau room ID berubah, histori Per LIVE direset. Pilihan `Permanen` menyimpan identitas pengguna lintas LIVE sampai tombol Clear History digunakan.

## Hal yang tetap dipertahankan

Gift/Follow mapping, Preset Manager, LIVE Auto Connect, Real Chat, notifikasi status, dashboard, dan server WebSocket Minecraft tetap ada. Windows Bridge dan PC keybind automation lama yang diminta dihapus tidak disertakan pada versi ini.
