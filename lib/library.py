# library.py
import os
import hashlib
import binascii
import hmac
import logging
from db import get_conn, init_db

logger = logging.getLogger(__name__)

PBKDF2_ITERATIONS = 100000
SALT_BYTES = 16

# -----------------------
# 密码与用户相关工具
# -----------------------
def _generate_salt():
    return os.urandom(SALT_BYTES)

def _hash_password(password, salt):
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return binascii.hexlify(dk).decode("ascii")

def validate_password_strength(password):
    if len(password) < 8:
        return False, "密码太短，至少 8 个字符"
    has_digit = any(c.isdigit() for c in password)
    has_alpha = any(c.isalpha() for c in password)
    if not (has_digit and has_alpha):
        return False, "密码应同时包含字母与数字"
    return True, ""

def create_user(username, password, role="student", student_id=None):
    if role not in ("admin", "student"):
        return False, "角色必须是 'admin' 或 'student'"
    ok, msg = validate_password_strength(password)
    if not ok:
        return False, "密码不符合要求: " + msg
    salt = _generate_salt()
    pwd_hash = _hash_password(password, salt)
    salt_hex = binascii.hexlify(salt).decode("ascii")
    with get_conn() as conn:
        try:
            conn.execute(
                "INSERT INTO users (username, password_hash, salt, role, student_id) VALUES (?,?,?,?,?)",
                (username, pwd_hash, salt_hex, role, student_id),
            )
            conn.commit()
            logger.info("用户创建: %s role=%s student_id=%s", username, role, student_id)
            return True, "用户创建成功"
        except Exception as e:
            logger.exception("创建用户失败: %s", e)
            return False, "创建用户失败: " + str(e)

def get_user_by_username(username):
    with get_conn() as conn:
        cur = conn.execute("SELECT * FROM users WHERE username = ?", (username,))
        return cur.fetchone()

def authenticate_user(username, password):
    with get_conn() as conn:
        cur = conn.execute("SELECT * FROM users WHERE username = ?", (username,))
        row = cur.fetchone()
        if not row:
            return False, "用户名或密码错误"
        salt = binascii.unhexlify(row["salt"].encode("ascii"))
        expected_hash = row["password_hash"]
        attempt_hash = _hash_password(password, salt)
        if hmac.compare_digest(attempt_hash, expected_hash):
            logger.info("认证成功: %s", username)
            return True, row
        logger.warning("认证失败: %s", username)
        return False, "用户名或密码错误"

def change_password(username, old_password, new_password):
    ok, res = authenticate_user(username, old_password)
    if not ok:
        return False, "原密码错误"
    ok2, msg = validate_password_strength(new_password)
    if not ok2:
        return False, "新密码不符合要求: " + msg
    salt = _generate_salt()
    pwd_hash = _hash_password(new_password, salt)
    salt_hex = binascii.hexlify(salt).decode("ascii")
    with get_conn() as conn:
        conn.execute("UPDATE users SET password_hash = ?, salt = ? WHERE username = ?", (pwd_hash, salt_hex, username))
        conn.commit()
    logger.info("用户 %s 修改了密码", username)
    return True, "密码已更新"

def list_users():
    with get_conn() as conn:
        cur = conn.execute("SELECT id, username, role, student_id FROM users ORDER BY id")
        return cur.fetchall()

def delete_user(user_id):
    with get_conn() as conn:
        cur = conn.execute("SELECT student_id, role FROM users WHERE id = ?", (user_id,))
        row = cur.fetchone()
        if not row:
            return False, "用户不存在"
        student_id = row["student_id"]
        cur = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
        if cur.rowcount == 0:
            return False, "删除失败"
        if student_id is not None:
            cur = conn.execute("SELECT COUNT(*) AS cnt FROM borrows WHERE student_id = ? AND return_date IS NULL", (student_id,))
            cnt = cur.fetchone()["cnt"]
            if cnt == 0:
                conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
                conn.commit()
                logger.info("删除用户时一并删除学生 id=%s", student_id)
                return True, "用户已删除，且关联的学生已被移除"
            else:
                logger.info("删除用户，但学生仍有未还图书，保留学生记录")
                return True, "用户已删除，但关联的学生仍有未归还图书，未删除学生"
        return True, "用户已删除"

# -----------------------
# 学生、图书、借阅 与 分类
# -----------------------
def add_student(name):
    with get_conn() as conn:
        try:
            cur = conn.execute("INSERT INTO students (name) VALUES (?)", (name,))
            conn.commit()
            new_id = cur.lastrowid
            logger.info("添加学生: %s (id=%s)", name, new_id)
            return True, new_id
        except Exception as e:
            logger.exception("添加学生失败: %s", e)
            return False, "添加失败: " + str(e)

def list_students():
    with get_conn() as conn:
        cur = conn.execute("SELECT id, name FROM students ORDER BY id")
        return cur.fetchall()

def get_student_by_name(name):
    with get_conn() as conn:
        cur = conn.execute("SELECT id, name FROM students WHERE name = ?", (name,))
        return cur.fetchone()

def search_students(query):
    with get_conn() as conn:
        if query.isdigit():
            cur = conn.execute("SELECT id, name FROM students WHERE id = ?", (int(query),))
        else:
            q = "%" + query + "%"
            cur = conn.execute("SELECT id, name FROM students WHERE name LIKE ? ORDER BY id", (q,))
        return cur.fetchall()

def search_students_by_user(query):
    """搜索学生：支持按学生姓名、学生ID、关联的用户名搜索。"""
    with get_conn() as conn:
        if query.isdigit():
            cur = conn.execute("""
                SELECT DISTINCT s.id, s.name 
                FROM students s
                LEFT JOIN users u ON u.student_id = s.id
                WHERE s.id = ? OR s.name LIKE ? OR u.username LIKE ?
                ORDER BY s.id
            """, (int(query), f"%{query}%", f"%{query}%"))
        else:
            q = f"%{query}%"
            cur = conn.execute("""
                SELECT DISTINCT s.id, s.name 
                FROM students s
                LEFT JOIN users u ON u.student_id = s.id
                WHERE s.name LIKE ? OR u.username LIKE ?
                ORDER BY s.id
            """, (q, q))
        return cur.fetchall()

def update_student(student_id, new_name):
    with get_conn() as conn:
        try:
            cur = conn.execute("UPDATE students SET name = ? WHERE id = ?", (new_name, student_id))
            conn.commit()
            if cur.rowcount == 0:
                return False, "未找到该学生"
            logger.info("更新学生 id=%s name=%s", student_id, new_name)
            return True, "学生信息已更新"
        except Exception as e:
            logger.exception("更新学生失败: %s", e)
            return False, "更新失败: " + str(e)

def delete_student(student_id):
    with get_conn() as conn:
        cur = conn.execute("SELECT COUNT(*) AS cnt FROM borrows WHERE student_id = ? AND return_date IS NULL", (student_id,))
        if cur.fetchone()["cnt"] > 0:
            return False, "该学生有未归还图书，禁止删除"
        cur = conn.execute("DELETE FROM users WHERE student_id = ?", (student_id,))
        deleted_users = cur.rowcount
        conn.execute("DELETE FROM borrows WHERE student_id = ?", (student_id,))
        cur = conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
        conn.commit()
        if cur.rowcount == 0:
            return False, "学生不存在"
        logger.info("删除学生 id=%s，并删除 %s 个关联用户，清理所有借阅记录", student_id, deleted_users)
        return True, f"学生已删除，同时删除了 {deleted_users} 个关联用户及所有借阅记录"

# categories
def add_category(name):
    with get_conn() as conn:
        try:
            cur = conn.execute("INSERT INTO categories (name) VALUES (?)", (name,))
            conn.commit()
            logger.info("添加分类: %s", name)
            return True, cur.lastrowid
        except Exception as e:
            logger.exception("添加分类失败: %s", e)
            return False, "添加分类失败: " + str(e)

def list_categories():
    with get_conn() as conn:
        cur = conn.execute("SELECT id, name FROM categories ORDER BY name")
        return cur.fetchall()

def delete_category(cat_id):
    with get_conn() as conn:
        cur = conn.execute("SELECT COUNT(*) AS cnt FROM books WHERE category_id = ?", (cat_id,))
        row = cur.fetchone()
        if row and row["cnt"] > 0:
            return False, "该分类下有图书，无法删除"
        cur = conn.execute("DELETE FROM categories WHERE id = ?", (cat_id,))
        conn.commit()
        if cur.rowcount == 0:
            return False, "未找到该分类"
        logger.info("删除分类 id=%s", cat_id)
        return True, "分类已删除"

def add_book(title, author="", total=1, category_id=None, cover_image=None):
    with get_conn() as conn:
        try:
            conn.execute(
                "INSERT INTO books (title, author, total, available, category_id, cover_image) VALUES (?,?,?,?,?,?)",
                (title, author, total, total, category_id, cover_image),
            )
            conn.commit()
            logger.info("添加图书: %s", title)
            return True, "图书添加成功"
        except Exception as e:
            logger.exception("添加图书失败: %s", e)
            return False, "添加失败: " + str(e)

def get_book(book_id):
    with get_conn() as conn:
        cur = conn.execute("""
            SELECT b.id, b.title, b.author, b.total, b.available, b.category_id, c.name AS category, b.cover_image
            FROM books b LEFT JOIN categories c ON b.category_id = c.id
            WHERE b.id = ?
        """, (book_id,))
        return cur.fetchone()

def list_books(category_id=None):
    with get_conn() as conn:
        sql = """
        SELECT b.id, b.title, b.author, b.total, b.available, b.category_id, c.name AS category, b.cover_image
        FROM books b
        LEFT JOIN categories c ON b.category_id = c.id
        """
        params = ()
        if category_id:
            sql += " WHERE b.category_id = ?"
            params = (category_id,)
        sql += " ORDER BY b.id"
        cur = conn.execute(sql, params)
        return cur.fetchall()

def search_books(query, category_id=None):
    q = "%" + query + "%"
    with get_conn() as conn:
        sql = """
        SELECT b.id, b.title, b.author, b.total, b.available, b.category_id, c.name AS category, b.cover_image
        FROM books b
        LEFT JOIN categories c ON b.category_id = c.id
        WHERE (b.title LIKE ? OR b.author LIKE ?)
        """
        params = (q, q)
        if category_id:
            sql += " AND b.category_id = ?"
            params = (q, q, category_id)
        sql += " ORDER BY b.id"
        cur = conn.execute(sql, params)
        return cur.fetchall()

def update_book(book_id, title=None, author=None, total=None, category_id=None, cover_image=None):
    with get_conn() as conn:
        try:
            cur = conn.execute("SELECT total, available FROM books WHERE id = ?", (book_id,))
            row = cur.fetchone()
            if not row:
                return False, "未找到该图书"
            cur_total = row["total"]
            cur_available = row["available"]
            new_total = total if total is not None else cur_total
            diff = new_total - cur_total
            new_available = cur_available + diff
            if new_available < 0:
                return False, "不能设置总数，小于已借出的数量"
            updates = []
            params = []
            if title is not None:
                updates.append("title = ?"); params.append(title)
            if author is not None:
                updates.append("author = ?"); params.append(author)
            if category_id is not None:
                updates.append("category_id = ?"); params.append(category_id)
            if cover_image is not None:
                updates.append("cover_image = ?"); params.append(cover_image)
            updates.append("total = ?"); params.append(new_total)
            updates.append("available = ?"); params.append(new_available)
            params.append(book_id)
            sql = "UPDATE books SET " + ", ".join(updates) + " WHERE id = ?"
            conn.execute(sql, params)
            conn.commit()
            logger.info("更新图书 id=%s", book_id)
            return True, "图书信息已更新"
        except Exception as e:
            logger.exception("更新图书失败: %s", e)
            return False, "更新失败: " + str(e)

def delete_book(book_id):
    with get_conn() as conn:
        cur = conn.execute("SELECT COUNT(*) AS cnt FROM borrows WHERE book_id = ? AND return_date IS NULL", (book_id,))
        row = cur.fetchone()
        if row["cnt"] > 0:
            return False, "该图书有未归还副本，禁止删除"
        cur = conn.execute("DELETE FROM books WHERE id = ?", (book_id,))
        conn.commit()
        if cur.rowcount == 0:
            return False, "未找到该图书"
        logger.info("删除图书 id=%s", book_id)
        return True, "图书已删除"

def borrow_book(student_id, book_id, days=0, hours=0, minutes=0):
    with get_conn() as conn:
        cur = conn.execute("SELECT available FROM books WHERE id = ?", (book_id,))
        row = cur.fetchone()
        if not row:
            return False, "未找到该书"
        if row["available"] <= 0:
            return False, "该书暂无可借副本"
        cur = conn.execute("SELECT id FROM students WHERE id = ?", (student_id,))
        if not cur.fetchone():
            return False, "未找到该学生"
        
        total_minutes = days * 24 * 60 + hours * 60 + minutes
        if total_minutes <= 0:
            total_minutes = 7 * 24 * 60  # 默认7天
        
        due_expr = f"datetime('now','localtime', '+{total_minutes} minutes')"
        conn.execute(
            "INSERT INTO borrows (student_id, book_id, borrow_date, due_date) VALUES (?, ?, datetime('now','localtime'), {})".format(due_expr),
            (student_id, book_id)
        )
        conn.execute("UPDATE books SET available = available - 1 WHERE id = ?", (book_id,))
        conn.commit()
        logger.info("学生 %s 借书 %s，借期 %d 分钟", student_id, book_id, total_minutes)
        return True, "借书成功"

def return_book(student_id, book_id):
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT id FROM borrows WHERE student_id = ? AND book_id = ? AND return_date IS NULL ORDER BY borrow_date LIMIT 1",
            (student_id, book_id),
        )
        row = cur.fetchone()
        if not row:
            return False, "未找到未归还的借阅记录"
        borrow_id = row["id"]
        conn.execute("UPDATE borrows SET return_date = datetime('now','localtime') WHERE id = ?", (borrow_id,))
        conn.execute("UPDATE books SET available = available + 1 WHERE id = ?", (book_id,))
        conn.commit()
        logger.info("学生 %s 还书 %s", student_id, book_id)
        return True, "还书成功"

def list_borrows(show_all=False, student_id=None):
    with get_conn() as conn:
        if show_all:
            sql = """
            SELECT b.id, s.name AS student, k.title AS book, b.borrow_date, b.due_date, b.return_date, k.id AS book_id, s.id AS student_id
            FROM borrows b
            JOIN students s ON b.student_id = s.id
            JOIN books k ON b.book_id = k.id
            """
            params = ()
            if student_id is not None:
                sql += " WHERE b.student_id = ?"
                params = (student_id,)
            sql += " ORDER BY b.id DESC"
            cur = conn.execute(sql, params)
        else:
            sql = """
            SELECT b.id, s.name AS student, k.title AS book, b.borrow_date, b.due_date, b.return_date, k.id AS book_id, s.id AS student_id
            FROM borrows b
            JOIN students s ON b.student_id = s.id
            JOIN books k ON b.book_id = k.id
            WHERE b.return_date IS NULL
            """
            params = ()
            if student_id is not None:
                sql += " AND b.student_id = ?"
                params = (student_id,)
            sql += " ORDER BY b.id DESC"
            cur = conn.execute(sql, params)
        rows = cur.fetchall()
        return [dict(r) for r in rows]

def list_overdue(student_id=None):
    with get_conn() as conn:
        sql = """
        SELECT b.id, s.name AS student, k.title AS book, b.borrow_date, b.due_date, b.return_date, s.id AS student_id
        FROM borrows b
        JOIN students s ON b.student_id = s.id
        JOIN books k ON b.book_id = k.id
        WHERE b.return_date IS NULL AND b.due_date IS NOT NULL AND b.due_date < datetime('now','localtime')
        """
        params = ()
        if student_id is not None:
            sql += " AND b.student_id = ?"
            params = (student_id,)
        sql += " ORDER BY b.due_date ASC"
        cur = conn.execute(sql, params)
        rows = cur.fetchall()
        return [dict(r) for r in rows]

def export_borrows_csv(path, include_all=False):
    import csv
    rows = list_borrows(show_all=include_all)
    if include_all:
        headers = ["id", "student", "book", "borrow_date", "due_date", "return_date"]
    else:
        headers = ["id", "student", "book", "borrow_date", "due_date"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for r in rows:
            writer.writerow([r[h] for h in headers])
    logger.info("导出借阅记录到 %s (all=%s)", path, include_all)
    return True, "已导出到 " + path

def ensure_db():
    init_db()