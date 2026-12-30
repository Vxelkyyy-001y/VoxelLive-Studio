# VoxelLive 4.0 — Placeholder dan Event Rules

## Placeholder TikTok

| Token | Data TikTok | Contoh |
|---|---|---|
| `PlayerName` / `{PlayerName}` | Field **Nama pengguna** (handle) | `vxelkyyy` |
| `Username` / `{Username}` | Field **Nama** (display name) | `志丹` |
| `NameGift` / `{NameGift}` | Nama hadiah | `Rose` |
| `AmountGift` / `{AmountGift}` | Jumlah hadiah | `5` |

`Username` dan `PlayerName` sengaja mengikuti mapping yang diminta pengguna: `Username` = nama profil; `PlayerName` = handle TikTok. Kedua token tersedia pada Gift, Follow, Like, dan Share. `NameGift` serta `AmountGift` hanya bermakna pada Gift.

## Event Rules

- **Gift:** menggunakan Gift Catalog dan Gift Rules yang sudah ada.
- **Follow:** menggunakan Follow Mapping; opsi penyimpanan `Per LIVE` atau `Permanen`; tombol `Clear Follow History`.
- **Like:** jumlah target per viewer dapat dikonfigurasi. Setiap kelipatan target menjalankan command; sisa Like tetap tersimpan. Contoh target 18, event Like 20 menghasilkan 1 command dan sisa 2.
- **Share:** opsi penyimpanan `Per LIVE` atau `Permanen`; tombol `Clear Share History`.

Follow/Share history serta Like count dipisah berdasarkan akun TikTok yang sedang terhubung.
