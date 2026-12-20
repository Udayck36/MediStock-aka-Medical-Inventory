import csv
from pathlib import Path


def export_rows(file_path, headers, rows):
    """Export tabular report data to a UTF-8 CSV file."""
    target = Path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(list(headers))
        writer.writerows(rows)
    return str(target)
