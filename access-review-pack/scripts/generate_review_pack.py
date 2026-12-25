"""Build the quarterly access review pack.

Loads the CSVs into SQLite, runs every query in sql/queries, and writes an
Excel workbook, one CSV per query, and a markdown summary.

    python3 scripts/generate_review_pack.py --data data --out outputs --as-of 2026-12-25
"""
from __future__ import annotations

import argparse
import csv
import os
import sqlite3
from datetime import date
from typing import Any, Dict, List, Sequence, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

TABLES = [
    ("users", "users.csv"),
    ("applications", "applications.csv"),
    ("entitlements", "entitlements.csv"),
    ("grants", "grants.csv"),
    ("sod_rules", "sod_rules.csv"),
]

QUERIES = [
    ("uar_worklist", "01_uar_worklist.sql", "UAR Worklist"),
    ("orphaned_access", "02_orphaned_access.sql", "Orphaned Access"),
    ("dormant_access", "03_dormant_access.sql", "Dormant Access"),
    ("sod_conflicts", "04_sod_conflicts.sql", "SoD Conflicts"),
    ("privileged_access", "05_privileged_access.sql", "Privileged Access"),
    ("manager_rollup", "06_manager_rollup.sql", "Manager Rollup"),
]

HEADER_FILL = PatternFill("solid", fgColor="1F3A5F")
HEADER_FONT = Font(color="FFFFFF", bold=True)
RISK_FILL = PatternFill("solid", fgColor="FBE3E3")


def load_database(data_dir: str, db_path: str) -> sqlite3.Connection:
    if os.path.exists(db_path):
        os.remove(db_path)
    connection = sqlite3.connect(db_path)
    with open(os.path.join("sql", "schema.sql"), encoding="utf-8") as handle:
        connection.executescript(handle.read())
    for table, filename in TABLES:
        path = os.path.join(data_dir, filename)
        with open(path, newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            rows = [tuple((row.get(column) or None) for column in reader.fieldnames)
                    for row in reader]
            placeholders = ",".join("?" for _ in reader.fieldnames)
            connection.executemany(
                f"INSERT INTO {table} ({','.join(reader.fieldnames)}) VALUES ({placeholders})",
                rows,
            )
    connection.commit()
    return connection


def run_query(connection: sqlite3.Connection, filename: str, params: Dict[str, Any]
              ) -> Tuple[List[str], List[Sequence[Any]]]:
    with open(os.path.join("sql", "queries", filename), encoding="utf-8") as handle:
        sql = handle.read()
    cursor = connection.execute(sql, params)
    columns = [description[0] for description in cursor.description]
    return columns, cursor.fetchall()


def write_csv(path: str, columns: List[str], rows: List[Sequence[Any]]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        writer.writerows(rows)


def style_sheet(sheet, columns: List[str], rows: List[Sequence[Any]]) -> None:
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{len(rows) + 1}"
    for index, column in enumerate(columns, start=1):
        cell = sheet.cell(row=1, column=index)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center")
        width = max([len(str(column))] + [len(str(row[index - 1])) for row in rows[:200]])
        sheet.column_dimensions[get_column_letter(index)].width = min(max(12, width + 2), 52)
    for row_index, row in enumerate(rows, start=2):
        for column_index, value in enumerate(row, start=1):
            cell = sheet.cell(row=row_index, column=column_index, value=value)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                cell.number_format = "0"
    if "sensitivity" in columns:
        position = columns.index("sensitivity")
        for row_index, row in enumerate(rows, start=2):
            if row[position] == "privileged":
                for column_index in range(1, len(columns) + 1):
                    sheet.cell(row=row_index, column=column_index).fill = RISK_FILL


def preview(columns: List[str], rows: List[Sequence[Any]], limit: int) -> None:
    """Print the first rows of a sheet, so a demo needs no spreadsheet."""
    widths = [len(str(column)) for column in columns]
    for row in rows[:limit]:
        for index, value in enumerate(row):
            widths[index] = max(widths[index], len(str(value)))
    line = "  ".join(str(column).ljust(widths[index]) for index, column in enumerate(columns))
    print(line)
    print("-" * len(line))
    for row in rows[:limit]:
        print("  ".join(str(value).ljust(widths[index]) for index, value in enumerate(row)))


def build_pack(data_dir: str, out_dir: str, db_path: str, as_of: str,
               dormant_days: int, show: int = 0) -> Dict[str, int]:
    os.makedirs(out_dir, exist_ok=True)
    connection = load_database(data_dir, db_path)
    params = {"as_of": as_of, "dormant_days": dormant_days}

    results: Dict[str, Tuple[List[str], List[Sequence[Any]]]] = {}
    for key, filename, _title in QUERIES:
        results[key] = run_query(connection, filename, params)

    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    summary_rows = [
        ["Access review pack"],
        ["As of", as_of],
        ["Dormant threshold (days)", dormant_days],
        [],
        ["Sheet", "Rows", "What it answers"],
        ["UAR Worklist", len(results["uar_worklist"][1]),
         "Every active grant, for the reviewer to approve or remove"],
        ["Orphaned Access", len(results["orphaned_access"][1]),
         "Leavers who still hold access"],
        ["Dormant Access", len(results["dormant_access"][1]),
         f"Access unused for {dormant_days}+ days or never used"],
        ["SoD Conflicts", len(results["sod_conflicts"][1]),
         "One person holding both halves of a toxic pair"],
        ["Privileged Access", len(results["privileged_access"][1]),
         "Standing privileged entitlements and their holders"],
        ["Manager Rollup", len(results["manager_rollup"][1]),
         "Per-manager totals to sign"],
    ]
    for row in summary_rows:
        summary.append(row)
    summary["A1"].font = Font(bold=True, size=14)
    for cell in ("A5", "B5", "C5"):
        summary[cell].font = HEADER_FONT
        summary[cell].fill = HEADER_FILL
    summary.column_dimensions["A"].width = 22
    summary.column_dimensions["B"].width = 10
    summary.column_dimensions["C"].width = 62
    for row in summary.iter_rows(min_row=6, min_col=1, max_col=3):
        row[0].font = Font(bold=True)

    for key, _filename, title in QUERIES:
        columns, rows = results[key]
        sheet = workbook.create_sheet(title[:31])
        sheet.append(columns)
        for row in rows:
            sheet.append(list(row))
        style_sheet(sheet, columns, rows)
        write_csv(os.path.join(out_dir, f"{key}.csv"), columns, rows)

    workbook.save(os.path.join(out_dir, "review_pack.xlsx"))

    counts = {key: len(results[key][1]) for key in results}
    with open(os.path.join(out_dir, "summary.md"), "w", encoding="utf-8") as handle:
        handle.write(f"# Access review pack, as of {as_of}\n\n")
        handle.write(f"Dormant threshold: {dormant_days} days.\n\n")
        handle.write("| Sheet | Rows | What it answers |\n| --- | --- | --- |\n")
        for row in summary_rows[5:]:
            handle.write(f"| {row[0]} | {row[1]} | {row[2]} |\n")
        handle.write("\n## The findings that matter first\n\n")
        handle.write(f"- {counts['orphaned_access']} active grants belong to people who have left.\n")
        handle.write(f"- {counts['sod_conflicts']} separation-of-duties conflicts.\n")
        handle.write(f"- {counts['dormant_access']} grants unused for {dormant_days}+ days.\n")
    if show:
        for key, title in (("orphaned_access", "Orphaned Access"),
                           ("sod_conflicts", "SoD Conflicts")):
            columns, rows = results[key]
            print(f"\n{title}: first {min(show, len(rows))} of {len(rows)} rows")
            preview(columns, rows, show)
    connection.close()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data")
    parser.add_argument("--out", default="outputs")
    parser.add_argument("--db", default="outputs/review.db")
    parser.add_argument("--as-of", default=date.today().isoformat())
    parser.add_argument("--dormant-days", type=int, default=90)
    parser.add_argument("--preview", type=int, default=0, metavar="N",
                        help="print the first N rows of the orphaned access and SoD sheets")
    args = parser.parse_args()
    os.makedirs(os.path.dirname(os.path.abspath(args.db)), exist_ok=True)
    counts = build_pack(args.data, args.out, args.db, args.as_of, args.dormant_days,
                        show=args.preview)
    print(f"wrote {os.path.join(args.out, 'review_pack.xlsx')}")
    for key, value in counts.items():
        print(f"  {key}: {value} rows")


if __name__ == "__main__":
    main()
