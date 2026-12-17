"""密码重置邮件。生产环境仅通过加密 SMTP 投递。"""
from __future__ import annotations

import logging
import smtplib
import ssl
from concurrent.futures import ThreadPoolExecutor
from email.headerregistry import Address
from email.message import EmailMessage
from threading import BoundedSemaphore

import config
from config import Config

_workers = ThreadPoolExecutor(max_workers=3, thread_name_prefix="reset-mail")
_slots = BoundedSemaphore(24)
_log = logging.getLogger(__name__)


def available() -> bool:
    if not Config.SMTP_HOST:
        return config.is_dev()
    return bool(
        Config.SMTP_FROM
        and Config.SMTP_SECURITY in ("ssl", "starttls")
        and bool(Config.SMTP_USERNAME) == bool(Config.SMTP_PASSWORD)
    )


def _send_smtp(message: EmailMessage) -> None:
    context = ssl.create_default_context()
    server = (Config.SMTP_HOST, Config.SMTP_PORT)
    if Config.SMTP_SECURITY == "ssl":
        client = smtplib.SMTP_SSL(*server, timeout=10, context=context)
    else:
        client = smtplib.SMTP(*server, timeout=10)
    with client:
        if Config.SMTP_SECURITY == "starttls":
            client.starttls(context=context)
        if Config.SMTP_USERNAME:
            client.login(Config.SMTP_USERNAME, Config.SMTP_PASSWORD)
        client.send_message(message)


def _deliver(user_id: int, email: str, code: str, minutes: int) -> None:
    try:
        message = EmailMessage()
        message["From"] = Address(addr_spec=Config.SMTP_FROM or "demo@echohole.local")
        message["To"] = Address(addr_spec=email)
        message["Subject"] = "回声洞密码重置验证码"
        message.set_content(
            f"你的密码重置验证码是 {code}，{minutes} 分钟内有效。\n"
            "请勿向他人透露验证码。如果你没有申请重置密码，请忽略这封邮件。\n",
            cte="8bit",
        )
        if Config.SMTP_HOST:
            _send_smtp(message)
        elif config.is_dev():
            mailbox = Config.DATA_DIR / "mailbox"
            mailbox.mkdir(mode=0o700, exist_ok=True)
            (mailbox / f"reset-{user_id}.eml").write_bytes(message.as_bytes())
    except Exception as exc:
        # SMTP 异常可能包含收件人信息，不把原文或验证码写入日志。
        _log.error("密码重置邮件投递失败 (%s)", type(exc).__name__)


def send(user_id: int, email: str, code: str, minutes: int) -> None:
    if not Config.SMTP_HOST:
        _deliver(user_id, email, code, minutes)
        return
    # SMTP 网络往返不阻塞请求，也避免通过响应时间判断邮箱是否存在。
    if not _slots.acquire(blocking=False):
        _log.warning("密码重置邮件队列已满")
        return
    future = _workers.submit(_deliver, user_id, email, code, minutes)
    future.add_done_callback(lambda _: _slots.release())
