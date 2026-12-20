"""Fast-moving, moderate-moving & slow-moving medicines analytics engine.

Strictly read-only over actual SQLite sales, sale_items, batches, and medicines.
Never fabricates sales records, modifies stock quantities, triggers purchases,
or provides medical advice.
"""

from datetime import date, timedelta

from config.settings import load_settings
from database.sqlite_manager import fetch_all

STATUS_FAST = "Fast-Moving"
STATUS_MODERATE = "Moderate-Moving"
STATUS_SLOW = "Slow-Moving"
STATUS_NO_SALES = "No Sales Data"

SUGGEST_REPLENISH = "Replenishment Recommended"
SUGGEST_SUFFICIENT = "Stock Sufficient"
SUGGEST_INSUFFICIENT = "Sales Data Insufficient"
SUGGEST_NO_STOCK = "No Current Stock"

DATE_PRESETS = {
    "7d": 7,
    "30d": 30,
    "90d": 90,
    "180d": 180,
}

DEFAULT_FAST_THRESHOLD = 2.0
DEFAULT_MODERATE_THRESHOLD = 0.5
DEFAULT_REPLENISH_DAYS = 14


def resolve_date_range(preset="30d", start_date=None, end_date=None, today=None):
    """Resolve a preset key or explicit custom dates into validated ISO strings."""
    ref_today = today or date.today()
    if preset == "custom" or (start_date is not None and end_date is not None):
        if not start_date or not end_date:
            raise ValueError("Both start date and end date are required for a custom range.")
        try:
            start_dt = start_date if isinstance(start_date, date) else date.fromisoformat(str(start_date).strip()[:10])
            end_dt = end_date if isinstance(end_date, date) else date.fromisoformat(str(end_date).strip()[:10])
        except ValueError as exc:
            raise ValueError("Invalid date format. Use YYYY-MM-DD.") from exc
        if start_dt > end_dt:
            raise ValueError("Start date cannot be after end date.")
        return start_dt, end_dt

    days = DATE_PRESETS.get(str(preset or "30d"), 30)
    end_dt = ref_today
    start_dt = end_dt - timedelta(days=days - 1)
    return start_dt, end_dt


def _load_thresholds(fast_threshold=None, moderate_threshold=None, replenish_days=None):
    settings = load_settings()
    try:
        fast = float(
            fast_threshold
            if fast_threshold is not None
            else settings.get("movement_fast_threshold", DEFAULT_FAST_THRESHOLD)
        )
    except (TypeError, ValueError):
        fast = DEFAULT_FAST_THRESHOLD
    try:
        moderate = float(
            moderate_threshold
            if moderate_threshold is not None
            else settings.get("movement_moderate_threshold", DEFAULT_MODERATE_THRESHOLD)
        )
    except (TypeError, ValueError):
        moderate = DEFAULT_MODERATE_THRESHOLD
    try:
        rep_days = int(
            replenish_days
            if replenish_days is not None
            else settings.get("movement_replenish_days", DEFAULT_REPLENISH_DAYS)
        )
    except (TypeError, ValueError):
        rep_days = DEFAULT_REPLENISH_DAYS

    if fast < 0 or moderate < 0:
        raise ValueError("Classification thresholds cannot be negative.")
    if fast <= moderate:
        raise ValueError("Fast-moving threshold must be greater than moderate-moving threshold.")
    if rep_days < 1:
        raise ValueError("Replenishment coverage threshold must be at least 1 day.")
    return fast, moderate, rep_days


def classify_movement(units_sold, avg_daily_sales, fast_threshold, moderate_threshold):
    """Classify a medicine's sales movement using configurable thresholds."""
    if int(units_sold) <= 0:
        return STATUS_NO_SALES
    if avg_daily_sales >= fast_threshold:
        return STATUS_FAST
    if avg_daily_sales >= moderate_threshold:
        return STATUS_MODERATE
    return STATUS_SLOW


def compute_stock_coverage_days(current_sellable_stock, avg_daily_sales):
    """Estimate days until sellable stock runs out (None when no sales velocity)."""
    stock = max(0, int(current_sellable_stock))
    velocity = float(avg_daily_sales)
    if velocity <= 0:
        return None
    if stock == 0:
        return 0.0
    return round(stock / velocity, 1)


def compute_replenishment_suggestion(
    current_sellable_stock,
    minimum_stock,
    movement_status,
    estimated_stock_days,
    replenish_days,
):
    """Return an advisory-only stock replenishment suggestion."""
    stock = max(0, int(current_sellable_stock))
    min_stock = max(0, int(minimum_stock or 0))
    if stock == 0:
        return SUGGEST_NO_STOCK
    if stock <= min_stock:
        return SUGGEST_REPLENISH
    if movement_status == STATUS_NO_SALES:
        return SUGGEST_INSUFFICIENT
    if estimated_stock_days is not None and estimated_stock_days <= replenish_days:
        return SUGGEST_REPLENISH
    return SUGGEST_SUFFICIENT


def _parse_iso_date(raw_value):
    if not raw_value:
        return None
    try:
        return date.fromisoformat(str(raw_value).strip()[:10])
    except ValueError:
        return None


def analyze_product_movement(
    preset="30d",
    start_date=None,
    end_date=None,
    fast_threshold=None,
    moderate_threshold=None,
    replenish_days=None,
    today=None,
):
    """Compute complete fast/moderate/slow product movement analytics from SQLite."""
    ref_today = today or date.today()
    start_dt, end_dt = resolve_date_range(preset=preset, start_date=start_date, end_date=end_date, today=ref_today)
    fast_t, mod_t, rep_days = _load_thresholds(
        fast_threshold=fast_threshold,
        moderate_threshold=moderate_threshold,
        replenish_days=replenish_days,
    )

    days_in_period = (end_dt - start_dt).days + 1
    prev_end_dt = start_dt - timedelta(days=1)
    prev_start_dt = prev_end_dt - timedelta(days=days_in_period - 1)
    start_iso = start_dt.isoformat()
    end_iso = end_dt.isoformat()
    prev_start_iso = prev_start_dt.isoformat()
    prev_end_iso = prev_end_dt.isoformat()
    today_iso = ref_today.isoformat()

    # 1. Active medicines and sellable/expired stock snapshots (excluding expired from sellable!)
    med_rows = fetch_all(
        """
        SELECT
            m.medicine_id,
            m.medicine_name,
            COALESCE(NULLIF(TRIM(m.category), ''), 'Uncategorized') AS category,
            m.minimum_stock,
            m.created_at,
            COALESCE(SUM(
                CASE
                    WHEN b.deleted_at IS NULL AND b.quantity > 0 AND date(b.expiry_date) >= date(?)
                    THEN b.quantity ELSE 0
                END
            ), 0) AS sellable_stock,
            COALESCE(SUM(
                CASE
                    WHEN b.deleted_at IS NULL AND b.quantity > 0 AND date(b.expiry_date) < date(?)
                    THEN b.quantity ELSE 0
                END
            ), 0) AS expired_stock,
            MIN(CASE WHEN b.deleted_at IS NULL THEN COALESCE(b.received_date, b.created_at) END) AS first_batch_date
        FROM medicines m
        LEFT JOIN batches b ON m.medicine_id = b.medicine_id
        WHERE m.is_active = 1 AND m.deleted_at IS NULL
        GROUP BY m.medicine_id
        ORDER BY m.medicine_name COLLATE NOCASE
        """,
        (today_iso, today_iso),
    )

    # 2. Actual sales aggregates in selected period
    cur_sales_rows = fetch_all(
        """
        SELECT
            b.medicine_id,
            COALESCE(SUM(si.quantity), 0) AS units_sold,
            COUNT(DISTINCT s.sale_id) AS transaction_count
        FROM sale_items si
        INNER JOIN sales s ON s.sale_id = si.sale_id
        INNER JOIN batches b ON b.batch_id = si.batch_id
        INNER JOIN medicines m ON m.medicine_id = b.medicine_id
        WHERE s.deleted_at IS NULL
          AND m.is_active = 1 AND m.deleted_at IS NULL
          AND date(s.sale_date) >= date(?)
          AND date(s.sale_date) <= date(?)
        GROUP BY b.medicine_id
        """,
        (start_iso, end_iso),
    )
    cur_sales = {
        int(r["medicine_id"]): (int(r["units_sold"]), int(r["transaction_count"]))
        for r in cur_sales_rows
    }

    # 3. Actual sales aggregates in preceding equal-length period for trend detection
    prev_sales_rows = fetch_all(
        """
        SELECT
            b.medicine_id,
            COALESCE(SUM(si.quantity), 0) AS units_sold
        FROM sale_items si
        INNER JOIN sales s ON s.sale_id = si.sale_id
        INNER JOIN batches b ON b.batch_id = si.batch_id
        INNER JOIN medicines m ON m.medicine_id = b.medicine_id
        WHERE s.deleted_at IS NULL
          AND m.is_active = 1 AND m.deleted_at IS NULL
          AND date(s.sale_date) >= date(?)
          AND date(s.sale_date) <= date(?)
        GROUP BY b.medicine_id
        """,
        (prev_start_iso, prev_end_iso),
    )
    prev_sales = {int(r["medicine_id"]): int(r["units_sold"]) for r in prev_sales_rows}

    # 4. Daily per-medicine sales for sales quantity & movement trends
    daily_rows = fetch_all(
        """
        SELECT
            date(s.sale_date) AS sale_day,
            b.medicine_id,
            COALESCE(SUM(si.quantity), 0) AS units_sold
        FROM sale_items si
        INNER JOIN sales s ON s.sale_id = si.sale_id
        INNER JOIN batches b ON b.batch_id = si.batch_id
        INNER JOIN medicines m ON m.medicine_id = b.medicine_id
        WHERE s.deleted_at IS NULL
          AND m.is_active = 1 AND m.deleted_at IS NULL
          AND date(s.sale_date) >= date(?)
          AND date(s.sale_date) <= date(?)
        GROUP BY date(s.sale_date), b.medicine_id
        ORDER BY sale_day ASC
        """,
        (start_iso, end_iso),
    )

    items = []
    status_by_med = {}
    counts = {
        STATUS_FAST: 0,
        STATUS_MODERATE: 0,
        STATUS_SLOW: 0,
        STATUS_NO_SALES: 0,
    }
    total_units_sold = 0
    total_transactions_set_count = 0
    replenish_count = 0
    no_stock_count = 0

    for row in med_rows:
        med_id = int(row["medicine_id"])
        units_sold, tx_count = cur_sales.get(med_id, (0, 0))
        prev_units = prev_sales.get(med_id, 0)
        sellable_stock = int(row["sellable_stock"] or 0)
        expired_stock = int(row["expired_stock"] or 0)
        min_stock = int(row["minimum_stock"] or 0)

        # Availability window context
        created_dt = _parse_iso_date(row["created_at"])
        first_batch_dt = _parse_iso_date(row["first_batch_date"])
        candidates = [d for d in (created_dt, first_batch_dt) if d is not None]
        avail_start = min(candidates) if candidates else start_dt
        effective_start = max(start_dt, avail_start)
        if effective_start > end_dt:
            days_available = 1
        else:
            days_available = max(1, (end_dt - effective_start).days + 1)

        avg_daily_sales = round(units_sold / float(days_in_period), 4)
        avail_daily_sales = round(units_sold / float(days_available), 4)
        movement = classify_movement(units_sold, avg_daily_sales, fast_t, mod_t)
        coverage_days = compute_stock_coverage_days(sellable_stock, avg_daily_sales)
        suggestion = compute_replenishment_suggestion(
            sellable_stock, min_stock, movement, coverage_days, rep_days
        )

        trend_delta = units_sold - prev_units
        if prev_units == 0 and units_sold > 0:
            trend = "increasing"
            trend_pct = 100.0
        elif prev_units == 0 and units_sold == 0:
            trend = "stable"
            trend_pct = 0.0
        else:
            trend_pct = round((trend_delta / float(prev_units)) * 100.0, 1)
            if trend_delta > 0:
                trend = "increasing"
            elif trend_delta < 0:
                trend = "declining"
            else:
                trend = "stable"

        counts[movement] += 1
        status_by_med[med_id] = movement
        total_units_sold += units_sold
        total_transactions_set_count += tx_count
        if suggestion == SUGGEST_REPLENISH:
            replenish_count += 1
        elif suggestion == SUGGEST_NO_STOCK:
            no_stock_count += 1

        items.append({
            "medicine_id": med_id,
            "medicine_name": row["medicine_name"],
            "category": row["category"],
            "units_sold": units_sold,
            "transaction_count": tx_count,
            "current_stock": sellable_stock,
            "expired_stock": expired_stock,
            "minimum_stock": min_stock,
            "avg_daily_sales": round(avg_daily_sales, 2),
            "avg_daily_sales_raw": avg_daily_sales,
            "availability_adjusted_velocity": round(avail_daily_sales, 2),
            "days_available": days_available,
            "days_in_period": days_in_period,
            "movement_status": movement,
            "estimated_stock_days": coverage_days,
            "replenishment_status": suggestion,
            "previous_units_sold": prev_units,
            "trend_delta": trend_delta,
            "trend_pct": trend_pct,
            "trend": trend,
        })

    # Distinct transaction count across period for summary KPI
    tx_total_row = fetch_all(
        """
        SELECT COUNT(DISTINCT s.sale_id) AS tx_count
        FROM sales s
        INNER JOIN sale_items si ON si.sale_id = s.sale_id
        INNER JOIN batches b ON b.batch_id = si.batch_id
        INNER JOIN medicines m ON m.medicine_id = b.medicine_id
        WHERE s.deleted_at IS NULL
          AND m.is_active = 1 AND m.deleted_at IS NULL
          AND date(s.sale_date) >= date(?)
          AND date(s.sale_date) <= date(?)
        """,
        (start_iso, end_iso),
    )
    distinct_tx_count = int(tx_total_row[0]["tx_count"]) if tx_total_row else 0

    top_selling = sorted(
        (it for it in items if it["units_sold"] > 0),
        key=lambda x: (-x["units_sold"], -x["transaction_count"], x["medicine_name"].casefold()),
    )[:10]

    top_slow_moving = sorted(
        (it for it in items if it["movement_status"] == STATUS_SLOW),
        key=lambda x: (x["avg_daily_sales_raw"], -x["current_stock"], x["medicine_name"].casefold()),
    )[:10]

    increasing_medicines = sorted(
        (it for it in items if it["trend"] == "increasing"),
        key=lambda x: (-x["trend_delta"], -x["units_sold"], x["medicine_name"].casefold()),
    )

    declining_medicines = sorted(
        (it for it in items if it["trend"] == "declining"),
        key=lambda x: (x["trend_delta"], x["medicine_name"].casefold()),
    )

    stock_coverage_chart = sorted(
        (it for it in items if it["estimated_stock_days"] is not None),
        key=lambda x: (x["estimated_stock_days"], x["medicine_name"].casefold()),
    )[:10]

    # Build bucketed sales & movement trends (daily for <= 31 days, weekly for longer spans)
    daily_totals = {}
    daily_by_status = {}
    for dr in daily_rows:
        day_str = str(dr["sale_day"] or "")[:10]
        med_id = int(dr["medicine_id"])
        qty = int(dr["units_sold"] or 0)
        m_status = status_by_med.get(med_id, STATUS_NO_SALES)
        daily_totals[day_str] = daily_totals.get(day_str, 0) + qty
        bucket = daily_by_status.setdefault(day_str, {STATUS_FAST: 0, STATUS_MODERATE: 0, STATUS_SLOW: 0})
        if m_status in bucket:
            bucket[m_status] += qty

    bucket_days = 1 if days_in_period <= 31 else (7 if days_in_period <= 120 else 14)
    sales_trend = []
    movement_trend = []
    cursor_dt = start_dt
    while cursor_dt <= end_dt:
        span_end = min(end_dt, cursor_dt + timedelta(days=bucket_days - 1))
        total_u = 0
        f_u = m_u = s_u = 0
        walk = cursor_dt
        while walk <= span_end:
            key = walk.isoformat()
            total_u += daily_totals.get(key, 0)
            st_map = daily_by_status.get(key, {})
            f_u += st_map.get(STATUS_FAST, 0)
            m_u += st_map.get(STATUS_MODERATE, 0)
            s_u += st_map.get(STATUS_SLOW, 0)
            walk += timedelta(days=1)
        label = cursor_dt.strftime("%b %d")
        sales_trend.append({"date": cursor_dt.isoformat(), "label": label, "units": total_u})
        movement_trend.append({
            "date": cursor_dt.isoformat(),
            "label": label,
            "fast": f_u,
            "moderate": m_u,
            "slow": s_u,
        })
        cursor_dt = span_end + timedelta(days=1)

    return {
        "summary": {
            "total_medicines": len(items),
            "fast_count": counts[STATUS_FAST],
            "moderate_count": counts[STATUS_MODERATE],
            "slow_count": counts[STATUS_SLOW],
            "no_sales_count": counts[STATUS_NO_SALES],
            "total_units_sold": total_units_sold,
            "total_transactions": distinct_tx_count,
            "replenish_recommended_count": replenish_count,
            "no_stock_count": no_stock_count,
        },
        "items": items,
        "top_selling": top_selling,
        "top_slow_moving": top_slow_moving,
        "increasing_medicines": increasing_medicines,
        "declining_medicines": declining_medicines,
        "sales_trend": sales_trend,
        "movement_trend": movement_trend,
        "stock_coverage_items": stock_coverage_chart,
        "thresholds": {
            "fast_threshold": fast_t,
            "moderate_threshold": mod_t,
            "replenish_days": rep_days,
            "start_date": start_iso,
            "end_date": end_iso,
            "prev_start_date": prev_start_iso,
            "prev_end_date": prev_end_iso,
            "days_in_period": days_in_period,
        },
    }
