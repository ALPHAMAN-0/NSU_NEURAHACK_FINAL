"""Audit export as CSV (DLV-13). One row per audit event, with the epoch and both versions."""
from __future__ import annotations

import csv
import io
import sqlite3

from nrw.cases.audit import COLUMNS
from nrw.ingest.store import current_epoch


def export_csv(conn: sqlite3.Connection, epoch: str = "all", case_id: str | None = None) -> str:
    """`epoch`: "all", "current" or an epoch number. `case_id` limits the export to one case."""
    sql, args = f"SELECT {', '.join(COLUMNS)} FROM audit_events WHERE 1=1", []
    if epoch == "current":
        sql += " AND epoch = ?"
        args.append(current_epoch(conn))
    elif epoch != "all":
        sql += " AND epoch = ?"
        args.append(int(epoch))
    if case_id:
        sql += " AND case_id = ?"
        args.append(case_id)
    sql += " ORDER BY seq"
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(COLUMNS)
    for row in conn.execute(sql, args):
        writer.writerow(["" if row[c] is None else row[c] for c in COLUMNS])
    return buf.getvalue()
