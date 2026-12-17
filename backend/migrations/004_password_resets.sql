-- 每个账号仅保留最新一次申请。验证码仅存带密钥的摘要。
CREATE TABLE password_resets (
  user_id    INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  code_hash  TEXT NOT NULL,
  issued_at  TEXT NOT NULL,
  attempts   INTEGER NOT NULL DEFAULT 0
);

-- 改密（含找回密码）、注销或账号权限变动后，原验证码不再有效。
CREATE TRIGGER invalidate_password_reset
AFTER UPDATE OF password_hash, email, status, role ON users
BEGIN
  DELETE FROM password_resets WHERE user_id = NEW.id;
END;
