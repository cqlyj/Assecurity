from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

_DB_PATH = Path("assecurity.db")


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(_DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    conn = _get_conn()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            data TEXT NOT NULL,
            created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS reputation (
            session_id TEXT PRIMARY KEY,
            score REAL NOT NULL DEFAULT 50.0,
            risk_budget_used_today REAL NOT NULL DEFAULT 0.0,
            budget_reset_date TEXT NOT NULL,
            understanding_history TEXT NOT NULL DEFAULT '[]',
            updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            event TEXT NOT NULL,
            payload TEXT NOT NULL,
            created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS agentkit_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            endpoint TEXT NOT NULL,
            human_id TEXT NOT NULL,
            count INTEGER NOT NULL DEFAULT 0,
            UNIQUE(endpoint, human_id)
        );
        CREATE TABLE IF NOT EXISTS agentkit_nonces (
            nonce TEXT PRIMARY KEY,
            created_at REAL NOT NULL
        );
        """
    )
    conn.commit()
    conn.close()


# ── Session CRUD ─────────────────────────────────────────────

def save_session(session_id: str, data: dict[str, Any]) -> None:
    conn = _get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO sessions (id, data, created_at) VALUES (?, ?, ?)",
        (session_id, json.dumps(data, default=str), time.time()),
    )
    conn.commit()
    conn.close()


def load_session(session_id: str) -> dict[str, Any] | None:
    conn = _get_conn()
    row = conn.execute("SELECT data FROM sessions WHERE id = ?", (session_id,)).fetchone()
    conn.close()
    if row is None:
        return None
    return json.loads(row["data"])


# ── Reputation ───────────────────────────────────────────────

def get_reputation(world_session_id: str) -> dict[str, Any]:
    conn = _get_conn()
    today = time.strftime("%Y-%m-%d")
    row = conn.execute("SELECT * FROM reputation WHERE session_id = ?", (world_session_id,)).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO reputation (session_id, score, risk_budget_used_today, budget_reset_date, understanding_history, updated_at) VALUES (?, 50.0, 0.0, ?, '[]', ?)",
            (world_session_id, today, time.time()),
        )
        conn.commit()
        conn.close()
        return {"score": 50.0, "risk_budget_used_today": 0.0, "budget_reset_date": today, "understanding_history": []}
    result = dict(row)
    if result["budget_reset_date"] != today:
        conn.execute(
            "UPDATE reputation SET risk_budget_used_today = 0.0, budget_reset_date = ?, updated_at = ? WHERE session_id = ?",
            (today, time.time(), world_session_id),
        )
        conn.commit()
        result["risk_budget_used_today"] = 0.0
        result["budget_reset_date"] = today
    result["understanding_history"] = json.loads(result["understanding_history"])
    conn.close()
    return result


def update_reputation(world_session_id: str, score: float, budget_used: float, understanding_entry: dict | None = None) -> None:
    conn = _get_conn()
    today = time.strftime("%Y-%m-%d")
    existing = conn.execute("SELECT understanding_history FROM reputation WHERE session_id = ?", (world_session_id,)).fetchone()
    history: list = json.loads(existing["understanding_history"]) if existing else []
    if understanding_entry:
        history.append(understanding_entry)
        history = history[-50:]  # keep last 50
    conn.execute(
        "INSERT OR REPLACE INTO reputation (session_id, score, risk_budget_used_today, budget_reset_date, understanding_history, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        (world_session_id, score, budget_used, today, json.dumps(history), time.time()),
    )
    conn.commit()
    conn.close()


# ── Audit ────────────────────────────────────────────────────

def append_audit(session_id: str, event: str, payload: dict[str, Any]) -> None:
    conn = _get_conn()
    conn.execute(
        "INSERT INTO audit_log (session_id, event, payload, created_at) VALUES (?, ?, ?, ?)",
        (session_id, event, json.dumps(payload, default=str), time.time()),
    )
    conn.commit()
    conn.close()


# ── AgentKit storage ─────────────────────────────────────────

def agentkit_get_usage(endpoint: str, human_id: str) -> int:
    conn = _get_conn()
    row = conn.execute("SELECT count FROM agentkit_usage WHERE endpoint = ? AND human_id = ?", (endpoint, human_id)).fetchone()
    conn.close()
    return row["count"] if row else 0


def agentkit_increment_usage(endpoint: str, human_id: str) -> None:
    conn = _get_conn()
    conn.execute(
        "INSERT INTO agentkit_usage (endpoint, human_id, count) VALUES (?, ?, 1) ON CONFLICT(endpoint, human_id) DO UPDATE SET count = count + 1",
        (endpoint, human_id),
    )
    conn.commit()
    conn.close()


def agentkit_has_nonce(nonce: str) -> bool:
    conn = _get_conn()
    row = conn.execute("SELECT 1 FROM agentkit_nonces WHERE nonce = ?", (nonce,)).fetchone()
    conn.close()
    return row is not None


def agentkit_record_nonce(nonce: str) -> None:
    conn = _get_conn()
    conn.execute("INSERT OR IGNORE INTO agentkit_nonces (nonce, created_at) VALUES (?, ?)", (nonce, time.time()))
    conn.commit()
    conn.close()
