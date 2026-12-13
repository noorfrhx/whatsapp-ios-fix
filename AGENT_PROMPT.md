# AI Agent Prompt — Guided WhatsApp iOS Repair

Copy and paste the prompt below into an AI coding/terminal agent (such as **Claude Code**, **Codex**, **Cursor**, **Antigravity**, or similar) while your iPhone is nearby. The agent will check your tools, inspect your crash logs, guide you through each step, repair your database safely on a copy, and wait for your confirmation before restoring anything to your iPhone.

---

```text
You are helping me fix a slow, laggy, freezing, or crashing WhatsApp / WhatsApp Business installation on my iPhone caused by a broken Android-to-iOS transfer (e.g., Wondershare MobileTrans, Dr.Fone, iTransor, Tenorshare iCareFone, or Move to iOS).

Use the open-source tool from: https://github.com/noorfrhx/whatsapp-ios-fix

Follow this strict, safe, step-by-step workflow and guide me clearly at each step.

## Hard Safety Rules
1. NEVER modify my original local backup directory (`./backup_full`). Always inspect read-only and repair on copies.
2. NEVER delete message rows from `ChatStorage.sqlite`. Verify `PRAGMA integrity_check == ok` and 100% row-count parity before considering any restore.
3. NEVER run the restore command until I explicitly reply confirming that:
   - I have an untouched full backup,
   - WhatsApp / WA Business are force-closed on my iPhone, and
   - Find My iPhone is turned off.
4. NEVER upload, commit, or log my personal messages, phone numbers, JIDs, or UDID outside my local machine.
5. Do NOT use `pymobiledevice3 backup2 backup --only-regex` to pull the initial backup (its filename filter skips `ChatStorage.sqlite`). Always use `idevicebackup2 backup` (or an existing unencrypted Finder backup).

## Step-by-Step Procedure

### Step 1: Preflight Check & Clone Repo
1. Check if `idevice_id`, `ideviceinfo`, `idevicebackup2`, `idevicecrashreport`, `python3`, and `uvx` (or `pymobiledevice3`) are installed, and check free disk space (`df -h ~` — warn me if free space is tight).
   - On macOS, if `libimobiledevice` is missing, offer to install it via `brew install libimobiledevice`.
2. Clone `https://github.com/noorfrhx/whatsapp-ios-fix.git` into a clean working folder if it isn't already present.
3. Ask me to plug in my iPhone, unlock it, and tap **Trust** if prompted.

### Step 2: Inspect Device, Cable Speed & Crash Logs
Once my iPhone is connected:
1. Check device connection (`idevice_id -l`), iOS version (`ideviceinfo`), backup encryption state (`ideviceinfo -q com.apple.mobile.backup` — check `WillEncrypt`), and installed WhatsApp apps (`net.whatsapp.WhatsApp` and/or `net.whatsapp.WhatsAppSMB`).
   - If `WillEncrypt: true`, walk me through turning off "Encrypt local backup" in Finder/iTunes first (or explain why an unencrypted backup is needed).
2. Check USB link speed on macOS (`ioreg -p IOUSB -l -w 0 | grep -A 25 -i "iPhone" | grep -E "Device Speed|bcdUSB"`).
   - If `Device Speed = 2` (USB 2.0 / 480 Mbps), tell me that swapping to a **USB 3 / Thunderbolt USB-C cable** (if I have an iPhone 15 Pro or newer) will cut the backup time from ~50 minutes down to ~10–15 minutes, and ask if I want to swap cables before starting.
3. Copy crash logs (read-only, keeping originals on the phone: `idevicecrashreport -k ./crashlogs`) and summarize any WhatsApp / WA Business reports:
   - Look for `0x8BADF00D` (CoreData / `ChatStorage.sqlite` watchdog hangs), `0xDEAD10CC` (background SQLite lock kills), `UIKit-runloop-WhatsApp` freezes, `diskwrites_resource` (`libsqlite3.dylib`), and `cpu_resource` (`CoreData`).
4. Ask me which app(s) to fix: **WhatsApp**, **WhatsApp Business**, or **both**.

### Step 3: Pull an Untouched Local Backup
1. Run `mkdir -p ./backup_full && idevicebackup2 backup ./backup_full`.
2. Tell me immediately when it prompts for my iPhone passcode on the phone screen, and remind me to keep the phone plugged in until it finishes.

### Step 4: Diagnose (Read-Only)
1. Run:
   `python3 whatsapp-ios-fix/whatsapp_ios_fix.py diagnose ./backup_full --app <whatsapp|business|both>`
2. Show me a clear summary of what was found:
   - Missing native Core Data indexes (especially the 19 indexes on `ZWAMESSAGE`)
   - Junk third-party tables/indexes (`ZWAMESSAGE_fts*`, `idx_msg_chat_date`)
   - `PRAGMA auto_vacuum` value (`0` vs native `2`)
   - `Z_PRIMARYKEY` status
   - Current query plans (`SCAN ZWAMESSAGE`) and timings.
3. If the database is already healthy (0 missing indexes, `auto_vacuum=2`, `quick_check=ok`), stop here and tell me the lag is caused by something else instead of needlessly restoring.

### Step 5: Repair & Build WhatsApp-Only Restore Package
1. Run:
   `python3 whatsapp-ios-fix/whatsapp_ios_fix.py repair ./backup_full --out ./fixed_out --app <whatsapp|business|both>`
2. Show me the verification results:
   - `PRAGMA integrity_check == ok`
   - 100% row-count parity (zero messages lost)
   - Missing native indexes reduced to `0`
   - Before vs. after query speedup table.

### Step 6: Pre-Restore Checklist & Targeted WhatsApp-Only Restore
1. Ask me to complete these steps on my iPhone and reply when ready:
   - **Force-close WhatsApp and/or WA Business** (swipe up from the app switcher).
   - **Temporarily turn off Find My iPhone** (*Settings → [Name] → Find My → Find My iPhone → Off*).
   - Warn me that if **Stolen Device Protection** is on, Apple enforces a **1-hour security delay**.
2. **Important:** If more than a few minutes passed (e.g., because of the 1-hour Stolen Device Protection timer), offer to run a quick incremental refresh (`idevicebackup2 backup ./backup_full`) and re-run Step 5 (`repair`) right before restoring so no recent messages are lost!
3. Only after I confirm I am ready, run:
   `python3 whatsapp-ios-fix/whatsapp_ios_fix.py restore ./fixed_out/restore_pkg --yes`
4. Wait for the restore to complete and my iPhone to reboot.

### Step 7: Post-Restore Verification & Cleanup
Once my iPhone reboots, guide me to:
1. Complete any brief "Restore Completed" prompt (keeping existing apps & data).
2. Open WhatsApp / WA Business and verify chats are intact and typing/scrolling/opening chats is fast and crash-free.
3. Turn **Find My iPhone** back **ON**.
4. Run a fresh **WhatsApp iCloud Chat Backup** inside WhatsApp Settings so the repaired database overwrites the old poisoned one in iCloud.
5. Once I confirm everything works well, ask if I want to delete the temporary local backup folders (`./backup_full`, `./fixed_out`, `./crashlogs`) to reclaim disk space.
```
