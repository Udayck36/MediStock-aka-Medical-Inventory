
import pytest

from firebase.repositories.credit_repository import CreditRepository


@pytest.fixture
def firestore():
    class FakeFirestore:
        def __init__(self):
            self.documents = {
                "credits": {},
                "credit_payments": {},
                "sales": {},
            }

        def begin_transaction(self):
            return {"state": "active", "writes": []}

        def get_document(self, collection, document_id):
            return self.documents[collection].get(document_id)

        def list_documents(self, collection, page_size=100):
            return list(self.documents[collection].values())

        def get_document_in_transaction(
            self, context, collection, document_id
        ):
            assert context["state"] == "active"
            assert not context["writes"]
            return self.documents[collection].get(document_id)

        def create_document_in_transaction(
            self, context, collection, document_id, data
        ):
            assert context["state"] == "active"
            context["writes"].append(
                ("create", collection, document_id, data.copy())
            )
            return True

        def update_document_in_transaction(
            self, context, collection, document_id, data
        ):
            assert context["state"] == "active"
            context["writes"].append(
                ("update", collection, document_id, data.copy())
            )
            return True

        def commit_transaction(self, context):
            assert context["state"] == "active"

            for operation, collection, document_id, data in context["writes"]:
                if operation == "create":
                    if document_id in self.documents[collection]:
                        raise ValueError("Document already exists.")
                    self.documents[collection][document_id] = data.copy()

                elif operation == "update":
                    if document_id not in self.documents[collection]:
                        raise ValueError("Document does not exist.")
                    self.documents[collection][document_id].update(data)

            context["writes"].clear()
            context["state"] = "committed"
            return True

        def rollback_transaction(self, context):
            if context["state"] == "active":
                context["writes"].clear()
                context["state"] = "rolled_back"
            return True

    return FakeFirestore()


@pytest.fixture
def repository(firestore):
    return CreditRepository(firestore), firestore


def test_get_credit_by_id(repository):
    repo, firestore = repository
    firestore.documents["credits"]["credit-1"] = {
        "id": "credit-1",
        "customer_id": "customer-1",
        "status": "pending",
    }

    result = repo.get_credit_by_id("credit-1")
    assert result["id"] == "credit-1"


def test_get_all_credits_newest_first(repository):
    repo, firestore = repository
    firestore.documents["credits"] = {
        "credit-1": {"id": "credit-1", "created_at": "2026-01-01"},
        "credit-2": {"id": "credit-2", "created_at": "2026-02-01"},
    }

    result = repo.get_all_credits()
    assert result[0]["id"] == "credit-2"
    assert result[1]["id"] == "credit-1"


def test_get_credits_by_customer(repository):
    repo, firestore = repository
    firestore.documents["credits"] = {
        "credit-1": {
            "id": "credit-1",
            "customer_id": "customer-1",
            "created_at": "2026-01-01",
        },
        "credit-2": {
            "id": "credit-2",
            "customer_id": "customer-2",
            "created_at": "2026-02-01",
        },
    }

    result = repo.get_credits_by_customer("customer-1")
    assert len(result) == 1
    assert result[0]["id"] == "credit-1"


def test_get_pending_credits(repository):
    repo, firestore = repository
    firestore.documents["credits"] = {
        "credit-1": {
            "id": "credit-1",
            "status": "pending",
            "due_date": "2026-12-15",
        },
        "credit-2": {
            "id": "credit-2",
            "status": "partial",
            "due_date": "2026-12-10",
        },
        "credit-3": {
            "id": "credit-3",
            "status": "paid",
            "due_date": "2026-12-01",
        },
    }

    result = repo.get_pending_credits()
    assert len(result) == 2
    assert result[0]["id"] == "credit-2"


def test_get_credit_payments(repository):
    repo, firestore = repository
    firestore.documents["credit_payments"] = {
        "payment-1": {
            "id": "payment-1",
            "credit_id": "credit-1",
            "payment_date": "2026-01-01",
        },
        "payment-2": {
            "id": "payment-2",
            "credit_id": "credit-1",
            "payment_date": "2026-02-01",
        },
        "payment-3": {
            "id": "payment-3",
            "credit_id": "credit-2",
            "payment_date": "2026-03-01",
        },
    }

    result = repo.get_credit_payments("credit-1")
    assert len(result) == 2
    assert result[0]["id"] == "payment-2"


def test_add_credit_creates_credit_record(repository):
    repo, firestore = repository
    firestore.documents["sales"]["sale-1"] = {
        "id": "sale-1",
        "customer_id": "customer-1",
        "payment_type": "credit",
        "total_amount": 500,
    }

    result = repo.add_credit(
        sale_id="sale-1",
        customer_id="customer-1",
        total_amount=500,
        due_date="2026-12-20",
    )

    assert result["id"] == "sale-1"
    assert result["sale_id"] == "sale-1"
    assert result["customer_id"] == "customer-1"
    assert result["total_amount"] == 500
    assert result["paid_amount"] == 0
    assert result["pending_amount"] == 500
    assert result["status"] == "pending"
    assert firestore.documents["credits"]["sale-1"] == result


def test_add_credit_rejects_missing_sale(repository):
    repo, _ = repository
    with pytest.raises(ValueError, match="sale does not exist"):
        repo.add_credit("missing-sale", "customer-1", 500)


def test_add_credit_rejects_non_credit_sale(repository):
    repo, firestore = repository
    firestore.documents["sales"]["sale-1"] = {
        "id": "sale-1",
        "customer_id": "customer-1",
        "payment_type": "cash",
        "total_amount": 500,
    }

    with pytest.raises(ValueError, match="credit sale"):
        repo.add_credit("sale-1", "customer-1", 500)


def test_add_credit_rejects_customer_mismatch(repository):
    repo, firestore = repository
    firestore.documents["sales"]["sale-1"] = {
        "id": "sale-1",
        "customer_id": "customer-1",
        "payment_type": "credit",
        "total_amount": 500,
    }

    with pytest.raises(ValueError, match="does not match"):
        repo.add_credit("sale-1", "customer-2", 500)


def test_add_credit_rejects_amount_mismatch(repository):
    repo, firestore = repository
    firestore.documents["sales"]["sale-1"] = {
        "id": "sale-1",
        "customer_id": "customer-1",
        "payment_type": "credit",
        "total_amount": 500,
    }

    with pytest.raises(ValueError, match="does not match"):
        repo.add_credit("sale-1", "customer-1", 400)


def test_add_credit_payment_updates_partial_balance(repository):
    repo, firestore = repository
    firestore.documents["credits"]["credit-1"] = {
        "id": "credit-1",
        "sale_id": "sale-1",
        "customer_id": "customer-1",
        "total_amount": 500.0,
        "paid_amount": 0.0,
        "pending_amount": 500.0,
        "status": "pending",
    }

    result = repo.add_credit_payment("credit-1", 200, "cash")
    credit = firestore.documents["credits"]["credit-1"]

    assert credit["paid_amount"] == 200
    assert credit["pending_amount"] == 300
    assert credit["status"] == "partial"
    assert result["payment"]["credit_id"] == "credit-1"
    assert result["payment"]["amount"] == 200
    assert result["payment"]["payment_method"] == "cash"


def test_add_credit_payment_marks_fully_paid(repository):
    repo, firestore = repository
    firestore.documents["credits"]["credit-1"] = {
        "id": "credit-1",
        "total_amount": 500.0,
        "paid_amount": 200.0,
        "pending_amount": 300.0,
        "status": "partial",
    }

    repo.add_credit_payment("credit-1", 300, "upi")
    credit = firestore.documents["credits"]["credit-1"]

    assert credit["paid_amount"] == 500
    assert credit["pending_amount"] == 0
    assert credit["status"] == "paid"


def test_add_credit_payment_creates_payment_history(repository):
    repo, firestore = repository
    firestore.documents["credits"]["credit-1"] = {
        "id": "credit-1",
        "total_amount": 500.0,
        "paid_amount": 0.0,
        "pending_amount": 500.0,
        "status": "pending",
    }

    result = repo.add_credit_payment("credit-1", 100, "cash")
    payments = firestore.documents["credit_payments"]

    assert len(payments) == 1
    assert result["payment"]["id"] in payments
    assert payments[result["payment"]["id"]]["amount"] == 100


def test_add_credit_payment_rejects_amount_above_pending(repository):
    repo, firestore = repository
    firestore.documents["credits"]["credit-1"] = {
        "id": "credit-1",
        "total_amount": 500.0,
        "paid_amount": 400.0,
        "pending_amount": 100.0,
        "status": "partial",
    }

    with pytest.raises(ValueError, match="cannot exceed"):
        repo.add_credit_payment("credit-1", 200, "cash")

    assert firestore.documents["credit_payments"] == {}
    assert firestore.documents["credits"]["credit-1"]["pending_amount"] == 100


def test_add_credit_payment_rejects_missing_credit(repository):
    repo, _ = repository
    with pytest.raises(ValueError, match="does not exist"):
        repo.add_credit_payment("missing-credit", 100, "cash")


def test_add_credit_payment_rejects_invalid_credit_balance(repository):
    repo, firestore = repository
    firestore.documents["credits"]["credit-1"] = {
        "id": "credit-1",
        "total_amount": 500,
        "paid_amount": 600,
        "pending_amount": -100,
        "status": "partial",
    }

    with pytest.raises(ValueError, match="invalid balance"):
        repo.add_credit_payment("credit-1", 100, "cash")


def test_add_credit_rejects_invalid_amount(repository):
    repo, _ = repository
    with pytest.raises(ValueError):
        repo.add_credit("sale-1", "customer-1", 0)


def test_add_credit_payment_rejects_invalid_amount(repository):
    repo, _ = repository
    with pytest.raises(ValueError):
        repo.add_credit_payment("credit-1", 0, "cash")


def test_add_credit_payment_requires_payment_method(repository):
    repo, _ = repository
    with pytest.raises(ValueError):
        repo.add_credit_payment("credit-1", 100, " ")


def test_get_credit_by_id_requires_id(repository):
    repo, _ = repository
    with pytest.raises(ValueError):
        repo.get_credit_by_id("")


def test_get_credits_by_customer_requires_id(repository):
    repo, _ = repository
    with pytest.raises(ValueError):
        repo.get_credits_by_customer("")


def test_get_credit_payments_requires_id(repository):
    repo, _ = repository
    with pytest.raises(ValueError):
        repo.get_credit_payments("")
