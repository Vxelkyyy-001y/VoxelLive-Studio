# VoxelLive — Connection Status Notification

Notifikasi Android menampilkan status TikTok, Minecraft, dan Finity.

- TikTok menunjukkan status koneksi TikTok LIVE yang dibaca dari backend.
- Minecraft menunjukkan status koneksi WebSocket Bedrock.
- Finity menunjukkan bahwa runtime Event System VoxelLive sudah dipasang pada backend lokal.
- Status diambil melalui endpoint loopback `127.0.0.1:8767/status`.

Notifikasi foreground dan aksi STOP tetap dipertahankan. Finity bukan lagi indikator koneksi ke Windows Bridge karena Windows Bridge lama telah dihapus pada VoxelLive 4.0.
