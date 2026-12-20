from datetime import date, timedelta

from analytics.forecasting import SalesForecastEngine
from database.repositories.batch_repository import BatchRepository
from database.repositories.medicine_repository import MedicineRepository
from database.repositories.supplier_repository import SupplierRepository
from database.sqlite_manager import transaction
from services.restock_service import RestockService


class SupplierService:
    """Automated supplier matching, purchase order generation, and receiving."""

    def __init__(self):
        self.supplier_repository = SupplierRepository()
        self.medicine_repository = MedicineRepository()
        self.batch_repository = BatchRepository()
        self.restock_service = RestockService()
        self.forecast_engine = SalesForecastEngine()

    def add_supplier(
        self,
        supplier_name,
        contact_person=None,
        phone=None,
        email=None,
        address=None,
        preferred_categories=None,
        lead_time_days=3,
    ):
        return self.supplier_repository.add_supplier(
            supplier_name=supplier_name,
            contact_person=contact_person,
            phone=phone,
            email=email,
            address=address,
            preferred_categories=preferred_categories,
            lead_time_days=lead_time_days,
        )

    def get_all_suppliers(self):
        return self.supplier_repository.get_all_suppliers()

    def get_all_purchase_orders(self):
        return self.supplier_repository.get_all_purchase_orders()

    def get_purchase_order_details(self, po_id):
        po = self.supplier_repository.get_purchase_order_by_id(po_id)
        if po is None:
            raise ValueError("Purchase order not found.")
        return {
            "order": dict(po),
            "items": [dict(i) for i in self.supplier_repository.get_purchase_order_items(po_id)],
        }

    def _pick_supplier_for_medicine(self, medicine, suppliers):
        category = (medicine["category"] or "").strip().lower()
        if category:
            for supplier in suppliers:
                prefs = (supplier["preferred_categories"] or "").lower()
                if category in [p.strip() for p in prefs.split(",") if p.strip()]:
                    return supplier
        return min(suppliers, key=lambda s: int(s["lead_time_days"]))

    def auto_generate_purchase_orders(self, forecast_days=14):
        """Generate draft POs automatically from low-stock signals and ML demand forecasts."""
        suppliers = self.supplier_repository.get_all_suppliers()
        if not suppliers:
            raise ValueError("Add at least one active supplier before auto-generating orders.")

        restock_items = {
            r["medicine_id"]: r for r in self.restock_service.get_restock_recommendations()
        }
        demand_items = {
            d["medicine_id"]: d for d in self.forecast_engine.forecast_medicine_demand(forecast_days)
        }
        medicines = {
            m["medicine_id"]: m for m in self.medicine_repository.get_all_medicines()
        }

        grouped = {}
        for med_id, medicine in medicines.items():
            restock = restock_items.get(med_id)
            demand = demand_items.get(med_id)
            qty_restock = int(restock["recommended_quantity"]) if restock else 0
            qty_ml = int(demand["recommended_order"]) if demand else 0
            order_qty = max(qty_restock, qty_ml)
            if order_qty <= 0:
                continue

            unit_cost = (
                float(restock["estimated_unit_cost"])
                if restock and restock["estimated_unit_cost"] is not None
                else 0.0
            )
            if unit_cost <= 0:
                batches = self.batch_repository.get_batches_by_medicine(med_id)
                if batches:
                    unit_cost = float(batches[-1]["purchase_price"])

            supplier = self._pick_supplier_for_medicine(medicine, suppliers)
            grouped.setdefault(supplier["supplier_id"], []).append({
                "medicine_id": med_id,
                "quantity": order_qty,
                "unit_cost": unit_cost,
            })

        if not grouped:
            return []

        created_pos = []
        with transaction():
            for supplier_id, items in grouped.items():
                supplier = self.supplier_repository.get_supplier_by_id(supplier_id)
                expected = (
                    date.today() + timedelta(days=int(supplier["lead_time_days"]))
                ).isoformat()
                total_cost = sum(i["quantity"] * i["unit_cost"] for i in items)
                po_id = self.supplier_repository.create_purchase_order(
                    supplier_id=supplier_id,
                    total_cost=round(total_cost, 2),
                    expected_date=expected,
                    notes="Auto-generated from stock & ML forecast thresholds",
                    status="draft",
                )
                for item in items:
                    self.supplier_repository.add_purchase_order_item(
                        po_id,
                        item["medicine_id"],
                        item["quantity"],
                        item["unit_cost"],
                    )
                created_pos.append(po_id)
        return created_pos

    def mark_ordered(self, po_id):
        po = self.supplier_repository.get_purchase_order_by_id(po_id)
        if po is None:
            raise ValueError("Purchase order not found.")
        if po["status"] == "received":
            raise ValueError("Purchase order has already been received.")
        self.supplier_repository.update_purchase_order_status(po_id, "ordered")

    def receive_purchase_order(self, po_id, expiry_date=None):
        """Receive a purchase order and automatically restock medicine batches in SQLite."""
        po = self.supplier_repository.get_purchase_order_by_id(po_id)
        if po is None:
            raise ValueError("Purchase order not found.")
        if po["status"] == "received":
            raise ValueError("Purchase order has already been received.")
        if po["status"] == "cancelled":
            raise ValueError("Cancelled purchase orders cannot be received.")

        items = self.supplier_repository.get_purchase_order_items(po_id)
        if not items:
            raise ValueError("Purchase order has no items.")

        target_expiry = expiry_date or (date.today() + timedelta(days=365)).isoformat()
        today_iso = date.today().isoformat()

        with transaction():
            for item in items:
                med_id = item["medicine_id"]
                unit_cost = float(item["unit_cost"])
                existing_batches = self.batch_repository.get_batches_by_medicine(med_id)
                if existing_batches and float(existing_batches[-1]["selling_price"]) >= unit_cost:
                    selling_price = float(existing_batches[-1]["selling_price"])
                else:
                    selling_price = round(unit_cost * 1.25, 2)
                batch_number = f"PO-{po_id:04d}-M{med_id}"
                self.batch_repository.add_batch(
                    medicine_id=med_id,
                    batch_number=batch_number,
                    expiry_date=target_expiry,
                    purchase_price=unit_cost,
                    selling_price=selling_price,
                    quantity=int(item["quantity"]),
                    received_date=today_iso,
                    movement_type="purchase",
                )
            self.supplier_repository.update_purchase_order_status(
                po_id,
                "received",
                received_at=today_iso,
            )
        return len(items)
