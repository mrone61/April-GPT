
import sqlite3

from pathlib import Path

from database.db_manager import DATABASE_PATH


# ==================================================
# CONFIGURATION
# ==================================================

MAX_RECENT_MESSAGES = 12

MAX_MESSAGE_LENGTH = 4000

SUMMARY_TABLE = "conversation_summaries"


# ==================================================
# DATABASE CONNECTION
# ==================================================

def get_connection():

    connection = sqlite3.connect(
        str(DATABASE_PATH),
        timeout=30
    )

    connection.row_factory = sqlite3.Row

    connection.execute(
        "PRAGMA busy_timeout = 30000"
    )

    return connection


# ==================================================
# INITIALIZE CONTEXT DATABASE
# ==================================================

def init_context_database():

    connection = get_connection()

    try:

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS conversation_summaries (

                conversation_id TEXT PRIMARY KEY,

                summary TEXT NOT NULL DEFAULT '',

                last_message_id INTEGER NOT NULL DEFAULT 0,

                updated_at TEXT NOT NULL

                    DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (conversation_id)

                    REFERENCES conversations(id)

                    ON DELETE CASCADE

            )
            """
        )

        connection.commit()

    finally:

        connection.close()


# ==================================================
# GET CONVERSATION SUMMARY
# ==================================================

def get_conversation_summary(conversation_id):

    connection = get_connection()

    try:

        row = connection.execute(
            """
            SELECT
                conversation_id,
                summary,
                last_message_id,
                updated_at

            FROM conversation_summaries

            WHERE conversation_id = ?
            """,
            (conversation_id,)
        ).fetchone()

        if not row:
            return None

        return dict(row)

    finally:

        connection.close()


# ==================================================
# SAVE CONVERSATION SUMMARY
# ==================================================

def save_conversation_summary(
    conversation_id,
    summary,
    last_message_id=0
):

    if not isinstance(summary, str):

        raise ValueError(
            "Summary harus berupa teks."
        )

    summary = summary.strip()

    connection = get_connection()

    try:

        connection.execute(
            """
            INSERT INTO conversation_summaries (

                conversation_id,

                summary,

                last_message_id,

                updated_at

            )

            VALUES (

                ?,
                ?,
                ?,
                CURRENT_TIMESTAMP

            )

            ON CONFLICT(conversation_id)

            DO UPDATE SET

                summary = excluded.summary,

                last_message_id = excluded.last_message_id,

                updated_at = CURRENT_TIMESTAMP
            """,
            (
                conversation_id,
                summary,
                int(last_message_id)
            )
        )

        connection.commit()

        return True

    finally:

        connection.close()


# ==================================================
# GET RECENT MESSAGES
# ==================================================

def get_recent_messages(
    conversation_id,
    limit=MAX_RECENT_MESSAGES
):

    connection = get_connection()

    try:

        summary_data = get_summary_cursor_data(
            connection,
            conversation_id
        )

        last_message_id = (
            summary_data["last_message_id"]
            if summary_data
            else 0
        )

        rows = connection.execute(
            """
            SELECT
                id,
                role,
                content,
                created_at

            FROM messages

            WHERE conversation_id = ?

            AND id > ?

            ORDER BY id DESC

            LIMIT ?
            """,
            (
                conversation_id,
                last_message_id,
                limit
            )
        ).fetchall()

        messages = [
            dict(row)
            for row in reversed(rows)
        ]

        for message in messages:

            message["content"] = (
                message["content"][:MAX_MESSAGE_LENGTH]
            )

        return messages

    finally:

        connection.close()


# ==================================================
# INTERNAL SUMMARY QUERY
# ==================================================

def get_summary_cursor_data(
    connection,
    conversation_id
):

    return connection.execute(
        """
        SELECT
            summary,
            last_message_id

        FROM conversation_summaries

        WHERE conversation_id = ?
        """,
        (conversation_id,)
    ).fetchone()


# ==================================================
# GET FULL CONTEXT
# ==================================================

def get_conversation_context(conversation_id):

    summary = get_conversation_summary(
        conversation_id
    )

    recent_messages = get_recent_messages(
        conversation_id
    )

    return {

        "conversation_id": conversation_id,

        "summary": (
            summary["summary"]
            if summary
            else ""
        ),

        "last_message_id": (
            summary["last_message_id"]
            if summary
            else 0
        ),

        "recent_messages": recent_messages,

        "message_count": len(recent_messages)

    }


# ==================================================
# GET MESSAGES FOR SUMMARIZATION
# ==================================================

def get_messages_for_summarization(
    conversation_id,
    limit=50
):

    connection = get_connection()

    try:

        summary = get_summary_cursor_data(
            connection,
            conversation_id
        )

        last_message_id = (
            summary["last_message_id"]
            if summary
            else 0
        )

        rows = connection.execute(
            """
            SELECT
                id,
                role,
                content,
                created_at

            FROM messages

            WHERE conversation_id = ?

            AND id > ?

            ORDER BY id ASC

            LIMIT ?
            """,
            (
                conversation_id,
                last_message_id,
                limit
            )
        ).fetchall()

        return [
            dict(row)
            for row in rows
        ]

    finally:

        connection.close()


# ==================================================
# DATABASE STATUS
# ==================================================

def context_database_info():

    connection = get_connection()

    try:

        result = connection.execute(
            """
            SELECT COUNT(*) AS total

            FROM conversation_summaries
            """
        ).fetchone()

        return {

            "connected": True,

            "summary_table": SUMMARY_TABLE,

            "total_summaries": result["total"]

        }

    finally:

        connection.close()


# ==================================================
# INITIALIZE MODULE
# ==================================================

if __name__ == "__main__":

    init_context_database()

    print("\n")
    print("=" * 55)
    print("APRIL GPT CONTEXT MANAGER")
    print("=" * 55)

    print("STATUS: INITIALIZED")

    print(
        "DATABASE:",
        DATABASE_PATH
    )

    print(
        "INFORMATION:",
        context_database_info()
    )

    print("=" * 55)
