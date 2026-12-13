import hashlib
import plistlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

import whatsapp_ios_fix as waf


def create_poisoned_chatstorage(db_path: Path, num_rows: int = 200) -> None:
    """Create a minimal synthetic ChatStorage.sqlite mimicking a broken Wondershare transfer."""
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA auto_vacuum = 0")
    con.execute("PRAGMA journal_mode = WAL")
    con.execute(
        """
        CREATE TABLE Z_PRIMARYKEY (
            Z_ENT INTEGER PRIMARY KEY,
            Z_NAME VARCHAR,
            Z_SUPER INTEGER,
            Z_MAX INTEGER
        )
        """
    )
    con.execute(
        """
        CREATE TABLE ZWACHATSESSION (
            Z_PK INTEGER PRIMARY KEY,
            ZCONTACTJID VARCHAR,
            ZGROUPINFO INTEGER,
            ZLASTMESSAGE INTEGER,
            ZPROPERTIES INTEGER,
            ZIDENTITYVERIFICATIONEPOCH INTEGER,
            ZIDENTITYVERIFICATIONSTATE INTEGER,
            ZLASTMESSAGEDATE TIMESTAMP,
            ZREMOVED INTEGER,
            ZSESSIONTYPE INTEGER,
            ZSPOTLIGHTSTATUS INTEGER
        )
        """
    )
    con.execute(
        """
        CREATE TABLE ZWAMESSAGE (
            Z_PK INTEGER PRIMARY KEY,
            ZCHATSESSION INTEGER,
            ZGROUPMEMBER INTEGER,
            ZLASTSESSION INTEGER,
            ZMEDIAITEM INTEGER,
            ZMESSAGEINFO INTEGER,
            ZPARENTMESSAGE INTEGER,
            ZDOCID INTEGER,
            ZMESSAGEDATE TIMESTAMP,
            ZMESSAGEERRORSTATUS INTEGER,
            ZMESSAGESTATUS INTEGER,
            ZMESSAGETYPE INTEGER,
            ZSORT INTEGER,
            ZSTANZAID VARCHAR,
            ZSTARRED INTEGER,
            ZMEDIASECTIONID INTEGER,
            ZDATAITEMVERSION INTEGER,
            ZSPOTLIGHTSTATUS INTEGER,
            ZTEXT VARCHAR
        )
        """
    )
    # Inject junk third-party artifacts
    con.execute("CREATE INDEX idx_msg_chat_date ON ZWAMESSAGE(ZCHATSESSION, ZMESSAGEDATE DESC)")
    con.execute("CREATE VIRTUAL TABLE ZWAMESSAGE_fts USING fts4(_id, content)")

    con.execute("INSERT INTO ZWACHATSESSION (Z_PK, ZCONTACTJID) VALUES (1, '12345@s.whatsapp.net')")
    con.executemany(
        """
        INSERT INTO ZWAMESSAGE (
            Z_PK, ZCHATSESSION, ZMEDIAITEM, ZMESSAGEDATE, ZSORT, ZSTANZAID, ZSPOTLIGHTSTATUS, ZTEXT
        ) VALUES (?, 1, ?, ?, ?, ?, 0, ?)
        """,
        [(i, i, 750000000 + i, i, f"STZ_{i:06d}", f"msg {i}") for i in range(1, num_rows + 1)],
    )
    # Deliberately stale Z_MAX to test Z_PRIMARYKEY repair too
    con.execute("INSERT INTO Z_PRIMARYKEY VALUES (1, 'WAChatSession', 0, 1)")
    con.execute("INSERT INTO Z_PRIMARYKEY VALUES (2, 'WAMessage', 0, 10)")
    con.commit()
    con.close()


def create_synthetic_backup(root: Path, udid: str = "TEST-UDID-0001") -> Path:
    dev = root / udid
    dev.mkdir(parents=True)
    with open(dev / "Manifest.plist", "wb") as f:
        plistlib.dump({"IsEncrypted": False, "Version": "10.0"}, f)
    with open(dev / "Info.plist", "wb") as f:
        plistlib.dump({"Device Name": "Test iPhone"}, f)
    with open(dev / "Status.plist", "wb") as f:
        plistlib.dump({"BackupState": "new", "SnapshotState": "finished"}, f)

    dom = waf.APP_DOMAINS["whatsapp"]
    root_fid = hashlib.sha1(f"{dom}-".encode()).hexdigest()
    db_fid = hashlib.sha1(f"{dom}-ChatStorage.sqlite".encode()).hexdigest()

    db_dir = dev / db_fid[:2]
    db_dir.mkdir(parents=True)
    db_file = db_dir / db_fid
    create_poisoned_chatstorage(db_file)

    mdb = sqlite3.connect(dev / "Manifest.db")
    mdb.execute("CREATE TABLE Files (fileID TEXT PRIMARY KEY, domain TEXT, relativePath TEXT, flags INTEGER, file BLOB)")
    mdb.execute("CREATE TABLE Properties (key TEXT PRIMARY KEY, value BLOB)")

    root_pl = plistlib.dumps(
        {
            "$version": 100000,
            "$archiver": "NSKeyedArchiver",
            "$top": {"root": plistlib.UID(1)},
            "$objects": [
                "$null",
                {"RelativePath": plistlib.UID(2), "Mode": 16877, "UserID": 501, "GroupID": 501, "Size": 0},
                "",
            ],
        },
        fmt=plistlib.FMT_BINARY,
    )
    file_pl = plistlib.dumps(
        {
            "$version": 100000,
            "$archiver": "NSKeyedArchiver",
            "$top": {"root": plistlib.UID(1)},
            "$objects": [
                "$null",
                {
                    "RelativePath": plistlib.UID(2),
                    "Mode": 33188,
                    "UserID": 501,
                    "GroupID": 501,
                    "Size": db_file.stat().st_size,
                    "ProtectionClass": 3,
                    "LastModified": 1700000000,
                    "LastStatusChange": 1700000000,
                    "Birth": 1700000000,
                    "InodeNumber": 12345,
                },
                "ChatStorage.sqlite",
            ],
        },
        fmt=plistlib.FMT_BINARY,
    )
    mdb.execute("INSERT INTO Files VALUES (?, ?, '', 2, ?)", (root_fid, dom, root_pl))
    mdb.execute("INSERT INTO Files VALUES (?, ?, 'ChatStorage.sqlite', 1, ?)", (db_fid, dom, file_pl))
    # Include a HomeDomain root entry so backup looks like a complete full backup
    home_fid = hashlib.sha1(b"HomeDomain-").hexdigest()
    mdb.execute("INSERT INTO Files VALUES (?, 'HomeDomain', '', 2, ?)", (home_fid, root_pl))
    mdb.commit()
    mdb.close()
    return dev


class TestWhatsAppIOSFix(unittest.TestCase):
    def test_diagnose_and_repair_full_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            dev_dir = create_synthetic_backup(tmp_path / "backup")

            found = waf.find_chatstorage_in_backup(dev_dir, ["whatsapp"])
            self.assertIn("whatsapp", found)
            _, orig_db = found["whatsapp"]

            diag = waf.diagnose_sqlite("WhatsApp", orig_db)
            self.assertTrue(diag["needs_fix"])
            self.assertEqual(diag["auto_vacuum"], 0)
            self.assertIn("ZWAMESSAGE_fts", diag["junk_tables"])
            self.assertIn("idx_msg_chat_date", diag["junk_indexes"])
            self.assertEqual(len([m for m in diag["missing_indexes"] if m[1] == "ZWAMESSAGE"]), 19)
            self.assertEqual(diag["pk_mismatches"], [("ZWAMESSAGE", 10, 200)])

            out_dir = tmp_path / "out"
            rc = waf.main(["repair", str(tmp_path / "backup"), "--out", str(out_dir), "--app", "whatsapp"])
            self.assertEqual(rc, 0)

            repaired_db = out_dir / "repaired_sqlite" / waf.APP_DOMAINS["whatsapp"] / "ChatStorage.sqlite"
            self.assertTrue(repaired_db.is_file())

            diag_after = waf.diagnose_sqlite("WhatsApp (repaired)", repaired_db)
            self.assertFalse(diag_after["needs_fix"])
            self.assertEqual(diag_after["auto_vacuum"], 2)
            self.assertEqual(diag_after["missing_indexes"], [])
            self.assertEqual(diag_after["junk_tables"], [])
            self.assertEqual(diag_after["junk_indexes"], [])
            self.assertEqual(diag_after["pk_mismatches"], [])
            self.assertEqual(diag_after["messages"], 200)

            # Verify full patched backup preserves HomeDomain and updates ChatStorage.sqlite metadata
            patched_dev = out_dir / "backup_full_fixed" / "TEST-UDID-0001"
            con = sqlite3.connect(patched_dev / "Manifest.db")
            rows = con.execute("SELECT fileID, domain, relativePath, flags, file FROM Files ORDER BY domain, relativePath").fetchall()
            con.close()
            domains = {r[1] for r in rows}
            self.assertIn("HomeDomain", domains)
            self.assertIn(waf.APP_DOMAINS["whatsapp"], domains)
            for fid, dom, rp, flags, blob in rows:
                if flags == 1 and rp == "ChatStorage.sqlite":
                    f_on_disk = patched_dev / fid[:2] / fid
                    self.assertTrue(f_on_disk.is_file())
                    self.assertEqual(f_on_disk.stat().st_size, repaired_db.stat().st_size)
                    pl = plistlib.loads(blob)
                    self.assertEqual(pl["$objects"][1]["Size"], f_on_disk.stat().st_size)


if __name__ == "__main__":
    unittest.main()
