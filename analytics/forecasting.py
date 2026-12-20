import math
from datetime import date, timedelta

import numpy as np

from database.sqlite_manager import fetch_all
from services.inventory_service import InventoryService
from services.sales_service import SalesService


class SalesForecastEngine:
    """Machine-learning sales revenue and medicine demand forecaster (Ridge + seasonality)."""

    def __init__(self, sales_service=None, inventory_service=None):
        self.sales_service = sales_service or SalesService()
        self.inventory_service = inventory_service or InventoryService()

    @staticmethod
    def _design_matrix(day_indices, weekdays):
        """Build trend + weekly Fourier seasonal harmonics feature matrix."""
        n = len(day_indices)
        t = np.asarray(day_indices, dtype=float)
        scale = max(float(np.max(t)) if n else 1.0, 1.0)
        t_norm = t / scale
        angle = 2.0 * math.pi * (np.asarray(weekdays, dtype=float) / 7.0)
        return np.column_stack([
            np.ones(n, dtype=float),
            t_norm,
            np.sin(angle),
            np.cos(angle),
            np.sin(2.0 * angle),
            np.cos(2.0 * angle),
        ])

    def forecast_revenue(self, days_ahead=14, lookback_days=60):
        """Forecast daily sales revenue using Ridge-regularized seasonal regression + EMA."""
        days_ahead = max(1, min(90, int(days_ahead)))
        today = date.today()
        sales = self.sales_service.get_all_sales()

        daily_rev = {}
        for sale in sales:
            try:
                day = date.fromisoformat(str(sale["sale_date"])[:10])
            except ValueError:
                continue
            daily_rev[day] = daily_rev.get(day, 0.0) + float(sale["total_amount"])

        if daily_rev:
            earliest = min(daily_rev.keys())
            start_day = max(earliest, today - timedelta(days=lookback_days - 1))
        else:
            start_day = today - timedelta(days=13)

        span_days = max((today - start_day).days + 1, 7)
        start_day = today - timedelta(days=span_days - 1)
        history_dates = [start_day + timedelta(days=i) for i in range(span_days)]
        y = np.array([daily_rev.get(d, 0.0) for d in history_dates], dtype=float)

        day_indices = list(range(span_days))
        weekdays = [d.weekday() for d in history_dates]
        X = self._design_matrix(day_indices, weekdays)

        # Ridge regression: (X^T X + lambda * I) w = X^T y (do not penalize intercept)
        reg = np.eye(X.shape[1], dtype=float) * 1.5
        reg[0, 0] = 0.0
        weights = np.linalg.solve(X.T @ X + reg, X.T @ y)

        fitted = np.maximum(0.0, X @ weights)
        residuals = y - fitted
        rmse = float(np.sqrt(np.mean(residuals ** 2))) if len(residuals) else 0.0
        ss_tot = float(np.sum((y - np.mean(y)) ** 2))
        ss_res = float(np.sum(residuals ** 2))
        r2_score = max(0.0, 1.0 - (ss_res / ss_tot)) if ss_tot > 1e-6 else 0.0

        # Blend recent 7-day EMA anchor with ML projection to avoid cold-start drift
        alpha = 0.28
        ema = float(y[0])
        for val in y[1:]:
            ema = alpha * float(val) + (1.0 - alpha) * ema

        future_dates = [today + timedelta(days=i + 1) for i in range(days_ahead)]
        future_indices = [span_days + i for i in range(days_ahead)]
        future_weekdays = [d.weekday() for d in future_dates]
        X_future = self._design_matrix(future_indices, future_weekdays)
        raw_preds = np.maximum(0.0, X_future @ weights)

        forecast_points = []
        for idx, (f_date, pred) in enumerate(zip(future_dates, raw_preds)):
            blend_w = min(0.85, 0.45 + idx * 0.03)
            yhat = max(0.0, blend_w * float(pred) + (1.0 - blend_w) * ema)
            band = 1.645 * rmse * math.sqrt(1.0 + idx * 0.06)
            forecast_points.append({
                "date": f_date.isoformat(),
                "label": f_date.strftime("%b %d"),
                "predicted": round(yhat, 2),
                "lower": round(max(0.0, yhat - band), 2),
                "upper": round(yhat + band, 2),
            })

        history_points = [
            {
                "date": d.isoformat(),
                "label": d.strftime("%b %d"),
                "actual": round(float(val), 2),
                "fitted": round(float(fit), 2),
            }
            for d, val, fit in zip(history_dates[-14:], y[-14:], fitted[-14:])
        ]

        projected_total = sum(p["predicted"] for p in forecast_points)
        avg_daily = projected_total / max(len(forecast_points), 1)
        slope = float(weights[1])
        if slope > 2.0:
            trend = "Growing"
        elif slope < -2.0:
            trend = "Declining"
        else:
            trend = "Steady"

        return {
            "model_name": "Ridge Seasonal Regression + EMA",
            "days_ahead": days_ahead,
            "history": history_points,
            "forecast": forecast_points,
            "projected_total": round(projected_total, 2),
            "daily_avg_forecast": round(avg_daily, 2),
            "rmse": round(rmse, 2),
            "r2_score": round(r2_score, 3),
            "trend": trend,
            "data_points": int(np.count_nonzero(y)),
        }

    def forecast_medicine_demand(self, days_ahead=14, lookback_days=30):
        """Forecast per-medicine unit demand and stockout horizon using weighted velocity."""
        days_ahead = max(1, int(days_ahead))
        today = date.today()
        cutoff = (today - timedelta(days=lookback_days)).isoformat()

        rows = fetch_all(
            """
            SELECT
                b.medicine_id,
                date(s.sale_date) AS sale_day,
                SUM(si.quantity) AS units_sold
            FROM sale_items si
            JOIN sales s ON si.sale_id = s.sale_id
            JOIN batches b ON si.batch_id = b.batch_id
            WHERE date(s.sale_date) >= date(?)
            GROUP BY b.medicine_id, date(s.sale_date)
            """,
            (cutoff,),
        )

        by_medicine = {}
        for row in rows:
            try:
                sale_day = date.fromisoformat(str(row["sale_day"]))
            except ValueError:
                continue
            age = max(0, (today - sale_day).days)
            # Exponential recency weight (half-life ~10 days)
            weight = math.exp(-0.07 * age)
            by_medicine.setdefault(row["medicine_id"], []).append(
                (float(row["units_sold"]), weight)
            )

        inventory = self.inventory_service.get_all_inventory()
        results = []
        for item in inventory:
            med_id = item["medicine_id"]
            available = int(item["available_stock"])
            minimum = int(item["minimum_stock"])
            samples = by_medicine.get(med_id, [])

            if samples:
                total_units = sum(u for u, _ in samples)
                weighted_units = sum(u * w for u, w in samples)
                weight_sum = sum(w for _, w in samples)
                # Active-day velocity regularized over observation window
                active_rate = weighted_units / max(weight_sum, 1e-6)
                window_rate = total_units / float(lookback_days)
                daily_velocity = max(0.0, 0.55 * window_rate + 0.45 * active_rate * (len(samples) / float(lookback_days)))
                daily_velocity = max(daily_velocity, total_units / float(lookback_days))
            else:
                daily_velocity = 0.0

            predicted_demand = round(daily_velocity * days_ahead, 1)
            if daily_velocity > 0.001:
                days_left = round(available / daily_velocity, 1)
            else:
                days_left = 999.0 if available > 0 else 0.0

            target_stock = max(minimum, math.ceil(daily_velocity * days_ahead))
            recommended_order = max(0, target_stock - available)

            if available <= 0 or days_left <= 7:
                risk = "Critical"
            elif available <= minimum or days_left <= days_ahead:
                risk = "Warning"
            else:
                risk = "Healthy"

            results.append({
                "medicine_id": med_id,
                "medicine_name": item["medicine_name"],
                "available_stock": available,
                "minimum_stock": minimum,
                "daily_velocity": round(daily_velocity, 2),
                "predicted_demand": predicted_demand,
                "days_until_stockout": days_left,
                "recommended_order": recommended_order,
                "risk": risk,
            })

        results.sort(key=lambda r: (r["days_until_stockout"], -r["predicted_demand"]))
        return results
