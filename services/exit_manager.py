"""Centralized intelligent application exit decision engine for MediStock."""

from dataclasses import dataclass

from config.constants import GUEST_UID, SYNC_MODE_AUTO, SYNC_MODE_MANUAL
from database.sqlite_manager import checkpoint_database, has_uncommitted_transaction


# Decision action identifiers
ACTION_EXIT_IMMEDIATELY = "exit_immediately"
ACTION_AUTO_SYNC_AND_EXIT = "auto_sync_and_exit"
ACTION_PROMPT_MANUAL_ONLINE = "prompt_manual_online"
ACTION_PROMPT_AUTO_OFFLINE = "prompt_auto_offline"
ACTION_PROMPT_MANUAL_OFFLINE = "prompt_manual_offline"
ACTION_PROMPT_GUEST = "prompt_guest"

# User choice identifiers returned by ExitConfirmDialog
CHOICE_SYNC_AND_EXIT = "sync_and_exit"
CHOICE_SAVE_LOCAL_AND_EXIT = "save_local_and_exit"
CHOICE_CANCEL = "cancel"


@dataclass(frozen=True)
class ExitContext:
    """Snapshot of session, connectivity, sync mode, and DB state when closing."""

    workspace_uid: str
    is_guest: bool
    is_authenticated: bool
    user_email: str
    is_connected: bool
    sync_mode: str
    pending_count: int
    has_uncommitted_tx: bool
    sync_in_progress: bool


@dataclass(frozen=True)
class ExitPlan:
    """Structured exit plan produced by ExitManager.plan_exit()."""

    action: str
    title: str
    heading: str
    message: str
    detail: str
    buttons: tuple


class ExitManager:
    """Evaluates application state and determines the exact exit workflow."""

    @staticmethod
    def build_context(
        sync_coordinator,
        session_manager,
        connectivity_check=True,
    ):
        uid = sync_coordinator.active_uid()
        is_guest = not uid or uid == GUEST_UID
        session = session_manager.get_session() if session_manager else None
        is_auth = bool(session is not None) and not is_guest
        email = getattr(session, "email", "") or ""

        if is_guest:
            return ExitContext(
                workspace_uid=GUEST_UID,
                is_guest=True,
                is_authenticated=False,
                user_email="",
                is_connected=False,
                sync_mode="local",
                pending_count=0,
                has_uncommitted_tx=has_uncommitted_transaction(),
                sync_in_progress=False,
            )

        if connectivity_check:
            connected = sync_coordinator.check_connectivity_sync()
        else:
            connected = sync_coordinator.is_connected()

        return ExitContext(
            workspace_uid=uid,
            is_guest=False,
            is_authenticated=is_auth,
            user_email=email,
            is_connected=bool(connected),
            sync_mode=sync_coordinator.get_sync_mode(uid) or SYNC_MODE_AUTO,
            pending_count=int(sync_coordinator.get_pending_count(uid) or 0),
            has_uncommitted_tx=has_uncommitted_transaction(),
            sync_in_progress=bool(sync_coordinator.is_syncing()),
        )

    @staticmethod
    def plan_exit(ctx: ExitContext) -> ExitPlan:
        """Return the exact ExitPlan required for the user's current state."""
        tx_note = (
            "\n\nNote: An uncommitted local database transaction is currently open and will be saved safely before exit."
            if ctx.has_uncommitted_tx
            else ""
        )

        # B. GUEST USERS (completely offline, local-only)
        if ctx.is_guest:
            return ExitPlan(
                action=ACTION_PROMPT_GUEST,
                title="Exit MediStock — Local Mode",
                heading="Save Changes Before Exiting?",
                message=(
                    "Your Guest Mode inventory and sales data are stored locally on this device "
                    "and are never uploaded to Firebase."
                    + tx_note
                ),
                detail="All committed changes will be flushed safely to your local SQLite database.",
                buttons=(
                    (CHOICE_SAVE_LOCAL_AND_EXIT, "Save Changes & Exit"),
                    (CHOICE_CANCEL, "Cancel"),
                ),
            )

        # A0. Authenticated user with no pending changes, no active sync, no uncommitted tx
        if ctx.pending_count <= 0 and not ctx.sync_in_progress and not ctx.has_uncommitted_tx:
            return ExitPlan(
                action=ACTION_EXIT_IMMEDIATELY,
                title="",
                heading="",
                message="",
                detail="",
                buttons=(),
            )

        pending_label = (
            "1 pending change"
            if ctx.pending_count == 1
            else f"{ctx.pending_count} pending changes"
        )

        # A1. Authenticated + Internet Available + Auto Sync
        if ctx.is_connected and ctx.sync_mode == SYNC_MODE_AUTO:
            return ExitPlan(
                action=ACTION_AUTO_SYNC_AND_EXIT,
                title="Synchronizing Before Exit",
                heading="Synchronizing Pending Changes…",
                message=(
                    f"Uploading {pending_label} to Firebase Firestore before closing MediStock."
                    + tx_note
                ),
                detail="Your local SQLite data is preserved safely during synchronization.",
                buttons=(),
            )

        # A2. Authenticated + Internet Available + Manual Sync
        if ctx.is_connected and ctx.sync_mode == SYNC_MODE_MANUAL:
            return ExitPlan(
                action=ACTION_PROMPT_MANUAL_ONLINE,
                title="Exit MediStock — Unsynchronized Changes",
                heading="You have unsynchronized changes.",
                message=(
                    f"You have {pending_label} saved locally in SQLite while Manual Sync is active."
                    + tx_note
                ),
                detail="Choose Sync Now & Exit to upload to Firebase, or Save Locally & Exit to keep them on this device.",
                buttons=(
                    (CHOICE_SYNC_AND_EXIT, "Sync Now & Exit"),
                    (CHOICE_SAVE_LOCAL_AND_EXIT, "Save Locally & Exit"),
                    (CHOICE_CANCEL, "Cancel"),
                ),
            )

        # A3. Authenticated + Internet Unavailable + Auto Sync
        if not ctx.is_connected and ctx.sync_mode == SYNC_MODE_AUTO:
            return ExitPlan(
                action=ACTION_PROMPT_AUTO_OFFLINE,
                title="Exit MediStock — Currently Offline",
                heading="You're currently offline.",
                message=(
                    "Your changes are being stored locally on this device. "
                    "MediStock will synchronize them automatically when your internet connection returns."
                    + tx_note
                ),
                detail=f"{pending_label.capitalize()} will remain safely queued in local SQLite.",
                buttons=(
                    (CHOICE_SAVE_LOCAL_AND_EXIT, "Save Locally & Exit"),
                    (CHOICE_CANCEL, "Cancel"),
                ),
            )

        # A4. Authenticated + Internet Unavailable + Manual Sync
        return ExitPlan(
            action=ACTION_PROMPT_MANUAL_OFFLINE,
            title="Exit MediStock — Currently Offline",
            heading="You're currently offline. Your changes are safely stored locally.",
            message=(
                f"Manual Sync is active — nothing will be uploaded automatically when your connection returns."
                + tx_note
            ),
            detail=(
                f"{pending_label.capitalize()} remains safely stored in local SQLite until you click Sync Now."
                if ctx.pending_count == 1
                else f"{pending_label.capitalize()} remain safely stored in local SQLite until you click Sync Now."
            ),
            buttons=(
                (CHOICE_SAVE_LOCAL_AND_EXIT, "Save Locally & Exit"),
                (CHOICE_CANCEL, "Cancel"),
            ),
        )

    @staticmethod
    def flush_local_database():
        """Safely checkpoint local SQLite WAL storage before closing the application."""
        return checkpoint_database("PASSIVE")


exit_manager = ExitManager()
