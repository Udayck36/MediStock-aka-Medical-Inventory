
# ==========================================
# MediStock - SQLite Database Manager
# ==========================================

import sqlite3

from config.settings import DATA_DIR
from config.constants import SQLITE_DB_NAME


# Shared database connection
database_connection = None


def initialize_database():
    """Create and initialize the SQLite database connection."""

    global database_connection

    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)

        database_path = DATA_DIR / SQLITE_DB_NAME

        database_connection = sqlite3.connect(
            database_path,
            timeout=10
        )

        # Return rows as dictionary-like objects
        database_connection.row_factory = sqlite3.Row

        # Enable foreign key constraints
        database_connection.execute("PRAGMA foreign_keys = ON")

        print("MediStock database initialized successfully.")

        return database_connection

    except sqlite3.Error as error:
        print(f"Database initialization error: {error}")
        raise


def get_database_connection():
    """Return the active database connection."""

    global database_connection

    if database_connection is None:
        return initialize_database()

    return database_connection


def close_database_connection():
    """Close the active database connection."""

    global database_connection

    if database_connection is not None:
        database_connection.close()
        database_connection = None

        print("Database connection closed.")


def execute_query(query, parameters=()):
    """Execute INSERT, UPDATE and DELETE queries."""

    connection = get_database_connection()

    try:
        cursor = connection.cursor()
        cursor.execute(query, parameters)

        connection.commit()

        return cursor

    except sqlite3.Error:
        connection.rollback()
        raise


def fetch_one(query, parameters=()):
    """Fetch a single database record."""

    connection = get_database_connection()

    cursor = connection.cursor()
    cursor.execute(query, parameters)

    return cursor.fetchone()


def fetch_all(query, parameters=()):
    """Fetch all matching database records."""

    connection = get_database_connection()

    cursor = connection.cursor()
    cursor.execute(query, parameters)

    return cursor.fetchall()
