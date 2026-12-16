import csv


def export_rows(file_path, headers, rows):
    """Export tabular report data to a UTF-8 CSV file."""
    with open(file_path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(headers)
        writer.writerows(rows)
    return file_path
