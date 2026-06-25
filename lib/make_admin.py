#!/usr/bin/env python3
# make_admin.py
# 用于在本地创建管理员账号或重置已有账号为管理员并设置新密码
# 使用方法: python make_admin.py

import getpass
import binascii
import sys
from db import get_conn
import library

def prompt(msg):
    try:
        return input(msg)
    except (EOFError, KeyboardInterrupt):
        print()
        sys.exit(1)

def main():
    print("管理员创建/重置脚本")
    username = prompt("管理员用户名 (username): ").strip()
    if not username:
        print("用户名不能为空")
        return
    pwd = getpass.getpass("密码 (password): ")
    pwd2 = getpass.getpass("确认密码: ")
    if pwd != pwd2:
        print("两次密码不一致")
        return
    # 检查是否已存在用户
    existing = library.get_user_by_username(username)
    if not existing:
        ok, msg = library.create_user(username, pwd, role="admin")
        if ok:
            print("管理员用户创建成功：", username)
        else:
            print("创建失败：", msg)
    else:
        # 已存在：直接把该用户提升为 admin 并重置密码（不需原密码）
        # 生成新 salt/hash 与更新 role
        salt = library._generate_salt()
        pwd_hash = library._hash_password(pwd, salt)
        salt_hex = binascii.hexlify(salt).decode("ascii")
        with get_conn() as conn:
            conn.execute("UPDATE users SET password_hash = ?, salt = ?, role = 'admin' WHERE username = ?",
                         (pwd_hash, salt_hex, username))
            conn.commit()
        print("已将用户 '{}' 提升为管理员并重置密码".format(username))

if __name__ == "__main__":
    main()