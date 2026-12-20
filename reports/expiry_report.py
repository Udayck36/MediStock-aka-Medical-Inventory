def build_expiry_report(expiry_service):
    """Build a printable list of expired and expiring batches."""
    rows = []
    for batch in expiry_service.get_expired_batches():
        rows.append((
            "Expired",
            batch["medicine_name"],
            batch["batch_number"],
            batch["expiry_date"],
            "Remove / review",
        ))
    for batch in expiry_service.get_expiring_batches():
        rows.append((
            "Expiring",
            batch["medicine_name"],
            batch["batch_number"],
            batch["expiry_date"],
            "Prioritise sale",
        ))
    return rows
