# MediStock - Customer Feedback Service

from database.repositories.feedback_repository import (
    FEEDBACK_CATEGORIES,
    FEEDBACK_STATUSES,
    FeedbackRepository,
)


class FeedbackService:
    """Business logic and dashboard analytics for Customer Feedback Management."""

    CATEGORIES = FEEDBACK_CATEGORIES
    STATUSES = FEEDBACK_STATUSES

    def __init__(self, feedback_repository=None):
        self.repository = feedback_repository or FeedbackRepository()

    def record_feedback(
        self,
        rating,
        category,
        description="",
        customer_name=None,
        contact_number=None,
        status="New",
        created_at=None,
    ):
        return self.repository.add_feedback(
            rating=rating,
            category=category,
            description=description,
            customer_name=customer_name,
            contact_number=contact_number,
            status=status,
            created_at=created_at,
        )

    def get_feedback_by_id(self, feedback_id):
        return self.repository.get_feedback_by_id(feedback_id)

    def list_feedback(
        self,
        search="",
        rating=None,
        category=None,
        status=None,
        start_date=None,
        end_date=None,
    ):
        rows = self.repository.filter_feedback(
            search=search,
            rating=rating,
            category=category,
            status=status,
            start_date=start_date,
            end_date=end_date,
        )
        return [dict(row) for row in rows]

    def update_feedback(self, feedback_id, **updates):
        return self.repository.update_feedback(feedback_id, **updates)

    def update_status(self, feedback_id, status):
        return self.repository.update_status(feedback_id, status)

    def delete_feedback(self, feedback_id):
        return self.repository.delete_feedback(feedback_id)

    def get_dashboard_summary(self, recent_limit=6):
        """Compute KPI counts, sentiment percentages, rating distribution, and recent items."""
        entries = [dict(row) for row in self.repository.get_all_feedback()]
        total = len(entries)
        rating_distribution = {star: 0 for star in range(1, 6)}
        category_counts = {cat: 0 for cat in FEEDBACK_CATEGORIES}
        status_counts = {st: 0 for st in FEEDBACK_STATUSES}

        positive = 0
        neutral = 0
        negative = 0
        rating_sum = 0

        for entry in entries:
            r = int(entry["rating"])
            rating_sum += r
            if r in rating_distribution:
                rating_distribution[r] += 1
            if r >= 4:
                positive += 1
            elif r == 3:
                neutral += 1
            else:
                negative += 1

            cat = entry.get("category")
            if cat in category_counts:
                category_counts[cat] += 1
            st = entry.get("status")
            if st in status_counts:
                status_counts[st] += 1

        if total > 0:
            avg_rating = round(rating_sum / total, 2)
            pos_pct = round((positive / total) * 100.0, 1)
            neu_pct = round((neutral / total) * 100.0, 1)
            neg_pct = round((negative / total) * 100.0, 1)
        else:
            avg_rating = 0.0
            pos_pct = 0.0
            neu_pct = 0.0
            neg_pct = 0.0

        return {
            "total_feedback": total,
            "average_rating": avg_rating,
            "positive_count": positive,
            "neutral_count": neutral,
            "negative_count": negative,
            "positive_pct": pos_pct,
            "neutral_pct": neu_pct,
            "negative_pct": neg_pct,
            "rating_distribution": rating_distribution,
            "category_counts": category_counts,
            "status_counts": status_counts,
            "recent_feedback": entries[: max(0, int(recent_limit))],
        }

    @staticmethod
    def get_qr_submission_design_notes():
        """Document why public QR submission is deferred pending secure relay infrastructure."""
        return {
            "enabled": False,
            "reason": (
                "MediStock's existing Mobile Bridge runs local unencrypted HTTP "
                "(127.0.0.1:8765 by default) with a shared inventory-access token, "
                "and Firestore Security Rules restrict all collections strictly to "
                "the signed-in pharmacy owner (isOwner(uid)). Exposing either "
                "endpoint directly to public customer smartphones would risk "
                "inventory data exposure, spam, or unauthorized writes."
            ),
            "required_for_future_qr": [
                "Separate public HTTPS feedback submission endpoint (never sharing the inventory Mobile Bridge token).",
                "Write-only intake queue (e.g. a dedicated backend API or approved serverless endpoint) with zero read access to pharmacy records.",
                "Per-IP rate limiting, payload validation, and abuse/CAPTCHA protection on public POST requests.",
                "Store-scoped rotating QR identifier mapped to the pharmacy's workspace UID without exposing private credentials.",
                "Desktop pull/import flow that fetches validated public submissions into the local customer_feedback table for staff review.",
            ],
        }
