from datetime import date

from config.constants import EXPIRY_WARNING_DAYS
from config.settings import load_settings
from database.repositories.batch_repository import BatchRepository
from database.sqlite_manager import fetch_all
from services.credit_service import CreditService
from services.inventory_service import InventoryService
from services.sales_service import SalesService


def compute_financial_analytics(
    sales_service=None,
    inventory_service=None,
    credit_service=None,
    batch_repository=None,
):
    """Calculate detailed financial, margin, valuation, expiry-loss, and credit metrics."""
    sales_service = sales_service or SalesService()
    inventory_service = inventory_service or InventoryService()
    credit_service = credit_service or CreditService()
    batch_repository = batch_repository or BatchRepository()
    try:
        expiry_days = max(0, int(load_settings().get("expiry_warning_days", EXPIRY_WARNING_DAYS)))
    except (TypeError, ValueError):
        expiry_days = EXPIRY_WARNING_DAYS

    sales = sales_service.get_all_sales()
    revenue = sum(float(s["total_amount"]) for s in sales)
    cogs = sum(float(s["total_cost"]) for s in sales)
    gross_profit = sum(float(s["total_profit"]) for s in sales)
    net_margin_pct = (gross_profit / revenue * 100.0) if revenue else 0.0
    avg_order_value = (revenue / len(sales)) if sales else 0.0

    cash_revenue = sum(float(s["total_amount"]) for s in sales if s["payment_type"] == "cash")
    credit_revenue = sum(float(s["total_amount"]) for s in sales if s["payment_type"] == "credit")
    cash_share_pct = (cash_revenue / revenue * 100.0) if revenue else 0.0

    batches = batch_repository.get_all_batches()
    today_iso = date.today().isoformat()
    expiring_cutoff = date.fromordinal(date.today().toordinal() + expiry_days).isoformat()

    cost_valuation = 0.0
    retail_valuation = 0.0
    expired_risk_value = 0.0
    expiring_risk_value = 0.0
    for batch in batches:
        qty = int(batch["quantity"])
        if qty <= 0:
            continue
        purchase = float(batch["purchase_price"])
        selling = float(batch["selling_price"])
        exp = str(batch["expiry_date"])[:10]
        if exp < today_iso:
            expired_risk_value += qty * purchase
        else:
            cost_valuation += qty * purchase
            retail_valuation += qty * selling
            if exp <= expiring_cutoff:
                expiring_risk_value += qty * purchase

    unrealized_markup = max(0.0, retail_valuation - cost_valuation)

    credit_summary = credit_service.get_credit_summary()
    total_credit = float(credit_summary["total_credit"])
    total_paid = float(credit_summary["total_paid"])
    total_pending = float(credit_summary["total_pending"])
    collection_rate_pct = (total_paid / total_credit * 100.0) if total_credit else 100.0
    overdue_credits = credit_service.get_overdue_credits()
    overdue_amount = sum(float(c["pending_amount"]) for c in overdue_credits)

    top_rows = fetch_all(
        """
        SELECT
            si.medicine_name_snapshot AS medicine_name,
            SUM(si.quantity) AS units_sold,
            SUM(si.line_total) AS revenue,
            SUM(si.unit_cost_price * si.quantity) AS cost,
            SUM(si.line_total - (si.unit_cost_price * si.quantity)) AS profit
        FROM sale_items si
        GROUP BY si.medicine_name_snapshot
        ORDER BY profit DESC, revenue DESC
        LIMIT 8
        """
    )
    top_medicines = [
        {
            "medicine_name": row["medicine_name"],
            "units_sold": int(row["units_sold"]),
            "revenue": round(float(row["revenue"]), 2),
            "cost": round(float(row["cost"]), 2),
            "profit": round(float(row["profit"]), 2),
            "margin_pct": round(
                (float(row["profit"]) / float(row["revenue"]) * 100.0)
                if float(row["revenue"]) else 0.0,
                1,
            ),
        }
        for row in top_rows
    ]

    return {
        "sale_count": len(sales),
        "revenue": round(revenue, 2),
        "cogs": round(cogs, 2),
        "gross_profit": round(gross_profit, 2),
        "net_margin_pct": round(net_margin_pct, 1),
        "avg_order_value": round(avg_order_value, 2),
        "cash_revenue": round(cash_revenue, 2),
        "credit_revenue": round(credit_revenue, 2),
        "cash_share_pct": round(cash_share_pct, 1),
        "cost_valuation": round(cost_valuation, 2),
        "retail_valuation": round(retail_valuation, 2),
        "unrealized_markup": round(unrealized_markup, 2),
        "expired_risk_value": round(expired_risk_value, 2),
        "expiring_risk_value": round(expiring_risk_value, 2),
        "total_credit": round(total_credit, 2),
        "total_paid": round(total_paid, 2),
        "total_pending": round(total_pending, 2),
        "collection_rate_pct": round(collection_rate_pct, 1),
        "overdue_count": len(overdue_credits),
        "overdue_amount": round(overdue_amount, 2),
        "top_medicines": top_medicines,
    }
