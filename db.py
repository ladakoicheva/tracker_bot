import sqlite3
from typing import List, Optional
from dotenv import load_dotenv
import os
load_dotenv()

DB_PATH = os.getenv("DB_PATH", "tracker.db")

def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_state (
                user_id INTEGER PRIMARY KEY,
                last_event_time TEXT,
                is_active INTEGER DEFAULT 0
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                work_date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                duration_min INTEGER NOT NULL,
                title TEXT NOT NULL,
                raw_text TEXT,
                is_break INTEGER DEFAULT 0
            )
        """)
        conn.commit()

def get_user_state(user_id: int) -> Optional[sqlite3.Row]:
    with get_connection() as conn:
        cursor = conn.execute("SELECT * FROM user_state WHERE user_id = ?", (user_id,))
        return cursor.fetchone()

def set_user_state(user_id: int, last_event_time: str, is_active: int):
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO user_state (user_id, last_event_time, is_active)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                last_event_time = excluded.last_event_time,
                is_active = excluded.is_active
        """, (user_id, last_event_time, is_active))
        conn.commit()

def add_task(user_id: int, work_date: str, start_time: str, end_time: str, duration_min: int, title: str, raw_text: str, is_break: int = 0) -> int:
    with get_connection() as conn:
        cursor = conn.execute("""
            INSERT INTO tasks (user_id, work_date, start_time, end_time, duration_min, title, raw_text, is_break)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (user_id, work_date, start_time, end_time, duration_min, title, raw_text, is_break))
        conn.commit()
        return cursor.lastrowid

def get_tasks_for_date(user_id: int, work_date: str) -> List[sqlite3.Row]:
    with get_connection() as conn:
        cursor = conn.execute("""
            SELECT * FROM tasks WHERE user_id = ? AND work_date = ? ORDER BY id ASC
        """, (user_id, work_date))
        return cursor.fetchall()

def get_tasks_for_period(user_id: int, start_date: str, end_date: str) -> List[sqlite3.Row]:
    with get_connection() as conn:
        cursor = conn.execute("""
            SELECT * FROM tasks WHERE user_id = ? AND work_date BETWEEN ? AND ? ORDER BY work_date ASC, id ASC
        """, (user_id, start_date, end_date))
        return cursor.fetchall()

def get_available_months(user_id: int) -> List[str]:
    with get_connection() as conn:
        cursor = conn.execute("""
            SELECT DISTINCT SUBSTR(work_date, 1, 7) as month_str 
            FROM tasks 
            WHERE user_id = ? 
            ORDER BY month_str DESC
        """, (user_id,))
        return [row["month_str"] for row in cursor.fetchall() if row["month_str"]]

def get_users_with_active_or_tasks_today(work_date: str) -> List[int]:
    with get_connection() as conn:
        cursor = conn.execute("""
            SELECT DISTINCT user_id FROM tasks WHERE work_date = ?
            UNION
            SELECT DISTINCT user_id FROM user_state WHERE is_active = 1
        """, (work_date,))
        return [row["user_id"] for row in cursor.fetchall()]
