#!/usr/bin/env python3
"""
whatsapp-ios-fix: Diagnose and repair broken iOS WhatsApp & WA Business
ChatStorage.sqlite databases impacted by third-party Android-to-iOS transfer
tools (e.g., Wondershare MobileTrans, Dr.Fone, iTransor, iCareFone, etc.).

Standard library only for `diagnose` and `repair`.
Requires `pymobiledevice3` (e.g., via `uvx --from pymobiledevice3`) for `restore`.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import plistlib
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterable

APP_DOMAINS = {
    "whatsapp": "AppDomainGroup-group.net.whatsapp.WhatsApp.shared",
    "business": "AppDomainGroup-group.net.whatsapp.WhatsAppSMB.shared",
}

APP_LABELS = {
    "whatsapp": "WhatsApp",
    "business": "WhatsApp Business",
}

# Native iOS WhatsApp Core Data indexes for ChatStorage.sqlite.
# Every entry is (index_name, table_name, create_sql).
# Verified against a clean native iOS ChatStorage.sqlite (model version 2.12.14).
NATIVE_CHATSTORAGE_INDEXES: list[tuple[str, str, str]] = [
    ("ZWACHATPROPERTIES_ZCHATSESSION_INDEX", "ZWACHATPROPERTIES", "CREATE INDEX ZWACHATPROPERTIES_ZCHATSESSION_INDEX ON ZWACHATPROPERTIES (ZCHATSESSION)"),
    ("ZWACHATSESSION_ZGROUPINFO_INDEX", "ZWACHATSESSION", "CREATE INDEX ZWACHATSESSION_ZGROUPINFO_INDEX ON ZWACHATSESSION (ZGROUPINFO)"),
    ("ZWACHATSESSION_ZLASTMESSAGE_INDEX", "ZWACHATSESSION", "CREATE INDEX ZWACHATSESSION_ZLASTMESSAGE_INDEX ON ZWACHATSESSION (ZLASTMESSAGE)"),
    ("ZWACHATSESSION_ZPROPERTIES_INDEX", "ZWACHATSESSION", "CREATE INDEX ZWACHATSESSION_ZPROPERTIES_INDEX ON ZWACHATSESSION (ZPROPERTIES)"),
    ("Z_WAChatSession_byContactJIDIndex", "ZWACHATSESSION", "CREATE INDEX Z_WAChatSession_byContactJIDIndex ON ZWACHATSESSION (ZCONTACTJID COLLATE BINARY ASC)"),
    ("Z_WAChatSession_byIdentityVerificationEpochIndex", "ZWACHATSESSION", "CREATE INDEX Z_WAChatSession_byIdentityVerificationEpochIndex ON ZWACHATSESSION (ZIDENTITYVERIFICATIONEPOCH COLLATE BINARY ASC)"),
    ("Z_WAChatSession_byIdentityVerificationStateIndex", "ZWACHATSESSION", "CREATE INDEX Z_WAChatSession_byIdentityVerificationStateIndex ON ZWACHATSESSION (ZIDENTITYVERIFICATIONSTATE COLLATE BINARY ASC)"),
    ("Z_WAChatSession_byLastMessageDateIndex", "ZWACHATSESSION", "CREATE INDEX Z_WAChatSession_byLastMessageDateIndex ON ZWACHATSESSION (ZLASTMESSAGEDATE COLLATE BINARY ASC)"),
    ("Z_WAChatSession_byRemovedIndex", "ZWACHATSESSION", "CREATE INDEX Z_WAChatSession_byRemovedIndex ON ZWACHATSESSION (ZREMOVED COLLATE BINARY ASC)"),
    ("Z_WAChatSession_bySessionTypeIndex", "ZWACHATSESSION", "CREATE INDEX Z_WAChatSession_bySessionTypeIndex ON ZWACHATSESSION (ZSESSIONTYPE COLLATE BINARY ASC)"),
    ("Z_WAChatSession_bySpotlightStatusIndex", "ZWACHATSESSION", "CREATE INDEX Z_WAChatSession_bySpotlightStatusIndex ON ZWACHATSESSION (ZSPOTLIGHTSTATUS COLLATE BINARY ASC)"),
    ("ZWAGROUPINFO_ZCHATSESSION_INDEX", "ZWAGROUPINFO", "CREATE INDEX ZWAGROUPINFO_ZCHATSESSION_INDEX ON ZWAGROUPINFO (ZCHATSESSION)"),
    ("ZWAGROUPINFO_ZLASTMESSAGEOWNER_INDEX", "ZWAGROUPINFO", "CREATE INDEX ZWAGROUPINFO_ZLASTMESSAGEOWNER_INDEX ON ZWAGROUPINFO (ZLASTMESSAGEOWNER)"),
    ("ZWAGROUPMEMBER_ZCHATSESSION_INDEX", "ZWAGROUPMEMBER", "CREATE INDEX ZWAGROUPMEMBER_ZCHATSESSION_INDEX ON ZWAGROUPMEMBER (ZCHATSESSION)"),
    ("ZWAGROUPMEMBER_ZRECENTGROUPCHAT_INDEX", "ZWAGROUPMEMBER", "CREATE INDEX ZWAGROUPMEMBER_ZRECENTGROUPCHAT_INDEX ON ZWAGROUPMEMBER (ZRECENTGROUPCHAT)"),
    ("Z_WAGroupMember_byMemberJIDIndex", "ZWAGROUPMEMBER", "CREATE INDEX Z_WAGroupMember_byMemberJIDIndex ON ZWAGROUPMEMBER (ZMEMBERJID COLLATE BINARY ASC)"),
    ("Z_WAGroupMembersChange_byChangeDateIndex", "ZWAGROUPMEMBERSCHANGE", "CREATE INDEX Z_WAGroupMembersChange_byChangeDateIndex ON ZWAGROUPMEMBERSCHANGE (ZCHANGEDATE COLLATE BINARY ASC)"),
    ("Z_WAGroupMembersChange_byChangeTypeIndex", "ZWAGROUPMEMBERSCHANGE", "CREATE INDEX Z_WAGroupMembersChange_byChangeTypeIndex ON ZWAGROUPMEMBERSCHANGE (ZCHANGETYPE COLLATE BINARY ASC)"),
    ("Z_WAGroupMembersChange_byGroupJIDIndex", "ZWAGROUPMEMBERSCHANGE", "CREATE INDEX Z_WAGroupMembersChange_byGroupJIDIndex ON ZWAGROUPMEMBERSCHANGE (ZGROUPJID COLLATE BINARY ASC)"),
    ("ZWAMEDIAITEM_ZMESSAGE_INDEX", "ZWAMEDIAITEM", "CREATE INDEX ZWAMEDIAITEM_ZMESSAGE_INDEX ON ZWAMEDIAITEM (ZMESSAGE)"),
    ("Z_WAMediaItem_byCloudStatusIndex", "ZWAMEDIAITEM", "CREATE INDEX Z_WAMediaItem_byCloudStatusIndex ON ZWAMEDIAITEM (ZCLOUDSTATUS COLLATE BINARY ASC)"),
    ("Z_WAMediaItem_byVCardNameIndex", "ZWAMEDIAITEM", "CREATE INDEX Z_WAMediaItem_byVCardNameIndex ON ZWAMEDIAITEM (ZVCARDNAME COLLATE BINARY ASC)"),
    ("ZWAMESSAGE_ZCHATSESSION_INDEX", "ZWAMESSAGE", "CREATE INDEX ZWAMESSAGE_ZCHATSESSION_INDEX ON ZWAMESSAGE (ZCHATSESSION)"),
    ("ZWAMESSAGE_ZGROUPMEMBER_INDEX", "ZWAMESSAGE", "CREATE INDEX ZWAMESSAGE_ZGROUPMEMBER_INDEX ON ZWAMESSAGE (ZGROUPMEMBER)"),
    ("ZWAMESSAGE_ZLASTSESSION_INDEX", "ZWAMESSAGE", "CREATE INDEX ZWAMESSAGE_ZLASTSESSION_INDEX ON ZWAMESSAGE (ZLASTSESSION)"),
    ("ZWAMESSAGE_ZMEDIAITEM_INDEX", "ZWAMESSAGE", "CREATE INDEX ZWAMESSAGE_ZMEDIAITEM_INDEX ON ZWAMESSAGE (ZMEDIAITEM)"),
    ("ZWAMESSAGE_ZMESSAGEINFO_INDEX", "ZWAMESSAGE", "CREATE INDEX ZWAMESSAGE_ZMESSAGEINFO_INDEX ON ZWAMESSAGE (ZMESSAGEINFO)"),
    ("ZWAMESSAGE_ZPARENTMESSAGE_INDEX", "ZWAMESSAGE", "CREATE INDEX ZWAMESSAGE_ZPARENTMESSAGE_INDEX ON ZWAMESSAGE (ZPARENTMESSAGE)"),
    ("Z_WAMessage_byDocIDIndex", "ZWAMESSAGE", "CREATE INDEX Z_WAMessage_byDocIDIndex ON ZWAMESSAGE (ZDOCID COLLATE BINARY ASC)"),
    ("Z_WAMessage_byMessageDateIndex", "ZWAMESSAGE", "CREATE INDEX Z_WAMessage_byMessageDateIndex ON ZWAMESSAGE (ZMESSAGEDATE COLLATE BINARY ASC)"),
    ("Z_WAMessage_byMessageErrorStatusIndex", "ZWAMESSAGE", "CREATE INDEX Z_WAMessage_byMessageErrorStatusIndex ON ZWAMESSAGE (ZMESSAGEERRORSTATUS COLLATE BINARY ASC)"),
    ("Z_WAMessage_byMessageStatusIndex", "ZWAMESSAGE", "CREATE INDEX Z_WAMessage_byMessageStatusIndex ON ZWAMESSAGE (ZMESSAGESTATUS COLLATE BINARY ASC)"),
    ("Z_WAMessage_byMessageTypeIndex", "ZWAMESSAGE", "CREATE INDEX Z_WAMessage_byMessageTypeIndex ON ZWAMESSAGE (ZMESSAGETYPE COLLATE BINARY ASC)"),
    ("Z_WAMessage_bySortIndex", "ZWAMESSAGE", "CREATE INDEX Z_WAMessage_bySortIndex ON ZWAMESSAGE (ZSORT COLLATE BINARY ASC)"),
    ("Z_WAMessage_byStanzaIDIndex", "ZWAMESSAGE", "CREATE INDEX Z_WAMessage_byStanzaIDIndex ON ZWAMESSAGE (ZSTANZAID COLLATE BINARY ASC)"),
    ("Z_WAMessage_byStarredIndex", "ZWAMESSAGE", "CREATE INDEX Z_WAMessage_byStarredIndex ON ZWAMESSAGE (ZSTARRED COLLATE BINARY ASC)"),
    ("Z_WAMessage_compoundIndex", "ZWAMESSAGE", "CREATE INDEX Z_WAMessage_compoundIndex ON ZWAMESSAGE (ZCHATSESSION COLLATE BINARY ASC, ZSORT COLLATE BINARY ASC)"),
    ("Z_WAMessage_compoundIndex1", "ZWAMESSAGE", "CREATE INDEX Z_WAMessage_compoundIndex1 ON ZWAMESSAGE (ZCHATSESSION COLLATE BINARY ASC, ZMEDIASECTIONID COLLATE BINARY ASC, ZSORT COLLATE BINARY ASC)"),
    ("Z_WAMessage_compoundIndex2", "ZWAMESSAGE", "CREATE INDEX Z_WAMessage_compoundIndex2 ON ZWAMESSAGE (ZCHATSESSION COLLATE BINARY ASC, ZSTARRED COLLATE BINARY ASC, ZMESSAGEDATE COLLATE BINARY ASC)"),
    ("Z_WAMessage_compoundIndex3", "ZWAMESSAGE", "CREATE INDEX Z_WAMessage_compoundIndex3 ON ZWAMESSAGE (ZDATAITEMVERSION COLLATE BINARY ASC, ZMESSAGEDATE COLLATE BINARY ASC)"),
    ("Z_WAMessage_compoundIndex4", "ZWAMESSAGE", "CREATE INDEX Z_WAMessage_compoundIndex4 ON ZWAMESSAGE (ZSPOTLIGHTSTATUS COLLATE BINARY ASC, ZMESSAGEDATE COLLATE BINARY ASC)"),
    ("ZWAMESSAGEDATAITEM_ZMESSAGE_INDEX", "ZWAMESSAGEDATAITEM", "CREATE INDEX ZWAMESSAGEDATAITEM_ZMESSAGE_INDEX ON ZWAMESSAGEDATAITEM (ZMESSAGE)"),
    ("Z_WAMessageDataItem_compoundIndex", "ZWAMESSAGEDATAITEM", "CREATE INDEX Z_WAMessageDataItem_compoundIndex ON ZWAMESSAGEDATAITEM (ZCHATJID COLLATE BINARY ASC, ZTYPE COLLATE BINARY ASC, ZSECTIONID COLLATE BINARY ASC, ZDATE COLLATE BINARY ASC)"),
    ("Z_WAMessageDataItem_compoundIndex1", "ZWAMESSAGEDATAITEM", "CREATE INDEX Z_WAMessageDataItem_compoundIndex1 ON ZWAMESSAGEDATAITEM (ZSENDERJID COLLATE BINARY ASC, ZTYPE COLLATE BINARY ASC, ZSECTIONID COLLATE BINARY ASC, ZDATE COLLATE BINARY ASC)"),
    ("ZWAMESSAGEINFO_ZMESSAGE_INDEX", "ZWAMESSAGEINFO", "CREATE INDEX ZWAMESSAGEINFO_ZMESSAGE_INDEX ON ZWAMESSAGEINFO (ZMESSAGE)"),
    ("Z_WAProfilePictureItem_byJidIndex", "ZWAPROFILEPICTUREITEM", "CREATE INDEX Z_WAProfilePictureItem_byJidIndex ON ZWAPROFILEPICTUREITEM (ZJID COLLATE BINARY ASC)"),
    ("Z_WAProfilePushName_byJidIndex", "ZWAPROFILEPUSHNAME", "CREATE INDEX Z_WAProfilePushName_byJidIndex ON ZWAPROFILEPUSHNAME (ZJID COLLATE BINARY ASC)"),
    ("ZWAVCARDMENTION_ZMEDIAITEM_INDEX", "ZWAVCARDMENTION", "CREATE INDEX ZWAVCARDMENTION_ZMEDIAITEM_INDEX ON ZWAVCARDMENTION (ZMEDIAITEM)"),
    ("Z_WAVCardMention_byDateIndex", "ZWAVCARDMENTION", "CREATE INDEX Z_WAVCardMention_byDateIndex ON ZWAVCARDMENTION (ZDATE COLLATE BINARY ASC)"),
    ("Z_WAVCardMention_byWhatsAppIDIndex", "ZWAVCARDMENTION", "CREATE INDEX Z_WAVCardMention_byWhatsAppIDIndex ON ZWAVCARDMENTION (ZWHATSAPPID COLLATE BINARY ASC)"),
    ("Z_WAZ1PaymentTransaction_byCredentialIdIndex", "ZWAZ1PAYMENTTRANSACTION", "CREATE INDEX Z_WAZ1PaymentTransaction_byCredentialIdIndex ON ZWAZ1PAYMENTTRANSACTION (ZCREDENTIALID COLLATE BINARY ASC)"),
    ("Z_WAZ1PaymentTransaction_byMessageStanzaIdIndex", "ZWAZ1PAYMENTTRANSACTION", "CREATE INDEX Z_WAZ1PaymentTransaction_byMessageStanzaIdIndex ON ZWAZ1PAYMENTTRANSACTION (ZMESSAGESTANZAID COLLATE BINARY ASC)"),
    ("Z_WAZ1PaymentTransaction_byStatusIndex", "ZWAZ1PAYMENTTRANSACTION", "CREATE INDEX Z_WAZ1PaymentTransaction_byStatusIndex ON ZWAZ1PAYMENTTRANSACTION (ZSTATUS COLLATE BINARY ASC)"),
    ("Z_WAZ1PaymentTransaction_byTransactionIdIndex", "ZWAZ1PAYMENTTRANSACTION", "CREATE INDEX Z_WAZ1PaymentTransaction_byTransactionIdIndex ON ZWAZ1PAYMENTTRANSACTION (ZTRANSACTIONID COLLATE BINARY ASC)"),
    ("Z_WAZ1PaymentTransaction_byTypeAndStatusIndex", "ZWAZ1PAYMENTTRANSACTION", "CREATE INDEX Z_WAZ1PaymentTransaction_byTypeAndStatusIndex ON ZWAZ1PAYMENTTRANSACTION (ZTYPE COLLATE BINARY ASC, ZSTATUS COLLATE BINARY ASC)"),
    ("Z_WAZ1PaymentTransaction_byTypeIndex", "ZWAZ1PAYMENTTRANSACTION", "CREATE INDEX Z_WAZ1PaymentTransaction_byTypeIndex ON ZWAZ1PAYMENTTRANSACTION (ZTYPE COLLATE BINARY ASC)"),
]

# Known junk tables/indexes injected by third-party Android->iOS transfer tools
KNOWN_JUNK_TABLES = (
    "ZWAMESSAGE_fts",
    "ZWAMESSAGE_fts_content",
    "ZWAMESSAGE_fts_segdir",
    "ZWAMESSAGE_fts_segments",
    "ZWAMESSAGE_fts_docsize",
    "ZWAMESSAGE_fts_stat",
)
KNOWN_JUNK_INDEXES = (
    "idx_msg_chat_date",
)

_INDEX_COLS_RE = re.compile(r"\(([^)]+)\)")


def extract_index_columns(create_sql: str) -> list[str]:
    """Extract column names from a CREATE INDEX statement."""
    m = _INDEX_COLS_RE.search(create_sql)
    if not m:
        return []
    cols = []
    for part in m.group(1).split(","):
        tok = part.strip().split()[0].strip('"`[]')
        if tok:
            cols.append(tok)
    return cols


def resolve_backup_device_dir(path: Path) -> Path:
    """
    Accept either the device backup directory itself (containing Manifest.db)
    or a parent directory containing a single <UDID> backup directory.
    """
    if (path / "Manifest.db").is_file():
        return path
    candidates = [p for p in path.iterdir() if p.is_dir() and (p / "Manifest.db").is_file()]
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        names = ", ".join(c.name for c in sorted(candidates))
        raise SystemExit(
            f"Multiple device backups found in {path}: {names}. "
            "Pass the specific <UDID> directory."
        )
    raise SystemExit(f"No Manifest.db found in {path} or its immediate subdirectories.")


def ensure_unencrypted(device_dir: Path) -> None:
    manifest_plist = device_dir / "Manifest.plist"
    if manifest_plist.is_file():
        pl = plistlib.loads(manifest_plist.read_bytes())
        if pl.get("IsEncrypted"):
            raise SystemExit(
                f"Backup at {device_dir} is encrypted. "
                "Create an unencrypted local backup first (or disable backup encryption in Finder / idevicebackup2)."
            )


def find_chatstorage_in_backup(device_dir: Path, apps: Iterable[str]) -> dict[str, tuple[str, Path]]:
    """Return {app_key: (file_id, disk_path)} for each requested app present in Manifest.db."""
    ensure_unencrypted(device_dir)
    con = sqlite3.connect(f"file:{device_dir / 'Manifest.db'}?mode=ro", uri=True)
    found: dict[str, tuple[str, Path]] = {}
    try:
        for app_key in apps:
            dom = APP_DOMAINS[app_key]
            row = con.execute(
                "SELECT fileID FROM Files WHERE domain = ? AND relativePath = 'ChatStorage.sqlite' AND flags = 1",
                (dom,),
            ).fetchone()
            if row:
                fid = row[0]
                disk_path = device_dir / fid[:2] / fid
                if disk_path.is_file():
                    found[app_key] = (fid, disk_path)
    finally:
        con.close()
    return found


def get_table_columns(con: sqlite3.Connection) -> dict[str, set[str]]:
    tables = [
        r[0]
        for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    ]
    out: dict[str, set[str]] = {}
    for tbl in tables:
        try:
            cols = {r[1] for r in con.execute(f'PRAGMA table_info("{tbl}")').fetchall()}
            out[tbl] = cols
        except sqlite3.DatabaseError:
            continue
    return out


def compute_missing_indexes(
    con: sqlite3.Connection,
    expected_indexes: list[tuple[str, str, str]] = NATIVE_CHATSTORAGE_INDEXES,
) -> list[tuple[str, str, str]]:
    """Return native indexes that are missing AND whose target table/columns exist in this DB."""
    existing_idx = {
        r[0]
        for r in con.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
    }
    table_cols = get_table_columns(con)
    missing: list[tuple[str, str, str]] = []
    for idx_name, tbl_name, ddl in expected_indexes:
        if idx_name in existing_idx:
            continue
        if tbl_name not in table_cols:
            continue
        req_cols = extract_index_columns(ddl)
        if all(c in table_cols[tbl_name] for c in req_cols):
            missing.append((idx_name, tbl_name, ddl))
    return missing


def benchmark_chatstorage(db_path: Path) -> list[tuple[str, float, str]]:
    """Run read-only representative Core Data queries and return (name, ms, query_plan)."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    results: list[tuple[str, float, str]] = []
    try:
        cur = con.cursor()
        row = cur.execute(
            "SELECT ZCHATSESSION, ZSTANZAID, ZMEDIAITEM FROM ZWAMESSAGE "
            "WHERE ZCHATSESSION IS NOT NULL AND ZSTANZAID IS NOT NULL "
            "LIMIT 1 OFFSET (SELECT COUNT(*)/2 FROM ZWAMESSAGE)"
        ).fetchone()
        if not row:
            return results
        cs, stz, mid = row
        queries = [
            ("Lookup by ZSTANZAID", "SELECT Z_PK FROM ZWAMESSAGE WHERE ZSTANZAID = ?", (stz,)),
            (
                "Chat messages (ZCHATSESSION, ZSORT)",
                "SELECT Z_PK FROM ZWAMESSAGE WHERE ZCHATSESSION = ? ORDER BY ZSORT DESC LIMIT 50",
                (cs,),
            ),
            (
                "Spotlight sync (ZSPOTLIGHTSTATUS)",
                "SELECT Z_PK FROM ZWAMESSAGE WHERE ZSPOTLIGHTSTATUS = 0 ORDER BY ZMESSAGEDATE DESC LIMIT 50",
                (),
            ),
        ]
        if mid is not None:
            queries.insert(
                2,
                ("Lookup by ZMEDIAITEM", "SELECT Z_PK FROM ZWAMESSAGE WHERE ZMEDIAITEM = ?", (mid,)),
            )
        for label, q, params in queries:
            plan_rows = cur.execute("EXPLAIN QUERY PLAN " + q, params).fetchall()
            plan = " | ".join(r[3] for r in plan_rows)
            t0 = time.perf_counter()
            cur.execute(q, params).fetchall()
            ms = (time.perf_counter() - t0) * 1000.0
            results.append((label, ms, plan))
    except sqlite3.DatabaseError:
        pass
    finally:
        con.close()
    return results


def diagnose_sqlite(label: str, db_path: Path) -> dict:
    """Inspect a single ChatStorage.sqlite file read-only and print a structured report."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        cur = con.cursor()
        ic = cur.execute("PRAGMA quick_check").fetchall()
        jm = cur.execute("PRAGMA journal_mode").fetchone()[0]
        av = cur.execute("PRAGMA auto_vacuum").fetchone()[0]
        fc = cur.execute("PRAGMA freelist_count").fetchone()[0]
        pc = cur.execute("PRAGMA page_count").fetchone()[0]

        tables = {
            r[0]
            for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        indexes = {
            r[0]
            for r in cur.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
        }

        msg_count = cur.execute("SELECT COUNT(*) FROM ZWAMESSAGE").fetchone()[0] if "ZWAMESSAGE" in tables else 0
        chat_count = cur.execute("SELECT COUNT(*) FROM ZWACHATSESSION").fetchone()[0] if "ZWACHATSESSION" in tables else 0

        missing_idx = compute_missing_indexes(con)
        missing_msg_idx = [m for m in missing_idx if m[1] == "ZWAMESSAGE"]
        junk_tables = sorted(t for t in KNOWN_JUNK_TABLES if t in tables)
        junk_indexes = sorted(i for i in KNOWN_JUNK_INDEXES if i in indexes)

        pk_mismatches = []
        if "Z_PRIMARYKEY" in tables:
            for ent, name, zmax in cur.execute(
                "SELECT Z_ENT, Z_NAME, Z_MAX FROM Z_PRIMARYKEY ORDER BY Z_ENT"
            ).fetchall():
                tbl = "Z" + name.upper()
                if tbl in tables:
                    rmax = cur.execute(f'SELECT COALESCE(MAX(Z_PK), 0) FROM "{tbl}"').fetchone()[0]
                    if zmax < rmax:
                        pk_mismatches.append((tbl, zmax, rmax))
    finally:
        con.close()

    bm = benchmark_chatstorage(db_path)

    print(f"\n=== {label} ({db_path.stat().st_size / 1024 / 1024:.2f} MB) ===")
    print(f"  Messages: {msg_count:,}  |  Chats: {chat_count:,}")
    print(f"  PRAGMA quick_check: {ic[0][0] if ic == [('ok',)] else ic}")
    print(f"  PRAGMA journal_mode: {jm}  |  auto_vacuum: {av} (native iOS = 2)  |  freelist: {fc}/{pc}")
    print(f"  Missing native indexes: {len(missing_idx)} total ({len(missing_msg_idx)} on ZWAMESSAGE)")
    if missing_idx:
        for idx_name, tbl_name, _ in missing_idx:
            print(f"    - {idx_name} (on {tbl_name})")
    if junk_tables or junk_indexes:
        print(f"  Third-party transfer junk detected: tables={junk_tables}, indexes={junk_indexes}")
    if pk_mismatches:
        print(f"  Z_PRIMARYKEY mismatches (Z_MAX < MAX(Z_PK)): {pk_mismatches}")
    else:
        print("  Z_PRIMARYKEY counters: OK")
    if bm:
        print("  Representative Core Data query plans:")
        for qname, ms, plan in bm:
            flag = "  <-- FULL TABLE SCAN!" if "SCAN ZWAMESSAGE" in plan else ""
            print(f"    {qname:38s}: {ms:7.2f} ms | {plan}{flag}")

    needs_fix = bool(missing_idx or junk_tables or junk_indexes or av != 2 or pk_mismatches)
    verdict = "NEEDS REPAIR" if needs_fix else "HEALTHY"
    print(f"  Verdict: {verdict}")
    return {
        "needs_fix": needs_fix,
        "missing_indexes": missing_idx,
        "junk_tables": junk_tables,
        "junk_indexes": junk_indexes,
        "auto_vacuum": av,
        "pk_mismatches": pk_mismatches,
        "messages": msg_count,
    }


def repair_chatstorage(src_db: Path, dst_db: Path, fix_pk: bool = True) -> dict:
    """
    Repair a copy of ChatStorage.sqlite without ever modifying src_db.
    Verifies PRAGMA integrity_check == ok and 100% row count parity on all real tables.
    """
    dst_db.parent.mkdir(parents=True, exist_ok=True)
    for ext in ("", "-wal", "-shm"):
        p = Path(str(dst_db) + ext)
        if p.exists():
            p.unlink()
    shutil.copy2(src_db, dst_db)

    # Record BEFORE row counts across all real (non-junk) tables
    c0 = sqlite3.connect(f"file:{src_db}?mode=ro", uri=True)
    try:
        real_tables = [
            r[0]
            for r in c0.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            ).fetchall()
            if r[0] not in KNOWN_JUNK_TABLES
        ]
        before_counts = {
            t: c0.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            for t in real_tables
        }
    finally:
        c0.close()

    before_bm = benchmark_chatstorage(src_db)
    t0 = time.perf_counter()

    con = sqlite3.connect(dst_db)
    try:
        cur = con.cursor()
        # Switch temporarily to DELETE journal mode so VACUUM + auto_vacuum change is clean
        cur.execute("PRAGMA journal_mode = DELETE")

        # 1. Remove known junk indexes & tables left by third-party Android->iOS tools
        for idx in KNOWN_JUNK_INDEXES:
            cur.execute(f'DROP INDEX IF EXISTS "{idx}"')
        for tbl in KNOWN_JUNK_TABLES:
            cur.execute(f'DROP TABLE IF EXISTS "{tbl}"')
        con.commit()

        # 2. Fix any out-of-sync Z_PRIMARYKEY Z_MAX counters (only ever bumps up to MAX(Z_PK))
        fixed_pks = []
        if fix_pk and "Z_PRIMARYKEY" in real_tables:
            for ent, name, zmax in cur.execute(
                "SELECT Z_ENT, Z_NAME, Z_MAX FROM Z_PRIMARYKEY ORDER BY Z_ENT"
            ).fetchall():
                tbl = "Z" + name.upper()
                if tbl in real_tables:
                    rmax = cur.execute(f'SELECT COALESCE(MAX(Z_PK), 0) FROM "{tbl}"').fetchone()[0]
                    if zmax < rmax:
                        cur.execute(
                            "UPDATE Z_PRIMARYKEY SET Z_MAX = ? WHERE Z_ENT = ?",
                            (rmax, ent),
                        )
                        fixed_pks.append((tbl, zmax, rmax))
            con.commit()

        # 3. Enable native iOS Core Data auto_vacuum=2 (INCREMENTAL) and VACUUM
        cur.execute("PRAGMA auto_vacuum = 2")
        cur.execute("VACUUM")

        # 4. Recreate all missing native Core Data indexes
        missing = compute_missing_indexes(con)
        for _, _, ddl in missing:
            cur.execute(ddl)
        con.commit()

        # 5. Restore native WAL mode and cleanly truncate the WAL
        cur.execute("PRAGMA journal_mode = WAL")
        cur.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.commit()

        # 6. Strict verification: integrity_check + 100% row count parity + 0 missing indexes
        ic = cur.execute("PRAGMA integrity_check").fetchall()
        if ic != [("ok",)]:
            raise RuntimeError(f"PRAGMA integrity_check failed after repair: {ic[:5]}")

        after_counts = {
            t: cur.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            for t in real_tables
        }
        if after_counts != before_counts:
            diff = {
                t: (before_counts[t], after_counts[t])
                for t in real_tables
                if before_counts[t] != after_counts[t]
            }
            raise RuntimeError(f"Row count mismatch after repair: {diff}")

        remaining_missing = compute_missing_indexes(con)
        if remaining_missing:
            raise RuntimeError(f"Indexes still missing after repair: {[m[0] for m in remaining_missing]}")

        av = cur.execute("PRAGMA auto_vacuum").fetchone()[0]
        jm = cur.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        con.close()

    dt = time.perf_counter() - t0
    after_bm = benchmark_chatstorage(dst_db)
    return {
        "elapsed_s": dt,
        "src_bytes": src_db.stat().st_size,
        "dst_bytes": dst_db.stat().st_size,
        "created_indexes": [m[0] for m in missing],
        "fixed_pks": fixed_pks,
        "auto_vacuum": av,
        "journal_mode": jm,
        "before_bm": before_bm,
        "after_bm": after_bm,
    }


def build_patched_full_backup(
    src_device_dir: Path,
    patched_root: Path,
    repaired_dbs: dict[str, Path],
) -> Path:
    """
    Build a complete, Apple-native patched backup copy using filesystem hardlinks
    (instant & minimal extra disk space on APFS/ext4/NTFS) with ONLY the repaired
    ChatStorage.sqlite file(s) replaced and their Manifest.db metadata updated.

    Why a full patched backup instead of a stripped Manifest.db v3.3 partial restore:
    On modern iOS (iOS 17–27+), pushing a stripped Manifest.db v3.3 backup resets
    Home Screen layout / iOS settings (and with --system --settings can trigger a
    factory reset). Restoring a complete patched backup via Finder or
    `idevicebackup2 restore --system --settings` preserves Home Screen layout,
    settings, apps, photos, and media alongside the repaired WhatsApp database(s).
    """
    udid = src_device_dir.name
    dst_device_dir = patched_root / udid
    if dst_device_dir.exists():
        shutil.rmtree(dst_device_dir)
    dst_device_dir.mkdir(parents=True, exist_ok=True)

    for fn in ("Info.plist", "Manifest.plist", "Status.plist", "Manifest.db"):
        src_p = src_device_dir / fn
        if not src_p.is_file():
            raise SystemExit(f"Required backup metadata file missing: {src_p}")
        shutil.copy2(src_p, dst_device_dir / fn)

    con = sqlite3.connect(dst_device_dir / "Manifest.db")
    replace_fids: dict[str, Path] = {}
    try:
        cur = con.cursor()
        now = int(time.time())
        for app_key, repaired_db in repaired_dbs.items():
            dom = APP_DOMAINS[app_key]
            row = cur.execute(
                "SELECT fileID, file FROM Files WHERE domain = ? AND relativePath = 'ChatStorage.sqlite' AND flags = 1",
                (dom,),
            ).fetchone()
            if not row:
                raise RuntimeError(f"ChatStorage.sqlite entry missing in Manifest.db for {dom}")
            fid, orig_blob = row
            replace_fids[fid] = repaired_db
            pl = plistlib.loads(orig_blob)
            meta = pl["$objects"][1]
            sz = repaired_db.stat().st_size
            meta["Size"] = sz
            meta["LastModified"] = now
            meta["LastStatusChange"] = now
            if "Digest" in meta:
                meta["Digest"] = hashlib.sha1(repaired_db.read_bytes()).digest()
            new_blob = plistlib.dumps(pl, fmt=plistlib.FMT_BINARY)
            cur.execute("UPDATE Files SET file = ? WHERE fileID = ?", (new_blob, fid))

        con.commit()
        ic = cur.execute("PRAGMA quick_check").fetchall()
        if ic != [("ok",)]:
            raise RuntimeError(f"Patched Manifest.db quick_check failed: {ic}")
    finally:
        con.close()

    # Hardlink all unchanged backup payload files; copy in the repaired SQLite file(s)
    for entry in os.scandir(src_device_dir):
        if entry.is_dir() and len(entry.name) == 2:
            out_sub = dst_device_dir / entry.name
            out_sub.mkdir(parents=True, exist_ok=True)
            for f in os.scandir(entry.path):
                dst_f = out_sub / f.name
                if f.name in replace_fids:
                    shutil.copy2(replace_fids[f.name], dst_f)
                else:
                    try:
                        os.link(f.path, dst_f)
                    except OSError:
                        shutil.copy2(f.path, dst_f)

    return dst_device_dir


def cmd_diagnose(args: argparse.Namespace) -> int:
    target = Path(args.path).expanduser().resolve()
    if target.is_file():
        diagnose_sqlite(target.name, target)
        return 0

    device_dir = resolve_backup_device_dir(target)
    apps = list(APP_DOMAINS.keys()) if args.app == "both" else [args.app]
    found = find_chatstorage_in_backup(device_dir, apps)
    if not found:
        print(f"No WhatsApp / WA Business ChatStorage.sqlite found in {device_dir}")
        return 1
    for app_key, (_, db_path) in found.items():
        diagnose_sqlite(APP_LABELS[app_key], db_path)
    return 0


def cmd_repair(args: argparse.Namespace) -> int:
    target = Path(args.path).expanduser().resolve()
    out_dir = Path(args.out).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Single-file mode
    if target.is_file():
        dst = out_dir / target.name
        res = repair_chatstorage(target, dst)
        print(
            f"Repaired {target.name} -> {dst} in {res['elapsed_s']:.1f}s "
            f"({len(res['created_indexes'])} indexes restored, auto_vacuum={res['auto_vacuum']}, journal_mode={res['journal_mode']})"
        )
        return 0

    # Backup directory mode
    device_dir = resolve_backup_device_dir(target)
    apps = list(APP_DOMAINS.keys()) if args.app == "both" else [args.app]
    found = find_chatstorage_in_backup(device_dir, apps)
    if not found:
        raise SystemExit(f"No WhatsApp / WA Business ChatStorage.sqlite found in {device_dir}")

    repaired_dbs: dict[str, Path] = {}
    for app_key, (_, src_db) in found.items():
        label = APP_LABELS[app_key]
        dst_db = out_dir / "repaired_sqlite" / APP_DOMAINS[app_key] / "ChatStorage.sqlite"
        print(f"\nRepairing {label}...")
        res = repair_chatstorage(src_db, dst_db)
        repaired_dbs[app_key] = dst_db
        print(
            f"  Done in {res['elapsed_s']:.1f}s | "
            f"Size: {res['src_bytes']/1024/1024:.2f} MB -> {res['dst_bytes']/1024/1024:.2f} MB | "
            f"Created {len(res['created_indexes'])} missing native indexes | "
            f"auto_vacuum={res['auto_vacuum']} | journal_mode={res['journal_mode']}"
        )
        if res["fixed_pks"]:
            print(f"  Fixed Z_PRIMARYKEY counters: {res['fixed_pks']}")
        if res["before_bm"] and res["after_bm"]:
            print("  Query speedup (before -> after):")
            for (qname, ms_b, _), (_, ms_a, plan_a) in zip(res["before_bm"], res["after_bm"]):
                ratio = (ms_b / ms_a) if ms_a > 0 else 0
                print(f"    {qname:38s}: {ms_b:7.2f} ms -> {ms_a:6.3f} ms ({ratio:6.0f}x) | {plan_a}")

    patched_root = out_dir / "backup_full_fixed"
    print(f"\nBuilding full patched backup (hardlinked, preserving all settings/apps/photos)...")
    build_patched_full_backup(device_dir, patched_root, repaired_dbs)
    print(f"\nFull patched backup ready: {patched_root}")
    print("Your original backup was NOT modified.")
    print("Next step (after force-closing WhatsApp and turning off Find My iPhone):")
    print(f"  python3 {Path(__file__).name} restore {patched_root}")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    backup_root = Path(args.backup_dir).expanduser().resolve()
    device_dir = resolve_backup_device_dir(backup_root)
    backup_parent = device_dir.parent
    udid = args.udid or device_dir.name

    # Sanity check: ensure this is a COMPLETE backup (contains HomeDomain + WhatsApp),
    # NOT a stripped Manifest.db v3.3 partial backup (which resets settings/Home Screen).
    con = sqlite3.connect(f"file:{device_dir / 'Manifest.db'}?mode=ro", uri=True)
    try:
        total_rows = con.execute("SELECT COUNT(*) FROM Files").fetchone()[0]
        has_home = con.execute(
            "SELECT 1 FROM Files WHERE domain = 'HomeDomain' LIMIT 1"
        ).fetchone() is not None
    finally:
        con.close()

    if not has_home:
        raise SystemExit(
            "Refusing to restore a stripped Manifest.db without HomeDomain "
            "(restoring a stripped v3.3 Manifest.db resets iOS settings and Home Screen layout). "
            "Use the full patched backup generated by `repair` instead."
        )

    if not shutil.which("idevicebackup2"):
        raise SystemExit(
            "`idevicebackup2` not found. Install libimobiledevice (`brew install libimobiledevice`) "
            "or restore the patched backup via Finder."
        )

    print(f"Target UDID: {udid}")
    print(f"Patched full backup: {device_dir} ({total_rows:,} manifest entries)")
    print("Command: idevicebackup2 restore --system --settings ...")

    if not args.yes:
        print("\nPre-flight checklist:")
        print("  1. You have an untouched copy of your original full backup.")
        print("  2. WhatsApp / WA Business are force-closed on your iPhone.")
        print("  3. Find My iPhone is temporarily turned OFF.")
        ans = input("\nType RESTORE to restore the patched full backup to your iPhone: ").strip()
        if ans != "RESTORE":
            print("Aborted.")
            return 1

    cmd = ["idevicebackup2", "-u", udid, "restore", "--system", "--settings", str(backup_parent)]
    print("Running:", " ".join(cmd))
    proc = subprocess.run(cmd)
    return proc.returncode


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="whatsapp_ios_fix.py",
        description="Diagnose and repair slow/crashing iOS WhatsApp & WA Business databases after Android-to-iOS transfers.",
    )
    sub = p.add_subparsers(dest="command", required=True)

    p_diag = sub.add_parser("diagnose", help="Inspect ChatStorage.sqlite (read-only) for missing indexes and transfer damage.")
    p_diag.add_argument("path", help="Path to an unencrypted iOS backup directory OR directly to a ChatStorage.sqlite file.")
    p_diag.add_argument("--app", choices=("whatsapp", "business", "both"), default="both")
    p_diag.set_defaults(func=cmd_diagnose)

    p_rep = sub.add_parser("repair", help="Repair copies of ChatStorage.sqlite and build a full patched backup ready to restore.")
    p_rep.add_argument("path", help="Path to an unencrypted iOS backup directory OR directly to a ChatStorage.sqlite file.")
    p_rep.add_argument("--out", "-o", required=True, help="Output directory for repaired SQLite file(s) and backup_full_fixed/.")
    p_rep.add_argument("--app", choices=("whatsapp", "business", "both"), default="both")
    p_rep.set_defaults(func=cmd_repair)

    p_res = sub.add_parser("restore", help="Restore the full patched backup to a connected iPhone via idevicebackup2.")
    p_res.add_argument("backup_dir", help="Path to the backup_full_fixed directory generated by `repair`.")
    p_res.add_argument("--udid", help="Optional target device UDID (defaults to backup folder name).")
    p_res.add_argument("--yes", action="store_true", help="Skip interactive confirmation prompt.")
    p_res.set_defaults(func=cmd_restore)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
