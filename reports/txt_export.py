from datetime import datetime
from pathlib import Path


def export_text(file_path, title, headers, rows, summary=None):
    """Export a formatted plain-text report table."""
    target = Path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    headers_list = [str(h) for h in headers]
    str_rows = [[str(cell if cell is not None else "—") for cell in row] for row in rows]

    widths = [len(h) for h in headers_list]
    for row in str_rows:
        for idx, cell in enumerate(row):
            if idx < len(widths):
                widths[idx] = max(widths[idx], len(cell))

    def _fmt_row(values):
        return " | ".join(val.ljust(widths[idx]) for idx, val in enumerate(values))

    separator = "-+-".join("-" * w for w in widths)
    lines = [
        str(title),
        "=" * max(len(str(title)), len(separator)),
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        _fmt_row(headers_list),
        separator,
    ]
    if str_rows:
        for row in str_rows:
            lines.append(_fmt_row(row))
    else:
        lines.append("No records matched the selected report scope.")

    if summary:
        lines.extend(["", summary])

    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(target)
