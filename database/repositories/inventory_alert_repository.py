<<<<<<< Updated upstream

# MediStock - Inventory Alert Repository

from database.sqlite_manager import execute_query, fetch_one, fetch_all


class InventoryAlertRepository:
    """Handles SQLite operations for inventory alerts."""

    ALLOWED_ALERT_TYPES = {
        "low_stock",
        "critical_stock",
        "expired",
        "near_expiry",
        "out_of_stock",
    }

    def add_alert(
        self,
        medicine_id,
        alert_type,
        message,
        batch_id=None,
    ):
        """Create an inventory alert and return its generated ID."""

        if alert_type not in self.ALLOWED_ALERT_TYPES:
            raise ValueError("Invalid inventory alert type.")

        if not isinstance(message, str) or not message.strip():
            raise ValueError("Alert message is required.")

        cursor = execute_query(
            """
            INSERT INTO inventory_alerts (
                medicine_id,
                batch_id,
                alert_type,
                message
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                medicine_id,
                batch_id,
                alert_type,
                message.strip(),
            ),
        )

        return cursor.lastrowid

    def get_alert_by_id(self, alert_id):
        """Retrieve an alert using its ID."""

        return fetch_one(
            """
            SELECT *
            FROM inventory_alerts
            WHERE alert_id = ?
            """,
            (alert_id,),
        )

    def get_all_alerts(self, include_inactive=False):
        """Retrieve inventory alerts."""

        if include_inactive:
            return fetch_all(
                """
                SELECT *
                FROM inventory_alerts
                ORDER BY created_at DESC, alert_id DESC
                """
            )

        return fetch_all(
            """
            SELECT *
            FROM inventory_alerts
            WHERE is_active = 1
            ORDER BY created_at DESC, alert_id DESC
            """
        )

    def get_alerts_by_medicine(
        self,
        medicine_id,
        include_inactive=False,
    ):
        """Retrieve alerts belonging to a medicine."""

        if include_inactive:
            return fetch_all(
                """
                SELECT *
                FROM inventory_alerts
                WHERE medicine_id = ?
                ORDER BY created_at DESC
                """,
                (medicine_id,),
            )

        return fetch_all(
            """
            SELECT *
            FROM inventory_alerts
            WHERE medicine_id = ?
              AND is_active = 1
            ORDER BY created_at DESC
            """,
            (medicine_id,),
        )

    def get_alerts_by_type(self, alert_type):
        """Retrieve active alerts of a particular type."""

        if alert_type not in self.ALLOWED_ALERT_TYPES:
            raise ValueError("Invalid inventory alert type.")

        return fetch_all(
            """
            SELECT *
            FROM inventory_alerts
            WHERE alert_type = ?
              AND is_active = 1
            ORDER BY created_at DESC
            """,
            (alert_type,),
        )

    def deactivate_alert(self, alert_id):
        """Deactivate an alert without deleting its history."""

        cursor = execute_query(
            """
            UPDATE inventory_alerts
            SET is_active = 0
            WHERE alert_id = ?
            """,
            (alert_id,),
        )

        return cursor.rowcount
=======

# MediStock - Inventory Alert Repository

from database.sqlite_manager import execute_query, fetch_one, fetch_all


class InventoryAlertRepository:
    """Handles SQLite operations for inventory alerts."""

    ALLOWED_ALERT_TYPES = {
        "low_stock",
        "critical_stock",
        "expired",
        "near_expiry",
        "out_of_stock",
    }

    def add_alert(
        self,
        medicine_id,
        alert_type,
        message,
        batch_id=None,
    ):
        """Create an inventory alert and return its generated ID."""

        if alert_type not in self.ALLOWED_ALERT_TYPES:
            raise ValueError("Invalid inventory alert type.")

        if not isinstance(message, str) or not message.strip():
            raise ValueError("Alert message is required.")

        cursor = execute_query(
            """
            INSERT INTO inventory_alerts (
                medicine_id,
                batch_id,
                alert_type,
                message
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                medicine_id,
                batch_id,
                alert_type,
                message.strip(),
            ),
        )

        return cursor.lastrowid

    def get_alert_by_id(self, alert_id):
        """Retrieve an alert using its ID."""

        return fetch_one(
            """
            SELECT *
            FROM inventory_alerts
            WHERE alert_id = ?
            """,
            (alert_id,),
        )

    def get_all_alerts(self, include_inactive=False):
        """Retrieve inventory alerts."""

        if include_inactive:
            return fetch_all(
                """
                SELECT *
                FROM inventory_alerts
                ORDER BY created_at DESC, alert_id DESC
                """
            )

        return fetch_all(
            """
            SELECT *
            FROM inventory_alerts
            WHERE is_active = 1
            ORDER BY created_at DESC, alert_id DESC
            """
        )

    def get_alerts_by_medicine(
        self,
        medicine_id,
        include_inactive=False,
    ):
        """Retrieve alerts belonging to a medicine."""

        if include_inactive:
            return fetch_all(
                """
                SELECT *
                FROM inventory_alerts
                WHERE medicine_id = ?
                ORDER BY created_at DESC
                """,
                (medicine_id,),
            )

        return fetch_all(
            """
            SELECT *
            FROM inventory_alerts
            WHERE medicine_id = ?
              AND is_active = 1
            ORDER BY created_at DESC
            """,
            (medicine_id,),
        )

    def get_alerts_by_type(self, alert_type):
        """Retrieve active alerts of a particular type."""

        if alert_type not in self.ALLOWED_ALERT_TYPES:
            raise ValueError("Invalid inventory alert type.")

        return fetch_all(
            """
            SELECT *
            FROM inventory_alerts
            WHERE alert_type = ?
              AND is_active = 1
            ORDER BY created_at DESC
            """,
            (alert_type,),
        )

    def deactivate_alert(self, alert_id):
        """Deactivate an alert without deleting its history."""

        cursor = execute_query(
            """
            UPDATE inventory_alerts
            SET is_active = 0
            WHERE alert_id = ?
            """,
            (alert_id,),
        )

        return cursor.rowcount
>>>>>>> Stashed changes
