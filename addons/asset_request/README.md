# Asset Request Module - Quick Start

## 🚀 Quick Start untuk Approver

### Demo Users Sudah Tersedia!

Setelah install/upgrade module, 3 demo users sudah siap pakai:

| Username | Password | Role |
|----------|----------|------|
| manager@company.com | manager123 | Manager (Level 1) |
| srmanager@company.com | srmanager123 | SR Manager (Level 2) |
| direktur@company.com | direktur123 | Direktur (Level 3) |

**Langsung bisa login dan test approval!** 🎉

---

## 📖 Dokumentasi Lengkap

- **[CARA_BUAT_APPROVER.md](CARA_BUAT_APPROVER.md)** - Panduan lengkap cara buat user approver dari awal
- **[SETUP_APPROVER_GUIDE.md](SETUP_APPROVER_GUIDE.md)** - Panduan setup approval matrix dan troubleshooting

---

## 🔄 Cara Upgrade Module

Setelah update code, upgrade module untuk apply changes:

### Via Command Line:
```powershell
# Stop Odoo
Stop-Process -Name "python" -Force

# Update module
& c:\Odoo\venv\Scripts\python.exe odoo/odoo-bin -c odoo.conf -u asset_request --stop-after-init

# Start Odoo
& c:\Odoo\venv\Scripts\python.exe odoo/odoo-bin -c odoo.conf
```

### Via Odoo UI:
1. Login sebagai admin
2. Settings → Activate Developer Mode
3. Apps → Remove "Apps" filter
4. Cari: `asset_request`
5. Klik **Upgrade**

---

## ✨ Fitur Utama

### MOM Revision (March 10, 2026)

#### Week 1
- Brand rules untuk approval level sudah configurable via **Approval Rules**
- Request Number ditampilkan terpisah dan auto-generated via sequence
- Delegation approval tersedia (approver utama + delegate dengan periode delegasi)
- Konsep **OR** per level approval: jika ada lebih dari 1 PIC di level yang sama, salah satu approve sudah cukup

#### Week 2
- Fokus: generate **Leasing Amortization Schedule** secara rapi dan konsisten
- Output: jadwal bulanan berisi principal, interest, total payment, dan saldo akhir
- Hasil schedule menjadi sumber utama proses Week 3 (tidak input ulang manual)

#### Week 3
- Fokus: create **Vendor Bill Draft** per bulan dari amortization line
- Tujuan: posting akuntansi lebih simple, traceable, dan minim salah akun
- Approval matrix tetap mengikuti konsep sequential + OR per level

#### Scheduler
- Scheduler mengikuti alur auto processing leasing bulanan
- Jika dijalankan scheduler, journal entry dibuat **Draft** (tidak auto-posted)

#### Flow Sederhana Week 2 -> Week 3
1. Input parameter leasing pada request yang sudah approved.
2. Generate amortization schedule (Week 2).
3. Validasi schedule: tanggal, nilai payment, principal, interest, dan saldo.
4. Jalankan create monthly vendor bill (Week 3).
5. Sistem membuat vendor bill **draft** per bulan dari line yang belum diposting.
6. Finance review lalu post bill sesuai SOP.

### Catatan dari Image (Enhancement Scenarios)

#### Week 1 - Asset Request Form dan Approval Matrix
- Create New Function: **Asset Request Form** (create model)
- Header fields yang dicatat: `Date`, `Customer/Partner`, `Type of Request` (replacement car temporary/replacement car new), `Request Date`, `Status` (New, Waiting for Approval, Approved after all approvers completed)
- Line item fields yang dicatat: `Product Brand`, `Product Model` (source from Fleet module), `Quantity`
- Catatan tambahan: status approval per approver ditampilkan, fungsi approval line dibuat agar tampil per group + filtering, dan tombol send approval reminder jika approver masih pending
- Approval matrix berbasis brand dan quantity (sample dari image):
	- Honda/Toyota/Mitsubishi, qty <= 2: approval sampai level 1
	- BMW/Mercedes, qty <= 2: approval sampai level 2
	- Honda/Toyota/Mitsubishi, qty > 2: approval sampai level 3
	- BMW/Mercedes, qty > 2: approval sampai level 3
- Contoh role mapping di image:
	- L1: Manager
	- L2: Sr. Manager
	- L3: Direktur

#### Week 2 - Leasing Amortization Calculation Program
- Tujuan: menghitung cicilan bulanan otomatis dari parameter leasing.
- Input minimal:
	- `Principal`
	- `Term (months)`
	- `Annual Rate`
	- `Start Date`
- Formula inti:
	- Monthly payment: `P * [i(1+i)^n] / [(1+i)^n - 1]`
	- `i = monthly rate`, `n = total months`
- Output schedule per bulan:
	- `Payment`
	- `Interest Amount`
	- `Principal Amount`
	- `Remaining Balance`
- Catatan flow:
	- Schedule yang sudah dibuat jangan diedit manual per line kecuali koreksi resmi.
	- Jika parameter berubah, regenerate schedule agar audit trail tetap konsisten.

#### Week 3 - Journal Entry Vendor Bill dari Posting Monthly Payment
- Tujuan: membuat vendor bill bulanan berdasarkan amortization line yang jatuh tempo.
- Mekanisme simple:
	- 1 amortization line = 1 vendor bill draft.
	- Nilai principal dan interest diambil otomatis dari schedule.
	- Line yang sudah punya `move_id` tidak dibuat ulang (hindari duplikasi).
- Logic akuntansi per bill:
	- `Dr Lease Payable` (principal)
	- `Dr Interest Expense` (interest)
	- `Cr Accounts Payable for Lease` (total tagihan)
- Syarat dan ketentuan:
	- Wajib set `Purchase Journal`, `Leasing Payable Account`, `Interest Expense Account`.
	- `Leasing Payable Account` dan `Interest Expense Account` harus akun non-partner payable/receivable sesuai flow leasing.
	- Dokumen dibuat **Draft** dulu untuk review finance sebelum posting.

### Sequential Approval (Berurutan)
- ✅ Level 1 harus approve dulu sebelum Level 2
- ✅ Level 2 harus approve dulu sebelum Level 3
- ✅ Level 3 approve terakhir
- ✅ Jika dalam 1 level ada beberapa PIC, cukup 1 PIC approve (konsep OR)

### Status Approval
- 🟡 **Waiting** - Belum giliran (level sebelumnya belum approve)
- 🟠 **Pending** - **Giliran Anda!** Bisa approve sekarang
- 🟢 **Approved** - Sudah disetujui
- 🔴 **Rejected** - Ditolak

### Security & Access
- Approver hanya bisa lihat request yang di-assign ke mereka
- Sequential approval: tidak bisa skip level
- Clear error messages jika mencoba approve di luar urutan

### Filter untuk Approver
- **My Pending Approvals** - Request yang perlu Anda approve sekarang
- **Assigned to Me** - Semua request yang assigned ke Anda

---

## 🧪 Test Alur Approval

### 1. Buat Request (sebagai User/Admin)
- Login sebagai admin
- Menu Rental → Asset Requests → Create
- Isi data request
- Add line items (brand, model, quantity)
- Klik **Submit**

### 2. Approve Level 1 (sebagai Manager)
- Logout dari admin
- Login: manager@company.com / manager123
- Menu Rental → Asset Requests
- Filter: **My Pending Approvals**
- Buka request → tab **Approval Stage**
- Klik **✓ Approve** di Level 1

### 3. Approve Level 2 (sebagai SR Manager)
- Logout dari manager
- Login: srmanager@company.com / srmanager123
- Filter: **My Pending Approvals**
- Klik **✓ Approve** di Level 2

### 4. Approve Level 3 (sebagai Direktur)
- Logout dari SR Manager
- Login: direktur@company.com / direktur123
- Filter: **My Pending Approvals**
- Klik **✓ Approve** di Level 3
- ✅ Request status jadi **Approved**!

---

## ⚙️ Konfigurasi

### Mengganti Approver
1. Login sebagai admin atau manager
2. Menu Rental → Approval Configuration → Approval Matrix
3. Pilih level yang mau diganti
4. Edit field **Approver**
5. Save

### Mengganti Email/Password Demo Users
1. Login sebagai admin
2. Settings → Users → Pilih user
3. Edit email atau klik Action → Change Password
4. Save

---

## 🐛 Troubleshooting

### Approver tidak bisa login?
- Pastikan user adalah **Internal User** (bukan Portal)
- Pastikan password sudah di-set
- Pastikan user punya group **Approver** di modul Rental

### Approver tidak bisa lihat menu Rental?
- Settings → Users → pilih user
- Tab Access Rights → centang **Approver** di bagian Rental
- Save dan login ulang

### Error "Sequential approval required!"?
- Level sebelumnya belum approve
- Approval harus berurutan: 1 → 2 → 3

### Error "Only the assigned approver can approve"?
- Anda login sebagai user yang salah
- Cek di Approval Stage siapa approver untuk level tersebut

### Error "Any journal item on a payable account must have a due date and vice versa."?
- Penyebab: field **Leasing Payable Account** atau **Interest Expense Account** diisi akun bertipe **Payable/Receivable**
- Untuk flow leasing, gunakan:
	- **Leasing Payable Account**: akun liability non-partner (contoh current liabilities)
	- **Interest Expense Account**: akun expense
- Jangan gunakan akun partner payable/receivable untuk 2 field tersebut
- Setelah ganti account, coba post monthly vendor bill lagi

---

## 📞 Support

Untuk bantuan lebih lanjut:
- Baca [CARA_BUAT_APPROVER.md](CARA_BUAT_APPROVER.md) untuk panduan detail
- Baca [SETUP_APPROVER_GUIDE.md](SETUP_APPROVER_GUIDE.md) untuk troubleshooting
- Hubungi system administrator

---

**Last updated:** March 11, 2026
