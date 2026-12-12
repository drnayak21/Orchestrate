"""Retrieve a case's source records as they appeared on its decision date."""
import argparse
import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def load_case(dataset, case_id, sample=False):
    filename = "sample_marketing_requests.csv" if sample else "marketing_requests.csv"
    with (dataset / filename).open(encoding="utf-8", newline="") as stream:
        request = next((r for r in csv.DictReader(stream) if r["case_id"] == case_id), None)
    if request is None:
        raise ValueError(f"Unknown case in {filename}: {case_id}")
    cutoff = request["as_of"]
    with closing(sqlite3.connect(":memory:", uri=True)) as db:
        db.row_factory = sqlite3.Row
        tables = ("case_scopes", "delivery_report", "ads", "ad_limits", "ab_tests",
                  "outcome_reports", "secondary_reports", "video_segment_metrics")
        for table in tables:
            path = (dataset / f"{table}.sqlite").resolve(strict=True)
            db.execute(f"ATTACH DATABASE ? AS db_{table}", (path.as_uri() + "?mode=ro",))

        def rows(sql, *args):
            return [dict(row) for row in db.execute(sql, args)]

        scopes = "SELECT scope_id FROM case_scopes WHERE case_id=?"
        deliveries = f"SELECT * FROM delivery_report WHERE scope_id IN ({scopes}) AND delivery_date<=?"
        packet = {"request": request, "scopes": rows("SELECT * FROM case_scopes WHERE case_id=?", case_id),
                  "deliveries": rows(deliveries, case_id, cutoff)}
        for table in ("outcome_reports", "secondary_reports", "ab_tests", "video_segment_metrics"):
            packet[table] = rows(f"SELECT * FROM {table} WHERE delivery_id IN "
                                 f"(SELECT delivery_id FROM ({deliveries})) AND reported_on<=?",
                                 case_id, cutoff, cutoff)
        packet["ads"] = rows(f"SELECT * FROM ads WHERE ad_id IN (SELECT ad_id FROM ({deliveries}))",
                             case_id, cutoff)
        packet["ad_limits"] = rows(f"SELECT * FROM ad_limits WHERE scope_id IN ({scopes}) "
                                   "AND reported_on<=? AND effective_on<=?", case_id, cutoff, cutoff)
    marker = f'**Campaign ID** `{request["campaign_id"]}`'
    briefs = [s for p in (dataset / "campaign_briefs").glob("*.md")
              if marker in (s := p.read_text(encoding="utf-8"))]
    if len(briefs) != 1:
        raise ValueError(f"Expected one brief for {request['campaign_id']}")
    packet["brief"] = briefs[0]
    return packet


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_id")
    parser.add_argument("--sample", action="store_true")
    args = parser.parse_args()
    print(json.dumps(load_case(Path(__file__).resolve().parents[1] / "dataset",
                               args.case_id, args.sample), ensure_ascii=False))
