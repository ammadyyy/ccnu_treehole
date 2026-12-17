"""普通账号通过注册邮箱找回密码，无需登录。"""
from __future__ import annotations

import hmac
import re
import secrets
from contextlib import closing
from datetime import datetime, timedelta

from flask import Blueprint, jsonify, request
from werkzeug.security import generate_password_hash

import auth
import db
import reset_mail
from config import Config
from utils import UTC, utcnow

bp = Blueprint("password_reset", __name__)

CODE_MINUTES = 10
RESEND_SECONDS = 60
MAX_ATTEMPTS = 5


def _digest(user_id: int, issued_at: str, code: str) -> str:
    payload = f"password-reset:{user_id}:{issued_at}:{code}".encode()
    return hmac.digest(Config.SECRET_KEY.encode(), payload, "sha256").hex()


def _cutoff(seconds: int) -> str:
    return (datetime.now(UTC) - timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fields() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)}


@bp.post("/api/auth/forgot-password")
def forgot_password():
    email = _fields().get("email", "").strip().lower()
    if not auth.is_valid_email(email):
        return auth._error("INVALID_EMAIL", "邮箱格式不正确", 400)
    if not reset_mail.available():
        return auth._error("MAIL_UNAVAILABLE", "找回密码服务暂不可用，请联系管理员", 503)

    # 未注册、非普通用户和冷却期内的请求均返回相同结果。
    with closing(db.get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        user = conn.execute(
            "SELECT u.id FROM users u LEFT JOIN password_resets r ON r.user_id = u.id "
            "WHERE u.email = ? AND u.status = 'active' AND u.role = 'user' "
            "AND (r.issued_at IS NULL OR r.issued_at <= ?)",
            (email, _cutoff(RESEND_SECONDS)),
        ).fetchone()
        if not user:
            return jsonify(ok=True)

        code = f"{secrets.randbelow(1_000_000):06d}"
        now = utcnow()
        conn.execute(
            "INSERT INTO password_resets(user_id, code_hash, issued_at) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET code_hash = excluded.code_hash, "
            "issued_at = excluded.issued_at, attempts = 0",
            (user["id"], _digest(user["id"], now, code), now),
        )

    reset_mail.send(user["id"], email, code, CODE_MINUTES)
    return jsonify(ok=True)


def _invalid_code():
    return auth._error("INVALID_RESET_CODE", "验证码无效或已过期，请检查或重新获取", 400)


@bp.post("/api/auth/reset-password")
def reset_password():
    data = _fields()
    email = data.get("email", "").strip().lower()
    code = data.get("code", "").strip()
    password = data.get("newPassword", "")
    if not auth.is_valid_email(email) or not re.fullmatch(r"[0-9]{6}", code):
        return _invalid_code()
    if not auth.is_valid_password(password):
        return auth._error("WEAK_PASSWORD", "新密码至少 8 位，需同时包含字母和数字", 400)

    with closing(db.get_connection()) as conn, conn:
        reset = conn.execute(
            "SELECT r.* FROM password_resets r JOIN users u ON u.id = r.user_id "
            "WHERE u.email = ? AND u.status = 'active' AND u.role = 'user' "
            "AND r.issued_at > ? AND r.attempts < ?",
            (email, _cutoff(CODE_MINUTES * 60), MAX_ATTEMPTS),
        ).fetchone()
        if not reset:
            return _invalid_code()

        user_id = reset["user_id"]
        digest = _digest(user_id, reset["issued_at"], code)
        if not hmac.compare_digest(digest, reset["code_hash"]):
            conn.execute(
                "UPDATE password_resets SET attempts = attempts + 1 "
                "WHERE user_id = ? AND code_hash = ? AND attempts < ?",
                (user_id, reset["code_hash"], MAX_ATTEMPTS),
            )
            return _invalid_code()

        # 哈希计算放在写事务之前。按原摘要原子消费，防止重发、改密或并发提交后复用。
        new_hash = generate_password_hash(password, method="pbkdf2:sha256")
        consumed = conn.execute(
            "DELETE FROM password_resets WHERE user_id = ? AND code_hash = ? "
            "AND issued_at > ? AND attempts < ?",
            (user_id, digest, _cutoff(CODE_MINUTES * 60), MAX_ATTEMPTS),
        )
        if not consumed.rowcount:
            return _invalid_code()
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, user_id))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))

    return jsonify(ok=True)
