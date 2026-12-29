"""Migration 001: Initial transcriptions schema."""

import sqlite3


def apply(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS transcriptions (
            id TEXT PRIMARY KEY,
            sequence INTEGER NOT NULL,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL,
            audio_path TEXT NOT NULL,
            duration_ms INTEGER NOT NULL DEFAULT 0,
            app_process TEXT NOT NULL DEFAULT '',
            profile_id TEXT,
            raw_text TEXT,
            enhanced_text TEXT,
            stt_engine TEXT,
            stt_latency_ms INTEGER,
            llm_latency_ms INTEGER,
            end_to_end_latency_ms INTEGER,
            status TEXT NOT NULL DEFAULT 'recorded',
            injection_status TEXT NOT NULL DEFAULT 'not_attempted',
            error_reason TEXT
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_transcriptions_sequence ON transcriptions(sequence)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_transcriptions_status ON transcriptions(status)")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_transcriptions_created_at ON transcriptions(created_at)"
    )
