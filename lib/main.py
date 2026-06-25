# main.py
# 扩展后的命令行界面（CLI），包含用户登录/登出与基于角色的权限控制（兼容 Python 3.5）

from db import init_db
import library
import sys
import getpass
import logging
from functools import wraps

# 配置日志（写入文件与控制台）
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=[
    logging.FileHandler("library.log", encoding="utf-8"),
    logging.StreamHandler(sys.stdout)
])
logger = logging.getLogger(__name__)

current_user = None  # sqlite3.Row 或 None

def require_login_func(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if current_user is None:
            print("请先登录（使用 login 命令）。")
            return
        return func(*args, **kwargs)
    return wrapper

def require_role(role):
    """装饰器：要求已登录且拥有指定角色（或 admin 拥有所有权限）"""
    def deco(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if current_user is None:
                print("请先登录（使用 login 命令）。")
                return
            if current_user["role"] != role and current_user["role"] != "admin":
                print("此操作需要 {} 权限（管理员可代为操作）。".format(role))
                return
            return func(*args, **kwargs)
        return wrapper
    return deco

def print_users():
    rows = library.list_users()
    if not rows:
        print("没有用户。")
        return
    print("用户列表:")
    for r in rows:
        print("  id={}\tusername={}\trole={}\tstudent_id={}".format(r['id'], r['username'], r['role'], r['student_id']))

def print_students(rows=None):
    if rows is None:
        rows = library.list_students()
    if not rows:
        print("没有学生记录。")
        return
    print("学生列表:")
    for r in rows:
        print("  id={}\t姓名={}".format(r['id'], r['name']))

def print_books(rows=None):
    if rows is None:
        rows = library.list_books()
    if not rows:
        print("没有图书记录。")
        return
    print("图书列表:")
    for r in rows:
        print("  id={}\t{} — {}\t总数={}\t可借={}".format(r['id'], r['title'], r['author'], r['total'], r['available']))

def print_borrows(all_flag=False, student_id=None):
    rows = library.list_borrows(show_all=all_flag, student_id=student_id)
    if not rows:
        print("没有借阅记录。")
        return
    if all_flag:
        print("全部借阅记录:")
        for r in rows:
            print("  id={}\t学生={}\t书={}\t借出={}\t到期={}\t归还={}".format(r['id'], r['student'], r['book'], r['borrow_date'], r['due_date'], r.get('return_date', None)))
    else:
        print("未归还借阅记录:")
        for r in rows:
            print("  id={}\t学生={}\t书={}\t借出={}\t到期={}".format(r['id'], r['student'], r['book'], r['borrow_date'], r['due_date']))

def print_overdue(student_id=None):
    rows = library.list_overdue(student_id=student_id)
    if not rows:
        print("当前没有逾期记录。")
        return
    print("逾期记录:")
    for r in rows:
        print("  id={}\t学生={}\t书={}\t借出={}\t到期={}".format(r['id'], r['student'], r['book'], r['borrow_date'], r['due_date']))

def help_text():
    print("""
命令:
  help                     显示帮助
  login                    登录（提示输入用户名与密码）
  logout                   登出
  change_password          修改当前用户密码

  create_user <username> <password> <role> [student_id]   创建用户（admin）
  list_users               列出用户（admin）
  delete_user <user_id>    删除用户（admin）

  add_student <name>       添加学生（admin）
  list_students            列出学生
  search_students <q>
  update_student <id> <new_name>   （admin）
  delete_student <id>      （admin）

  add_book <title>|<author>|<total>   添加图书（admin）
  list_books               列出图书
  search_books <q>
  update_book <id> <title>|<author>|<total>  修改图书（admin）
  delete_book <id>         （admin）

  borrow <book_id>         借书（student：需登录且关联 student_id）
  borrow_with_days <book_id> <days> 借书并设置天数（student）
  return <book_id>         还书（student）

  borrows                  列出未归还（admin: 全部 / student: 仅本人）
  borrows_all              列出全部借阅记录（admin）
  overdue                  列出逾期（admin: 全部 / student: 仅本人）

  export_borrows <filename> [all]   导出借阅记录为 CSV（admin 可使用 all 导出全部）
  exit                     退出
""")

def parse_int(s, name="number"):
    try:
        return int(s)
    except:
        raise ValueError("{} 必须是整数".format(name))

def bootstrap_admin_if_needed():
    # 如果 users 表为空，提示创建第一个 admin，并自动登录
    rows = library.list_users()
    if len(rows) == 0:
        print("检测到系统当前没有用户，请创建第一个管理员账户。")
        while True:
            username = input("admin username: ").strip()
            if not username:
                print("用户名不能为空。")
                continue
            pwd = getpass.getpass("password: ")
            pwd2 = getpass.getpass("confirm password: ")
            if pwd != pwd2:
                print("两次密码不一致。")
                continue
            ok, msg = library.create_user(username, pwd, role="admin")
            print(msg)
            if ok:
                ok2, res = library.authenticate_user(username, pwd)
                if ok2:
                    global current_user
                    current_user = res
                    print("已自动登录为管理员: {}".format(current_user['username']))
                break

def login_flow():
    global current_user
    username = input("username: ").strip()
    pwd = getpass.getpass("password: ")
    ok, res = library.authenticate_user(username, pwd)
    if not ok:
        print(res)
        return
    current_user = res
    print("已登录: {} ({})".format(current_user['username'], current_user['role']))

def logout_flow():
    global current_user
    if current_user is None:
        print("当前未登录。")
        return
    print("已登出: {}".format(current_user['username']))
    current_user = None

def main_loop():
    init_db()
    library.ensure_db()
    bootstrap_admin_if_needed()
    print("学生图书管理系统 (SQLite) - 含用户与简单认证（兼容 Python 3.5）")
    help_text()
    while True:
        try:
            raw = input(">> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n退出")
            break
        if not raw:
            continue
        parts = raw.split()
        cmd = parts[0].lower()
        args = parts[1:]
        try:
            if cmd == "help":
                help_text()
            elif cmd == "login":
                login_flow()
            elif cmd == "logout":
                logout_flow()
            elif cmd == "change_password":
                if current_user is None:
                    print("请先登录。")
                    continue
                old = getpass.getpass("old password: ")
                new = getpass.getpass("new password: ")
                new2 = getpass.getpass("confirm new password: ")
                if new != new2:
                    print("两次新密码不一致。")
                    continue
                ok, msg = library.change_password(current_user["username"], old, new)
                print(msg)
            elif cmd == "create_user":
                if current_user is None or current_user["role"] != "admin":
                    print("此操作需要管理员权限。")
                    continue
                if len(args) < 3:
                    print("用法: create_user <username> <password> <role> [student_id]")
                    continue
                username = args[0]
                password = args[1]
                role = args[2]
                student_id = None
                if len(args) > 3:
                    student_id = parse_int(args[3], "student_id")
                ok, msg = library.create_user(username, password, role=role, student_id=student_id)
                print(msg)
            elif cmd == "list_users":
                if current_user is None or current_user["role"] != "admin":
                    print("此操作需要管理员权限。")
                    continue
                print_users()
            elif cmd == "delete_user":
                if current_user is None or current_user["role"] != "admin":
                    print("此操作需要管理员权限。")
                    continue
                if len(args) != 1:
                    print("用法: delete_user <user_id>")
                    continue
                uid = parse_int(args[0], "user_id")
                ok, msg = library.delete_user(uid)
                print(msg)
            elif cmd == "add_student":
                if current_user is None or current_user["role"] != "admin":
                    print("此操作需要管理员权限。")
                    continue
                if not args:
                    print("用法: add_student <name>")
                    continue
                name = " ".join(args)
                ok, msg = library.add_student(name)
                print(msg)
            elif cmd == "list_students":
                print_students()
            elif cmd == "search_students":
                if not args:
                    print("用法: search_students <query>")
                    continue
                rows = library.search_students(" ".join(args))
                print_students(rows)
            elif cmd == "update_student":
                if current_user is None or current_user["role"] != "admin":
                    print("此操作需要管理员权限。")
                    continue
                if len(args) < 2:
                    print("用法: update_student <id> <new_name>")
                    continue
                sid = parse_int(args[0], "student_id")
                new_name = " ".join(args[1:])
                ok, msg = library.update_student(sid, new_name)
                print(msg)
            elif cmd == "delete_student":
                if current_user is None or current_user["role"] != "admin":
                    print("此操作需要管理员权限。")
                    continue
                if len(args) != 1:
                    print("用法: delete_student <id>")
                    continue
                sid = parse_int(args[0], "student_id")
                ok, msg = library.delete_student(sid)
                print(msg)
            elif cmd == "add_book":
                if current_user is None or current_user["role"] != "admin":
                    print("此操作需要管理员权限。")
                    continue
                if not args:
                    print("用法: add_book <title>|<author>|<total>")
                    continue
                rest = " ".join(args)
                parts2 = rest.split("|")
                title = parts2[0].strip()
                author = parts2[1].strip() if len(parts2) > 1 else ""
                total = int(parts2[2]) if len(parts2) > 2 and parts2[2].strip().isdigit() else 1
                ok, msg = library.add_book(title, author, total)
                print(msg)
            elif cmd == "list_books":
                print_books()
            elif cmd == "search_books":
                if not args:
                    print("用法: search_books <query>")
                    continue
                rows = library.search_books(" ".join(args))
                print_books(rows)
            elif cmd == "update_book":
                if current_user is None or current_user["role"] != "admin":
                    print("此操作需要管理员权限。")
                    continue
                if len(args) < 2:
                    print("用法: update_book <id> <title>|<author>|<total>")
                    continue
                bid = parse_int(args[0], "book_id")
                rest = " ".join(args[1:])
                parts2 = rest.split("|")
                title = parts2[0].strip() if parts2[0].strip() else None
                author = parts2[1].strip() if len(parts2) > 1 and parts2[1].strip() else None
                total = None
                if len(parts2) > 2 and parts2[2].strip().isdigit():
                    total = int(parts2[2].strip())
                ok, msg = library.update_book(bid, title=title, author=author, total=total)
                print(msg)
            elif cmd == "delete_book":
                if current_user is None or current_user["role"] != "admin":
                    print("此操作需要管理员权限。")
                    continue
                if len(args) != 1:
                    print("用法: delete_book <id>")
                    continue
                bid = parse_int(args[0], "book_id")
                ok, msg = library.delete_book(bid)
                print(msg)
            elif cmd == "borrow":
                if current_user is None:
                    print("请先登录。")
                    continue
                if current_user["role"] != "student":
                    print("只有学生账户可以借书。")
                    continue
                if current_user["student_id"] is None:
                    print("你的用户尚未关联学生记录，无法借书（请联系管理员）。")
                    continue
                if len(args) != 1:
                    print("用法: borrow <book_id>")
                    continue
                bid = parse_int(args[0], "book_id")
                sid = current_user["student_id"]
                ok, msg = library.borrow_book(sid, bid)
                print(msg)
            elif cmd == "borrow_with_days":
                if current_user is None:
                    print("请先登录。")
                    continue
                if current_user["role"] != "student":
                    print("只有学生账户可以借书。")
                    continue
                if current_user["student_id"] is None:
                    print("你的用户尚未关联学生记录，无法借书。")
                    continue
                if len(args) != 2:
                    print("用法: borrow_with_days <book_id> <days>")
                    continue
                bid = parse_int(args[0], "book_id"); days = parse_int(args[1], "days")
                sid = current_user["student_id"]
                ok, msg = library.borrow_book(sid, bid, days=days)
                print(msg)
            elif cmd == "return":
                if current_user is None:
                    print("请先登录。")
                    continue
                if current_user["role"] != "student":
                    print("只有学生账户可以还书。")
                    continue
                if current_user["student_id"] is None:
                    print("你的用户尚未关联学生记录，无法还书。")
                    continue
                if len(args) != 1:
                    print("用法: return <book_id>")
                    continue
                bid = parse_int(args[0], "book_id")
                sid = current_user["student_id"]
                ok, msg = library.return_book(sid, bid)
                print(msg)
            elif cmd == "borrows":
                if current_user is None:
                    print("请先登录。")
                    continue
                if current_user["role"] == "admin":
                    print_borrows(all_flag=False, student_id=None)
                else:
                    if current_user["student_id"] is None:
                        print("你的用户尚未关联学生记录，无法查看借阅。")
                        continue
                    print_borrows(all_flag=False, student_id=current_user["student_id"])
            elif cmd == "borrows_all":
                if current_user is None or current_user["role"] != "admin":
                    print("此操作需要管理员权限。")
                    continue
                print_borrows(all_flag=True, student_id=None)
            elif cmd == "overdue":
                if current_user is None:
                    print("请先登录。")
                    continue
                if current_user["role"] == "admin":
                    print_overdue(student_id=None)
                else:
                    if current_user["student_id"] is None:
                        print("你的用户尚未关联学生记录，无法查看逾期。")
                        continue
                    print_overdue(student_id=current_user["student_id"])
            elif cmd == "export_borrows":
                if current_user is None:
                    print("请先登录。")
                    continue
                if len(args) < 1:
                    print("用法: export_borrows <filename> [all]")
                    continue
                filename = args[0]
                include_all = len(args) > 1 and args[1].lower() == "all"
                if include_all and (current_user is None or current_user["role"] != "admin"):
                    print("仅管理员可以导出全部记录。")
                    continue
                if current_user["role"] == "student" and not include_all:
                    temp_rows = library.list_borrows(show_all=True, student_id=current_user["student_id"])
                    import csv
                    headers = ["id", "student", "book", "borrow_date", "due_date", "return_date"]
                    with open(filename, "w", newline="", encoding="utf-8") as f:
                        writer = csv.writer(f)
                        writer.writerow(headers)
                        for r in temp_rows:
                            writer.writerow([r[h] for h in headers])
                    print("已导出到 {}".format(filename))
                else:
                    ok, msg = library.export_borrows_csv(filename, include_all=include_all)
                    print(msg)
            elif cmd == "exit":
                print("退出")
                break
            else:
                print("未知命令。输入 help 查看帮助。")
        except Exception as e:
            logger.exception("命令执行异常: %s", e)
            print("发生错误:", e)

if __name__ == "__main__":
    main_loop()