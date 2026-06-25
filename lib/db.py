# db.py
# 数据库连接与初始化（使用 SQLite，文件名 library.db）
# 迁移逻辑会自动创建 categories 表并在 books 表中添加 category_id 与 cover_image 列（若不存在）

import sqlite3

DB_PATH = "library.db"

def get_conn():
    """
    返回带 Row 工厂的连接，并启用外键约束以确保引用完整性。
    """
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    # 启用外键约束
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    """创建表并执行必要的迁移（增量添加列等）。"""
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        )
        """)
        cur.execute("""
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        )
        """)
        # books 创建时不强制 category_id/cover_image（迁移时添加）
        cur.execute("""
        CREATE TABLE IF NOT EXISTS books (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            author TEXT,
            total INTEGER NOT NULL DEFAULT 1,
            available INTEGER NOT NULL DEFAULT 1
        )
        """)
        cur.execute("""
        CREATE TABLE IF NOT EXISTS borrows (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            book_id INTEGER NOT NULL,
            borrow_date TEXT DEFAULT (datetime('now')),
            return_date TEXT,
            due_date TEXT,
            FOREIGN KEY(student_id) REFERENCES students(id),
            FOREIGN KEY(book_id) REFERENCES books(id)
        )
        """)
        cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            salt TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin','student')),
            student_id INTEGER,
            FOREIGN KEY(student_id) REFERENCES students(id)
        )
        """)
        conn.commit()
    migrate_db()

def migrate_db():
    """简单迁移：添加 books.category_id 与 books.cover_image 列（如果缺失）等。"""
    with get_conn() as conn:
        cur = conn.cursor()
        # ensure categories exists (no-op if created)
        cur.execute("CREATE TABLE IF NOT EXISTS categories (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE)")
        conn.commit()

        # books may have been created without category_id or cover_image column; add them if missing
        cur.execute("PRAGMA table_info(books)")
        cols = [row["name"] for row in cur.fetchall()]
        if "category_id" not in cols:
            try:
                cur.execute("ALTER TABLE books ADD COLUMN category_id INTEGER")
                conn.commit()
            except Exception:
                pass
        if "cover_image" not in cols:
            try:
                cur.execute("ALTER TABLE books ADD COLUMN cover_image TEXT")
                conn.commit()
            except Exception:
                pass

        # borrows/due_date handled previously by adding due_date; keep compatibility
        cur.execute("PRAGMA table_info(borrows)")
        cols_b = [row["name"] for row in cur.fetchall()]
        if "due_date" not in cols_b:
            try:
                cur.execute("ALTER TABLE borrows ADD COLUMN due_date TEXT")
                conn.commit()
            except Exception:
                pass

if __name__ == "__main__":
    init_db()
    print("数据库已初始化/迁移完成（library.db）")