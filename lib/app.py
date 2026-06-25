#!/usr/bin/env python3
# app.py — Web 界面（含用户注册、分类显示与管理 + 管理图书（含封面上传））
from flask import Flask, render_template, request, redirect, url_for, session, send_file, flash, current_app
import io, csv, os, math, datetime, binascii, re
import library
from werkzeug.utils import secure_filename
from db import get_conn

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "change_this_in_production")

# Upload config
app.config['UPLOAD_FOLDER'] = os.path.join(app.static_folder, 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024  # 2MB
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

# ensure upload folder exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# ensure DB
library.ensure_db()

# ---------- helpers ----------
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def save_cover_file(file_storage):
    if file_storage and file_storage.filename and allowed_file(file_storage.filename):
        filename = secure_filename(file_storage.filename)
        stamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")
        filename = stamp + "_" + filename
        path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file_storage.save(path)
        return filename
    return None

def login_user_row_to_session(user_row):
    session['user_id'] = int(user_row['id'])
    session['username'] = user_row['username']
    session['role'] = user_row['role']
    try:
        sid = user_row['student_id']
    except Exception:
        sid = user_row.get('student_id') if isinstance(user_row, dict) else None
    session['student_id'] = sid

def current_user():
    if 'user_id' in session:
        return {
            'id': session.get('user_id'),
            'username': session.get('username'),
            'role': session.get('role'),
            'student_id': session.get('student_id')
        }
    return None

def require_login():
    if not current_user():
        flash("请先登录。")
        return False
    return True

def require_admin():
    u = current_user()
    if not u:
        flash("请先登录。")
        return False
    if u['role'] != 'admin':
        flash("需要管理员权限。")
        return False
    return True

# ---------- routes ----------
@app.context_processor
def inject_globals():
    user = current_user()
    try:
        categories = library.list_categories() or []
    except Exception as e:
        try:
            current_app.logger.exception("无法加载分类: %s", e)
        except Exception:
            pass
        categories = []
    selected_category = None
    try:
        cat = request.args.get('category', '')
        selected_category = int(cat) if cat and cat.isdigit() else None
    except Exception:
        selected_category = None

    try:
        endpoints = set(rule.endpoint for rule in current_app.url_map.iter_rules())
    except Exception:
        endpoints = set()

    return dict(user=user, categories=categories, selected_category=selected_category, endpoints=endpoints)

@app.route('/')
def index():
    students = library.list_students()
    books = library.list_books()
    borrows_all = library.list_borrows(show_all=True)
    total_students = len(students)
    total_books = len(books)
    active_borrows = len([b for b in borrows_all if b.get('return_date') is None])
    overdue = len(library.list_overdue())
    return render_template('index.html', total_students=total_students, total_books=total_books,
                           active_borrows=active_borrows, overdue=overdue)

@app.route('/setup', methods=['GET','POST'])
def setup():
    users = library.list_users()
    if len(users) > 0:
        flash("系统已初始化，/setup 不可用。")
        return redirect(url_for('index'))
    if request.method == 'POST':
        username = request.form.get('username','').strip()
        password = request.form.get('password','')
        if username and password:
            ok, msg = library.create_user(username, password, role='admin')
            flash(msg)
            if ok:
                ok2, res = library.authenticate_user(username, password)
                if ok2:
                    login_user_row_to_session(res)
                return redirect(url_for('index'))
    return render_template('setup.html')

@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username','').strip()
        password = request.form.get('password','')
        fullname = request.form.get('fullname','').strip()
        if not username or not password or not fullname:
            flash("用户名、密码与姓名均为必填项")
            return redirect(url_for('register'))
        existing = library.get_user_by_username(username)
        if existing:
            flash("用户名已存在，请换一个")
            return redirect(url_for('register'))
        student = library.get_student_by_name(fullname)
        if not student:
            ok_s, res_s = library.add_student(fullname)
            if not ok_s:
                flash("创建学生记录失败: " + str(res_s))
                return redirect(url_for('register'))
            student_id = res_s
        else:
            student_id = student['id']
        ok, msg = library.create_user(username, password, role='student', student_id=student_id)
        flash(msg)
        if ok:
            ok2, res = library.authenticate_user(username, password)
            if ok2:
                login_user_row_to_session(res)
                flash("已注册并登录")
                return redirect(url_for('index'))
        return redirect(url_for('register'))
    return render_template('register.html')

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username','').strip()
        password = request.form.get('password','')
        ok, res = library.authenticate_user(username, password)
        if ok:
            login_user_row_to_session(res)
            flash("登录成功")
            return redirect(url_for('index'))
        else:
            flash(res)
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash("已登出")
    return redirect(url_for('index'))

@app.route('/switch_account')
def switch_account():
    session.clear()
    flash("请重新登录")
    return redirect(url_for('login'))

@app.route('/profile', methods=['GET','POST'])
def profile():
    u = current_user()
    if not u:
        return redirect(url_for('login'))
    if request.method == 'POST':
        old = request.form.get('old_password','')
        new = request.form.get('new_password','')
        ok, msg = library.change_password(u['username'], old, new)
        flash(msg)
    borrows = []
    if u['student_id']:
        borrows = library.list_borrows(show_all=True, student_id=u['student_id'])
    return render_template('profile.html', borrows=borrows)

@app.route('/books')
def books():
    q = request.args.get('q','').strip()
    page = int(request.args.get('page', '1') or '1')
    per_page = 8
    cat = request.args.get('category', '')
    cat_id = int(cat) if cat.isdigit() else None
    if q:
        rows = library.search_books(q, category_id=cat_id)
    else:
        rows = library.list_books(category_id=cat_id)
    total = len(rows)
    pages = int(math.ceil(total / float(per_page))) if total>0 else 1
    start = (page-1)*per_page
    rows_page = rows[start:start+per_page]
    return render_template('books.html', books=rows_page, q=q, page=page, pages=pages, total=total, selected_category=cat_id)

@app.route('/book/<int:book_id>')
def book_detail(book_id):
    book = library.get_book(book_id)
    if not book:
        flash("未找到该图书")
        return redirect(url_for('books'))
    history = []
    all_borrows = library.list_borrows(show_all=True)
    for b in all_borrows:
         if b['book'] == book['title']:
            # 查询用户名
            conn = get_conn()
            cur = conn.execute(
                "SELECT username FROM users WHERE student_id = ? AND role = 'student' LIMIT 1",
                (b.get('student_id'),)
            )
            user_row = cur.fetchone()
            conn.close()
            b['username'] = user_row['username'] if user_row else b.get('student', '未知用户')
            history.append(b)

    return render_template('book_detail.html', book=book, history=history)

@app.route('/borrow/<int:book_id>', methods=['POST'])
def borrow(book_id):
    u = current_user()
    if not u:
        return redirect(url_for('login'))
    if u['role'] != 'student':
        flash("只有学生账户可以借书")
        return redirect(request.referrer or url_for('books'))
    sid = u['student_id']
    if sid is None:
        flash("你的账户未关联学生记录，联系管理员")
        return redirect(request.referrer or url_for('books'))
    
    # 检查是否有逾期记录
    overdue_list = library.list_overdue(student_id=sid)
    if overdue_list:
        flash("你有逾期未还的图书，请先归还后再借书。", "danger")
        return redirect(request.referrer or url_for('books'))
    
    days_str = request.form.get('days', '').strip()
    hours_str = request.form.get('hours', '').strip()
    minutes_str = request.form.get('minutes', '').strip()
    
    days = int(days_str) if days_str.isdigit() else 0
    hours = int(hours_str) if hours_str.isdigit() else 0
    minutes = int(minutes_str) if minutes_str.isdigit() else 0
    
    if days == 0 and hours == 0 and minutes == 0:
        days = 7
        flash("未指定借期，默认借阅7天", "info")
    
    ok, msg = library.borrow_book(sid, book_id, days=days, hours=hours, minutes=minutes)
    flash(msg)
    return redirect(request.referrer or url_for('books'))

@app.route('/return/<int:book_id>', methods=['POST'])
def return_book(book_id):
    u = current_user()
    if not u:
        return redirect(url_for('login'))
    if u['role'] != 'student':
        flash("只有学生账户可以还书")
        return redirect(url_for('books'))
    sid = u['student_id']
    ok, msg = library.return_book(sid, book_id)
    flash(msg)
    return redirect(request.referrer or url_for('borrows'))

@app.route('/borrows')
def borrows():
    u = current_user()
    if not u:
        return redirect(url_for('login'))
    # 所有人都能看到所有未归还的借阅记录
    rows = library.list_borrows(show_all=False)
    current_student_id = u.get('student_id') if u['role'] == 'student' else None
    return render_template('borrows.html', borrows=rows, current_student_id=current_student_id)

@app.route('/borrows_all')
def borrows_all():
    if not require_admin():
        return redirect(url_for('login'))
    rows = library.list_borrows(show_all=True)
    return render_template('borrows.html', borrows=rows, all=True)

@app.route('/overdue')
def overdue():
    u = current_user()
    if not u:
        return redirect(url_for('login'))
    if u['role'] == 'admin':
        rows = library.list_overdue()
    else:
        if u['student_id'] is None:
            flash("你的账户未关联学生记录")
            return redirect(url_for('index'))
        rows = library.list_overdue(student_id=u['student_id'])
    return render_template('overdue.html', borrows=rows, is_admin=(u['role'] == 'admin'))

# ---------- 管理员用户管理 ----------
@app.route('/admin/users')
def admin_users():
    if not require_admin():
        return redirect(url_for('login'))
    q = request.args.get('q', '').strip()
    rows = library.list_users()
    users = [dict(r) for r in rows]
    students_rows = library.list_students()
    students = [dict(r) for r in students_rows]
    student_map = {s['id']: s['name'] for s in students}
    student_ids = set(student_map.keys())
    
    admin_list = []
    student_list = []
    for u in users:
        if u['role'] == 'admin':
            u['display_id'] = "Admin"
            u['student_name'] = None
            admin_list.append(u)
        else:
            if u['student_id'] and u['student_id'] in student_ids:
                u['display_id'] = f"S{u['student_id']}"
                u['student_name'] = student_map[u['student_id']]
            else:
                u['display_id'] = None
                u['student_name'] = None
            student_list.append(u)
    
    admin_list.sort(key=lambda x: x['id'])
    student_list.sort(key=lambda x: x['student_id'] if x['student_id'] else 999999)
    all_users = admin_list + student_list
    
    if q:
        filtered = []
        for u in all_users:
            if u['role'] == 'admin':
                if q.lower() in u['username'].lower():
                    filtered.append(u)
            else:
                match = False
                if u['student_name'] and q.lower() in u['student_name'].lower():
                    match = True
                elif u['student_id'] and str(u['student_id']) == q:
                    match = True
                if match:
                    filtered.append(u)
        all_users = filtered
    
    return render_template('admin_users.html', users=all_users, students=students, q=q)

@app.route('/admin/users/create', methods=['POST'])
def admin_users_create():
    if not require_admin():
        return redirect(url_for('login'))
    username = request.form.get('username','').strip()
    password = request.form.get('password','')
    role = request.form.get('role','student')
    student_name = request.form.get('student_name', '').strip()
    
    if not username or not password:
        flash("用户名和密码不能为空")
        return redirect(url_for('admin_users'))
    
    sid = None
    if role == 'student':
        if not student_name:
            flash("学生角色必须填写学生姓名")
            return redirect(url_for('admin_users'))
        student = library.get_student_by_name(student_name)
        if not student:
            ok_s, res_s = library.add_student(student_name)
            if not ok_s:
                flash("创建学生失败: " + str(res_s))
                return redirect(url_for('admin_users'))
            sid = res_s
        else:
            sid = student['id']
    ok, msg = library.create_user(username, password, role=role, student_id=sid)
    flash(msg)
    return redirect(url_for('admin_users'))

@app.route('/admin/users/delete/<int:user_id>', methods=['POST'])
def admin_users_delete(user_id):
    if not require_admin():
        return redirect(url_for('login'))
    ok, msg = library.delete_user(user_id)
    flash(msg)
    return redirect(url_for('admin_users'))

# ---------- 管理员操作：重置密码、修改角色 ----------
@app.route('/admin/reset_password/<int:user_id>', methods=['POST'])
def admin_reset_password(user_id):
    if not require_admin():
        return redirect(url_for('login'))
    new_password = request.form.get('new_password', '').strip()
    if not new_password:
        flash("请输入新密码")
        return redirect(request.referrer or url_for('admin_users'))
    conn = get_conn()
    cur = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,))
    row = cur.fetchone()
    if not row:
        flash("用户不存在")
        conn.close()
        return redirect(request.referrer or url_for('admin_users'))
    username = row['username']
    salt = library._generate_salt()
    pwd_hash = library._hash_password(new_password, salt)
    salt_hex = binascii.hexlify(salt).decode("ascii")
    conn.execute("UPDATE users SET password_hash = ?, salt = ? WHERE id = ?", (pwd_hash, salt_hex, user_id))
    conn.commit()
    conn.close()
    flash(f"用户 {username} 的密码已重置")
    return redirect(request.referrer or url_for('admin_users'))

@app.route('/admin/update_role/<int:user_id>', methods=['POST'])
def admin_update_role(user_id):
    if not require_admin():
        return redirect(url_for('login'))
    new_role = request.form.get('role', 'student')
    if new_role not in ('admin', 'student'):
        flash("无效角色")
        return redirect(request.referrer or url_for('admin_users'))
    conn = get_conn()
    conn.execute("UPDATE users SET role = ? WHERE id = ?", (new_role, user_id))
    conn.commit()
    conn.close()
    flash(f"用户角色已更新为 {new_role}")
    return redirect(request.referrer or url_for('admin_users'))

# ---------- 管理员强制归还 ----------
@app.route('/admin/return/<int:borrow_id>', methods=['POST'])
def admin_force_return(borrow_id):
    if not require_admin():
        return redirect(url_for('login'))
    conn = get_conn()
    cur = conn.execute("SELECT student_id, book_id FROM borrows WHERE id = ? AND return_date IS NULL", (borrow_id,))
    row = cur.fetchone()
    if not row:
        flash("借阅记录不存在或已归还")
        conn.close()
        return redirect(request.referrer or url_for('borrows_all'))
    conn.execute("UPDATE borrows SET return_date = datetime('now','localtime') WHERE id = ?", (borrow_id,))
    conn.execute("UPDATE books SET available = available + 1 WHERE id = ?", (row["book_id"],))
    conn.commit()
    conn.close()
    flash("已强制归还借阅记录 #{}".format(borrow_id))
    return redirect(request.referrer or url_for('borrows_all'))

# ---------- 查看特定学生的借阅记录 ----------
@app.route('/admin/student_borrows/<int:student_id>')
def admin_student_borrows(student_id):
    if not require_admin():
        return redirect(url_for('login'))
    conn = get_conn()
    cur = conn.execute("SELECT name FROM students WHERE id = ?", (student_id,))
    student = cur.fetchone()
    if not student:
        flash("学生不存在")
        return redirect(url_for('students'))
    rows = library.list_borrows(show_all=True, student_id=student_id)
    conn.close()
    return render_template('student_borrows.html', student=student, borrows=rows)

# ---------- 学生管理 ----------
@app.route('/students')
def students():
    q = request.args.get('q', '').strip()
    if q:
        rows = library.search_students_by_user(q)
    else:
        rows = library.list_students()
    students = []
    for s in rows:
        s_dict = dict(s)
        conn = get_conn()
        cur = conn.execute("SELECT username FROM users WHERE student_id = ? AND role = 'student' LIMIT 1", (s_dict['id'],))
        user_row = cur.fetchone()
        conn.close()
        s_dict['username'] = user_row['username'] if user_row else None
        students.append(s_dict)
    return render_template('students.html', students=students, q=q)

@app.route('/students/delete/<int:student_id>', methods=['POST'])
def students_delete(student_id):
    if not require_admin():
        return redirect(url_for('login'))
    ok, msg = library.delete_student(student_id)
    flash(msg)
    return redirect(url_for('students'))

# ---------- 分类管理 ----------
@app.route('/admin/categories')
def admin_categories():
    if not require_admin():
        return redirect(url_for('login'))
    cats = library.list_categories()
    return render_template('admin_categories.html', categories=cats)

@app.route('/admin/categories/create', methods=['POST'])
def admin_categories_create():
    if not require_admin():
        return redirect(url_for('login'))
    name = request.form.get('name','').strip()
    if name:
        ok, res = library.add_category(name)
        if ok:
            flash("分类已创建")
        else:
            flash(res)
    return redirect(url_for('admin_categories'))

@app.route('/admin/categories/delete/<int:cat_id>', methods=['POST'])
def admin_categories_delete(cat_id):
    if not require_admin():
        return redirect(url_for('login'))
    ok, msg = library.delete_category(cat_id)
    flash(msg)
    return redirect(url_for('admin_categories'))

# ---------- 图书管理 ----------
@app.route('/admin/books')
def admin_books():
    if not require_admin():
        return redirect(url_for('login'))
    books = library.list_books()
    return render_template('admin_books.html', books=books)

@app.route('/admin/books/create', methods=['GET','POST'])
def admin_books_create():
    if not require_admin():
        return redirect(url_for('login'))
    if request.method == 'POST':
        title = request.form.get('title','').strip()
        author = request.form.get('author','').strip()
        total = int(request.form.get('total','1') or 1)
        category = request.form.get('category', None)
        cat_id = int(category) if category and category.isdigit() else None
        cover_file = request.files.get('cover', None)
        cover_name = save_cover_file(cover_file) if cover_file else None
        ok, msg = library.add_book(title, author, total, category_id=cat_id, cover_image=cover_name)
        flash(msg)
        return redirect(url_for('admin_books'))
    cats = library.list_categories()
    return render_template('book_form.html', action='create', categories=cats, book=None)

@app.route('/admin/books/edit/<int:book_id>', methods=['GET','POST'])
def admin_books_edit(book_id):
    if not require_admin():
        return redirect(url_for('login'))
    book = library.get_book(book_id)
    if not book:
        flash("未找到该图书")
        return redirect(url_for('admin_books'))
    if request.method == 'POST':
        title = request.form.get('title','').strip()
        author = request.form.get('author','').strip()
        total = int(request.form.get('total','1') or 1)
        category = request.form.get('category', None)
        cat_id = int(category) if category and category.isdigit() else None
        cover_file = request.files.get('cover', None)
        cover_name = save_cover_file(cover_file) if cover_file and cover_file.filename else None
        ok, msg = library.update_book(book_id, title=title or None, author=author or None, total=total, category_id=cat_id, cover_image=cover_name)
        flash(msg)
        return redirect(url_for('admin_books'))
    cats = library.list_categories()
    return render_template('book_form.html', action='edit', categories=cats, book=book)

@app.route('/admin/books/delete/<int:book_id>', methods=['POST'])
def admin_books_delete(book_id):
    if not require_admin():
        return redirect(url_for('login'))
    ok, msg = library.delete_book(book_id)
    flash(msg)
    return redirect(url_for('admin_books'))

# ---------- 导出 ----------
@app.route('/export_borrows')
def export_borrows():
    if not require_login():
        return redirect(url_for('login'))
    u = current_user()
    include_all = request.args.get('all','0') == '1'
    if include_all and u['role'] != 'admin':
        flash("只有管理员可以导出全部")
        return redirect(url_for('borrows'))
    if u['role'] == 'admin' and include_all:
        rows = library.list_borrows(show_all=True)
    elif u['role'] == 'admin':
        rows = library.list_borrows(show_all=False)
    else:
        rows = library.list_borrows(show_all=True, student_id=u['student_id'])
    headers = ["id","student","book","borrow_date","due_date","return_date"]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for r in rows:
        writer.writerow([r[h] for h in headers])
    mem = io.BytesIO()
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = "borrows_{}.csv".format(ts)
    mem.write(buf.getvalue().encode('utf-8'))
    mem.seek(0)
    return send_file(mem, download_name=filename, as_attachment=True, mimetype="text/csv")

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)