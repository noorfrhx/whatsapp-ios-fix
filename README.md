# whatsapp-ios-fix

**Fix laggy, freezing, crashing WhatsApp & WhatsApp Business on iOS after broken Android-to-iOS transfers** (such as **Wondershare MobileTrans**, **Dr.Fone**, **iTransor**, **Tenorshare iCareFone**, **AnyTrans**, **Backuptrans**, or **Move to iOS**).

If your iPhone became slow, hot, or unresponsive after migrating WhatsApp from Android to iOS — with severe typing lag, chats taking seconds to open, WhatsApp crashing when switching apps, or massive battery drain — your `ChatStorage.sqlite` database was likely **poisoned by the transfer tool**.

This open-source tool diagnoses the exact SQLite / Core Data damage inside your local iPhone backup, rebuilds the missing native iOS indexes with **zero message loss**, and packages a **WhatsApp-only partial restore** so you don't have to wipe your iPhone.

---

## Symptoms This Fixes

You are almost certainly hitting this bug if you transferred WhatsApp or WA Business from Android to iPhone using a third-party transfer tool (like Wondershare MobileTrans / Dr.Fone) and experience:

* **Severe typing lag** or UI freezes lasting 1–10+ seconds when opening chats or sending messages
* **WhatsApp or WhatsApp Business crashing** randomly or immediately after switching apps
* **Slow / hot iPhone & heavy battery drain** even when WhatsApp is in the background
* **iOS Analytics crash logs** (*Settings → Privacy & Security → Analytics & Improvements → Analytics Data*) showing:
  * `WhatsApp-*.ips` with `0x8BADF00D` (30-second watchdog hang waiting on `CoreData` / `SQLQueue for ChatStorage.sqlite`)
  * `WhatsApp-*.ips` with `0xDEAD10CC` (killed in background while holding an SQLite lock)
  * `UIKit-runloop-WhatsApp-*.ips` (main-thread hangs in `CoreData` / `ChatStorage.sqlite`)
  * `WhatsApp.diskwrites_resource-*.ips` (>1 GB background disk writes inside `libsqlite3.dylib`)
  * `WhatsApp.cpu_resource-*.ips` (sustained high CPU inside `CoreData`)

---

## Root Cause: What Transfer Tools Break

When third-party Android-to-iOS transfer tools (notably **Wondershare MobileTrans** and similar utilities) convert your Android `msgstore.db` into an iOS Core Data `ChatStorage.sqlite` database:

1. **They drop all 19 native Core Data SQLite indexes on `ZWAMESSAGE`** (to make bulk `INSERT`s faster during migration) — and **never recreate them**:
   * `ZWAMESSAGE_ZCHATSESSION_INDEX`, `ZWAMESSAGE_ZMEDIAITEM_INDEX`, `ZWAMESSAGE_ZMESSAGEINFO_INDEX`, `ZWAMESSAGE_ZPARENTMESSAGE_INDEX`, `ZWAMESSAGE_ZGROUPMEMBER_INDEX`, `ZWAMESSAGE_ZLASTSESSION_INDEX`
   * `Z_WAMessage_byStanzaIDIndex`, `Z_WAMessage_byMessageDateIndex`, `Z_WAMessage_bySortIndex`, `Z_WAMessage_byMessageStatusIndex`, `Z_WAMessage_byMessageErrorStatusIndex`, `Z_WAMessage_byMessageTypeIndex`, `Z_WAMessage_byStarredIndex`, `Z_WAMessage_byDocIDIndex`
   * `Z_WAMessage_compoundIndex` `(ZCHATSESSION, ZSORT)` through `Z_WAMessage_compoundIndex4` `(ZSPOTLIGHTSTATUS, ZMESSAGEDATE)`
2. **They leave behind junk schema** that native iOS WhatsApp does not use: bogus `ZWAMESSAGE_fts*` virtual tables and a non-native `idx_msg_chat_date` index.
3. **They disable incremental vacuum** (`PRAGMA auto_vacuum = 0` instead of native iOS Core Data's `2`), causing page bloat and excessive background SQLite disk writes.

### Why that wrecks your phone

On an iPhone with 300,000–800,000+ messages, every incoming message, delivery receipt, reaction, media lookup, chat open, or Spotlight sync forces SQLite to perform a **full table scan (`SCAN ZWAMESSAGE`) across hundreds of thousands of rows** on a single serialized `SQLQueue`. That blocks the UI thread, triggers iOS watchdog kills (`0x8BADF00D`), holds SQLite file locks past background suspension (`0xDEAD10CC`), and hammers flash storage and CPU.

---

## Real-World Benchmark (Before vs. After)

Measured on a real post-Wondershare iPhone backup (**779,820 messages** in WhatsApp and **347,352 messages** in WhatsApp Business — zero messages deleted):

| Core Data Query | WhatsApp (Before → After) | WA Business (Before → After) |
|---|---|---|
| Lookup by `ZSTANZAID` (receipts, replies, sync) | 45.3 ms (`SCAN`) → **0.020 ms** (**2,265× faster**) | 22.8 ms (`SCAN`) → **0.015 ms** (**1,520× faster**) |
| Open chat (`ZCHATSESSION, ZSORT`) | 4.1 ms → **0.022 ms** (**186× faster**) | temp sort → **0.013 ms** (covering index) |
| Lookup by `ZMEDIAITEM` | 36.9 ms (`SCAN`) → **0.008 ms** (**4,612× faster**) | 17.9 ms (`SCAN`) → **0.008 ms** (**2,237× faster**) |
| Background Spotlight sync (`ZSPOTLIGHTSTATUS`) | 33.7 ms (`SCAN`) → **0.009 ms** (**3,744× faster**) | 17.5 ms (`SCAN`) → **0.011 ms** (**1,590× faster**) |

*(Measured on an Apple Silicon Mac; on an iPhone under Core Data concurrency, the real-world stall reduction is even more dramatic.)*

---

## Easiest Way: Let an AI Coding Agent Walk You Through It

Not comfortable running terminal commands yourself? Hand this repo to an AI agent with terminal access (**Claude Code**, **Codex**, **Cursor**, **Antigravity**, etc.) using our ready-to-paste guided prompt in **[AGENT_PROMPT.md](AGENT_PROMPT.md)**.

Or paste this one-liner directly into your agent:

```text
Follow the step-by-step instructions and safety rules in https://github.com/noorfrhx/whatsapp-ios-fix/blob/main/AGENT_PROMPT.md to diagnose and fix my slow/crashing iOS WhatsApp / WhatsApp Business backup. Guide me one step at a time and ask for my confirmation before running any restore.
```

The agent will automatically check your installed tools, check your USB cable speed, pull and analyze your WhatsApp crash logs, back up safely without modifying the original, verify 100% row-count parity, and walk you through Find My / Stolen Device Protection before restoring.

---

## Requirements

* **macOS** (or Linux/Windows with `libimobiledevice` + `pymobiledevice3`)
* **Python 3.10+** (uses only the Python standard library for `diagnose` and `repair`)
* **`idevicebackup2`** (`brew install libimobiledevice` on macOS) — or a standard unencrypted Finder/iTunes local backup
* **`pymobiledevice3`** (only needed for the WhatsApp-only `restore` step — easiest via `uvx --from pymobiledevice3` or `pip install pymobiledevice3`)
* **Cable tip:** If you have a USB 3 / Thunderbolt USB-C cable (on iPhone 15 Pro or newer), use it instead of Apple's included USB 2.0 charging cable — it speeds up the initial local backup by ~4–10×.

---

## Step-by-Step Usage

### 1. Take an untouched, unencrypted local backup of your iPhone

Plug in your iPhone, unlock it, tap **Trust**, and take a full unencrypted local backup (make sure **"Encrypt local backup"** is unchecked in Finder):

```bash
mkdir -p backup_full
idevicebackup2 backup ./backup_full
```

> **Keep `./backup_full` untouched** as your full safety net. This tool never modifies your original backup.

### 2. Diagnose (read-only)

Check whether your WhatsApp and/or WhatsApp Business `ChatStorage.sqlite` is missing native indexes or has third-party transfer junk:

```bash
python3 whatsapp_ios_fix.py diagnose ./backup_full
```

*(You can also point `diagnose` directly at a single `ChatStorage.sqlite` file, or pass `--app whatsapp` / `--app business`.)*

### 3. Repair & build a WhatsApp-only restore package

This copies `ChatStorage.sqlite` into `./fixed_out`, drops junk transfer tables/indexes, enables `PRAGMA auto_vacuum = 2` with `VACUUM`, restores all missing native Core Data indexes, verifies `PRAGMA integrity_check == ok` and **100% row count parity across every table**, and builds a minimal `./fixed_out/restore_pkg` containing **only** the repaired `ChatStorage.sqlite` file(s) + 0-byte `-wal`/`-shm` sidecars (so stale WAL frames on your phone cannot replay over the vacuumed database):

```bash
python3 whatsapp_ios_fix.py repair ./backup_full --out ./fixed_out
```

Use `--app whatsapp`, `--app business`, or `--app both` (default).

### 4. Restore only WhatsApp back to your iPhone (no device wipe)

Before running `restore`:
1. **Force-close WhatsApp and/or WhatsApp Business** on your iPhone (swipe them up from the app switcher).
2. **Temporarily turn off Find My iPhone** (*Settings → [Your Name] → Find My → Find My iPhone → Off*).
   * *Note: If **Stolen Device Protection** is enabled, Apple enforces a 1-hour security delay before Find My can be disabled. Once the timer finishes, take a quick incremental refresh (`idevicebackup2 backup ./backup_full` — takes seconds) and re-run step 3 so you don't lose messages received during the wait.*
3. Run the WhatsApp-only partial restore:

```bash
python3 whatsapp_ios_fix.py restore ./fixed_out/restore_pkg
```

Under the hood, this uses Apple's `MobileBackup2` protocol with:
* `RemoveItemsNotRestored = False` (does not delete your media, other apps, or files)
* `RestorePreserveSettings = True` & `RestorePreserveCameraRoll = True`
* `RestoreSystemFiles = False` & `skip_apps = True`

Your iPhone will reboot cleanly (if iOS shows a quick "Restore Completed" prompt, tap Continue and keep existing data). Afterward:
1. Open WhatsApp / WA Business and confirm everything is snappy and your chats are intact.
2. Turn **Find My iPhone** back **ON**.
3. Run a fresh **WhatsApp iCloud Chat Backup** inside WhatsApp Settings so your repaired database replaces the old poisoned one in iCloud!

---

## Safety & Verification Guarantees

* **Read-only on source:** `diagnose` opens SQLite in `mode=ro` URI mode; `repair` always operates on a fresh copy and never writes to your original backup.
* **Zero data deletion:** `repair` never deletes rows from `ZWAMESSAGE`, `ZWACHATSESSION`, `ZWAMEDIAITEM`, or any real Core Data table. It asserts exact row-count parity before and after repair and aborts if anything differs.
* **Safe WAL reset:** The restore package includes 0-byte `ChatStorage.sqlite-wal` and `ChatStorage.sqlite-shm` files so iOS SQLite cleanly opens the newly vacuumed database without replaying stale WAL frames from the old file.
* **Strict restore guard:** `restore` refuses to proceed if `Manifest.db` contains any domain outside WhatsApp / WhatsApp Business.

---

## Running Tests

```bash
python3 -m unittest test_whatsapp_ios_fix.py -v
```

---

## Disclaimer

Always keep a complete, untouched backup of your iPhone before modifying or restoring backup files. This project is not affiliated with WhatsApp, Meta, Apple, or Wondershare. Use at your own risk.

## License

MIT License — see [LICENSE](LICENSE).
