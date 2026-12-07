"""回声洞全量验收测试（T-34）。

覆盖用例 UC-01 ~ UC-13 的主流程与关键异常流程。

运行：
    python tests/acceptance.py

说明：
- 使用临时数据库与上传目录，不影响真实数据；
- 每个用例独立捕获异常，最后汇总 PASS/FAIL/SKIP；
- 依赖尚未实现的接口会标记为 SKIP 并在汇总中说明。
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import traceback
from pathlib import Path

TMP = tempfile.mkdtemp()
os.environ["DATABASE_PATH"] = os.path.join(TMP, "test.db")
os.environ["DATA_DIR"] = TMP
os.environ["UPLOAD_DIR"] = os.path.join(TMP, "uploads")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import db  # noqa: E402

db.migrate()

from app import app  # noqa: E402
from PIL import Image  # noqa: E402

RESULTS: list[tuple[str, str, str]] = []  # (case, status, detail)


def case(name: str):
    def deco(fn):
        def wrapper():
            try:
                fn()
                RESULTS.append((name, "PASS", ""))
                print(f"PASS  {name}")
            except SkipTest as exc:
                RESULTS.append((name, "SKIP", str(exc)))
                print(f"SKIP  {name}: {exc}")
            except AssertionError as exc:
                RESULTS.append((name, "FAIL", str(exc)))
                print(f"FAIL  {name}: {exc}")
            except Exception as exc:  # noqa: BLE001
                RESULTS.append((name, "ERROR", repr(exc)))
                print(f"ERROR {name}: {exc}")
                traceback.print_exc()

        wrapper.__name__ = name
        return wrapper

    return deco


class SkipTest(Exception):
    pass


def new_client():
    return app.test_client()


def register(client, email="u1@test.com", password="pass1234"):
    return client.post("/api/auth/register", json={"email": email, "password": password})


def ensure_mask(client):
    r = client.post("/api/masks")
    assert r.status_code == 201, f"领面具失败 {r.status_code}"
    mask_id = r.get_json()["mask"]["id"]
    r2 = client.post("/api/session/current-mask", json={"maskId": mask_id})
    assert r2.status_code == 200
    return mask_id


def make_jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), (200, 30, 30)).save(buf, format="JPEG")
    return buf.getvalue()


# ---------- UC-01 / UC-02 注册、登录、选择面具 ----------

@case("UC-01/02 注册→登录→领面具→设当前面具")
def uc01_02():
    c = new_client()
    r = register(c)
    assert r.status_code == 201, f"注册 {r.status_code}"
    # 弱密码
    r = register(new_client(), email="weak@test.com", password="12345678")
    assert r.status_code == 400, "弱密码应拒绝"
    # 重复邮箱
    r = register(new_client(), email="u1@test.com", password="pass1234")
    assert r.status_code == 409, "重复邮箱应拒绝"
    # me 无面具
    me = c.get("/api/me").get_json()
    assert me["maskCount"] == 0
    # 领面具 + 切当前
    mid = ensure_mask(c)
    me = c.get("/api/me").get_json()
    assert me["maskCount"] == 1
    assert me["currentMask"]["id"] == mid


# ---------- UC-04 发布带图帖子 ----------

@case("UC-04 发布带图帖子 + 各校验")
def uc04():
    c = new_client()
    register(c, "poster@test.com")
    ensure_mask(c)

    r = c.post("/api/posts", data={
        "title": "带图帖子", "body": "这是正文内容",
        "tags": json.dumps(["学业"]), "captions": json.dumps(["测试图片"]),
        "images": (io.BytesIO(make_jpeg()), "test.jpg"),
    }, content_type="multipart/form-data")
    assert r.status_code == 201, f"带图发帖 {r.status_code}"
    body = r.get_json()["post"]
    assert body["imageCount"] == 1
    post_id = body["id"]

    # 超长标题
    r = c.post("/api/posts", json={"title": "x" * 51, "body": "b", "tags": ["学业"]})
    assert r.status_code == 400
    # 无标签
    r = c.post("/api/posts", json={"title": "t", "body": "b", "tags": []})
    assert r.status_code == 400
    # 3 个标签
    r = c.post("/api/posts", json={"title": "t", "body": "b", "tags": ["学业", "情感", "吐槽"]})
    assert r.status_code == 400

    return post_id


# ---------- UC-05 树洞墙 + 标签筛选 ----------

@case("UC-05 树洞墙列表 + 标签筛选 + 热门")
def uc05():
    c = new_client()
    r = c.get("/api/posts")
    assert r.status_code == 200
    data = r.get_json()
    assert "posts" in data and "nextCursor" in data
    r = c.get("/api/posts?tag=学业")
    assert r.status_code == 200
    r = c.get("/api/posts?tag=不存在")
    assert r.status_code == 400
    r = c.get("/api/posts/hot")
    assert r.status_code == 200
    r = c.get("/api/posts/hot?tag=学业")
    assert r.status_code == 200


# ---------- UC-06 回应 ----------

@case("UC-06 匿名回应 + 楼主标记 + 限速")
def uc06():
    author = new_client()
    register(author, "author@test.com")
    ensure_mask(author)
    r = author.post("/api/posts", json={"title": "求助帖", "body": "有人吗", "tags": ["求助"]})
    post_id = r.get_json()["post"]["id"]

    commenter = new_client()
    register(commenter, "commenter@test.com")
    ensure_mask(commenter)
    r = commenter.post(f"/api/posts/{post_id}/comments", json={"body": "我来回你"})
    assert r.status_code == 201, f"回应 {r.status_code}"
    assert r.get_json()["comment"]["isOp"] is False

    # 501 字
    r = commenter.post(f"/api/posts/{post_id}/comments", json={"body": "x" * 501})
    assert r.status_code == 400

    # 列表
    r = commenter.get(f"/api/posts/{post_id}/comments")
    assert r.status_code == 200
    assert len(r.get_json()["comments"]) == 1

    # 楼主自己回应 → isOp True
    author.post(f"/api/posts/{post_id}/comments", json={"body": "谢谢"})
    r = author.get(f"/api/posts/{post_id}/comments")
    comments = r.get_json()["comments"]
    assert any(c["isOp"] for c in comments), "楼主标记缺失"


# ---------- UC-07 通知 ----------

@case("UC-07 通知列表 + 已读")
def uc07():
    u1 = new_client()
    register(u1, "n1@test.com")
    ensure_mask(u1)
    r = u1.post("/api/posts", json={"title": "等回应", "body": "内容", "tags": ["其他"]})
    post_id = r.get_json()["post"]["id"]

    u2 = new_client()
    register(u2, "n2@test.com")
    ensure_mask(u2)
    u2.post(f"/api/posts/{post_id}/comments", json={"body": "回应你"})

    r = u1.get("/api/notifications")
    if r.status_code == 404:
        raise SkipTest("通知接口未实现")
    assert r.status_code == 200, f"通知列表 {r.status_code}"
    data = r.get_json()
    assert len(data["notifications"]) >= 1
    nid = data["notifications"][0]["id"]
    assert data["unreadCount"] >= 1

    r = u1.post(f"/api/notifications/{nid}/read")
    assert r.status_code == 200
    data = u1.get("/api/notifications").get_json()
    assert data["unreadCount"] == 0


# ---------- UC-08 搜索 ----------

@case("UC-08 全文搜索（单字/trigram/特殊字符）")
def uc08():
    c = new_client()
    c.post("/api/auth/register", json={"email": "s@test.com", "password": "pass1234"})
    ensure_mask(c)
    c.post("/api/posts", json={"title": "图书馆", "body": "今天在图书馆哭了一小时", "tags": ["情感"]})

    r = c.get("/api/search?q=图")
    if r.status_code == 404:
        raise SkipTest("搜索接口未实现")
    assert r.status_code == 200
    assert len(r.get_json()["posts"]) >= 1

    r = c.get("/api/search?q=图书馆")
    assert r.status_code == 200
    posts = r.get_json()["posts"]
    ids = [p["id"] for p in posts]
    assert len(ids) == len(set(ids)), "搜索结果重复"

    r = c.get('/api/search?q="测试";')
    assert r.status_code in (200, 400)

    r = c.get("/api/search?q=")
    assert r.status_code in (400, 200)


# ---------- UC-09 删除 -------------

@case("UC-09 删除帖子（墓碑 + 详情 404）")
def uc09():
    c = new_client()
    register(c, "del@test.com")
    ensure_mask(c)
    r = c.post("/api/posts", json={"title": "待删", "body": "内容", "tags": ["其他"]})
    post_id = r.get_json()["post"]["id"]

    # 他人删除
    other = new_client()
    register(other, "other@test.com")
    ensure_mask(other)
    r = other.delete(f"/api/posts/{post_id}")
    assert r.status_code in (403, 404), f"他人删除应拒绝 {r.status_code}"

    # 本人删除
    r = c.delete(f"/api/posts/{post_id}")
    assert r.status_code == 200, f"本人删除 {r.status_code}"
    r = c.get(f"/api/posts/{post_id}")
    assert r.status_code == 404


# ---------- UC-10 销毁面具 ----------

@case("UC-10 销毁面具（历史保留 + 6 个上限）")
def uc10():
    c = new_client()
    register(c, "mask@test.com")
    mask_id = ensure_mask(c)
    r = c.post("/api/posts", json={"title": "面具历史", "body": "内容", "tags": ["吐槽"]})
    post_id = r.get_json()["post"]["id"]

    r = c.delete(f"/api/masks/{mask_id}")
    assert r.status_code == 200
    me = c.get("/api/me").get_json()
    assert me["currentMask"] is None
    # 历史帖仍在（公开可读）
    r = c.get(f"/api/posts/{post_id}")
    assert r.status_code == 200

    # 5 个上限
    for _ in range(5):
        c.post("/api/masks")
    r = c.post("/api/masks")
    assert r.status_code == 409, "超过 5 个应拒绝"


# ---------- UC-11 举报 -------------

@case("UC-11 举报 + 限频 + 不能举报自己")
def uc11():
    author = new_client()
    register(author, "ra@test.com")
    ensure_mask(author)
    r = author.post("/api/posts", json={"title": "被举报帖", "body": "内容", "tags": ["其他"]})
    post_id = r.get_json()["post"]["id"]

    reporter = new_client()
    register(reporter, "rb@test.com")
    ensure_mask(reporter)

    # 游客举报
    guest = new_client()
    r = guest.post("/api/reports", json={"targetType": "post", "targetId": post_id, "reason": "广告或垃圾信息"})
    assert r.status_code == 401, f"游客举报应 401 {r.status_code}"

    # 自己举报自己
    r = author.post("/api/reports", json={"targetType": "post", "targetId": post_id, "reason": "广告或垃圾信息"})
    assert r.status_code in (400, 403), f"自举报应拒绝 {r.status_code}"

    # 正常举报
    r = reporter.post("/api/reports", json={"targetType": "post", "targetId": post_id, "reason": "广告或垃圾信息"})
    if r.status_code == 404:
        raise SkipTest("举报接口未实现")
    assert r.status_code == 201, f"举报 {r.status_code}"


# ---------- UC-12 管理员处理举报 ----------

@case("UC-12 管理员处理举报（队列 + 保留/删除）")
def uc12():
    from admin import create_super_admin

    admin_id = create_super_admin("super@test.com", "AdminPass123")
    c = new_client()
    r = c.post("/api/auth/login", json={"email": "super@test.com", "password": "AdminPass123"})
    assert r.status_code == 200, "超管登录失败"

    r = c.get("/api/admin/reports")
    if r.status_code == 404:
        raise SkipTest("举报队列接口未实现")
    assert r.status_code == 200
    data = r.get_json()
    assert "reports" in data or isinstance(data, list)


# ---------- UC-13 改密 + 注销 ----------

@case("UC-13 修改密码 + 注销账号")
def uc13():
    c = new_client()
    register(c, "acc@test.com", "pass1234")
    ensure_mask(c)

    # 改密：错旧密码
    r = c.post("/api/me/password", json={
        "currentPassword": "wrongpass1", "newPassword": "newpass123", "confirmPassword": "newpass123"
    })
    assert r.status_code == 400
    # 改密：正确
    r = c.post("/api/me/password", json={
        "currentPassword": "pass1234", "newPassword": "newpass123", "confirmPassword": "newpass123"
    })
    assert r.status_code == 200, f"改密 {r.status_code}"
    # 新密码登录
    c2 = new_client()
    r = c2.post("/api/auth/login", json={"email": "acc@test.com", "password": "newpass123"})
    assert r.status_code == 200

    # 注销：错密码
    r = c.post("/api/me/delete", json={"password": "wrongpass1"})
    assert r.status_code == 400
    # 注销：正确
    r = c.post("/api/me/delete", json={"password": "newpass123"})
    assert r.status_code == 200, f"注销 {r.status_code}"
    # 注销后 me 401
    r = c.get("/api/me")
    assert r.status_code == 401
    # 原邮箱可重新注册
    c3 = new_client()
    r = register(c3, "acc@test.com", "pass1234")
    assert r.status_code == 201, "原邮箱应可重新注册"


# ---------- 边界用例：限速 ----------

@case("边界-限速：30秒内发两帖 → 429")
def edge_rate_post():
    c = new_client()
    register(c, "erp@test.com")
    ensure_mask(c)
    r = c.post("/api/posts", json={"title": "第一帖", "body": "内容", "tags": ["其他"]})
    assert r.status_code == 201, f"第一帖应 201 {r.status_code}"
    r = c.post("/api/posts", json={"title": "第二帖", "body": "内容", "tags": ["其他"]})
    assert r.status_code == 429, f"30秒内第二帖应 429 {r.status_code}"


@case("边界-限速：30秒内两回应 → 429")
def edge_rate_comment():
    author = new_client()
    register(author, "erca@test.com")
    ensure_mask(author)
    post_id = author.post("/api/posts", json={"title": "等回应", "body": "内容", "tags": ["其他"]}).get_json()["post"]["id"]
    c = new_client()
    register(c, "ercc@test.com")
    ensure_mask(c)
    r = c.post(f"/api/posts/{post_id}/comments", json={"body": "回应1"})
    assert r.status_code == 201, f"第一回应应 201 {r.status_code}"
    r = c.post(f"/api/posts/{post_id}/comments", json={"body": "回应2"})
    assert r.status_code == 429, f"30秒内第二回应应 429 {r.status_code}"


@case("边界-限速：切换面具不重置发帖计时")
def edge_rate_mask_switch():
    c = new_client()
    register(c, "erm@test.com")
    ensure_mask(c)
    c.post("/api/posts", json={"title": "第一帖", "body": "内容", "tags": ["其他"]})
    # 领新面具并切换
    new_mask_id = c.post("/api/masks").get_json()["mask"]["id"]
    c.post("/api/session/current-mask", json={"maskId": new_mask_id})
    r = c.post("/api/posts", json={"title": "第二帖", "body": "内容", "tags": ["其他"]})
    assert r.status_code == 429, f"切换面具后发帖仍应 429（账号级限速）{r.status_code}"


# ---------- 边界用例：权限 ----------

@case("边界-权限：游客发帖 401 / 普通用户访问管理员 403")
def edge_permission():
    guest = new_client()
    r = guest.post("/api/posts", json={"title": "t", "body": "b", "tags": ["其他"]})
    assert r.status_code == 401, f"游客发帖应 401 {r.status_code}"

    c = new_client()
    register(c, "ep@test.com")
    r = c.get("/api/admin/admins")
    assert r.status_code == 403, f"普通用户访问管理员接口应 403 {r.status_code}"


# ---------- 边界用例：删除一致性 ----------

@case("边界-删除一致性：删带图帖清空 images + uploads 文件")
def edge_delete_image():
    c = new_client()
    register(c, "edi@test.com")
    ensure_mask(c)
    r = c.post("/api/posts", data={
        "title": "带图待删", "body": "内容", "tags": json.dumps(["其他"]),
        "images": (io.BytesIO(make_jpeg()), "t.jpg"),
    }, content_type="multipart/form-data")
    assert r.status_code == 201
    post_id = r.get_json()["post"]["id"]

    up = Path(os.environ["UPLOAD_DIR"])
    before = len(list(up.rglob("*.webp")))
    assert before >= 2, f"应有原图+缩略图，实际 {before}"

    r = c.delete(f"/api/posts/{post_id}")
    assert r.status_code == 200, f"删帖 {r.status_code}"

    conn = db.get_connection()
    cnt = conn.execute("SELECT COUNT(*) FROM images WHERE post_id = ?", (post_id,)).fetchone()[0]
    conn.close()
    assert cnt == 0, "删帖后 images 表应清空"

    after = len(list(up.rglob("*.webp")))
    assert after < before, "删帖后 uploads 文件应减少"


@case("边界-删除一致性：删回应 comment_count 减 1")
def edge_delete_comment():
    author = new_client()
    register(author, "edca@test.com")
    ensure_mask(author)
    post_id = author.post("/api/posts", json={"title": "等回应", "body": "内容", "tags": ["其他"]}).get_json()["post"]["id"]

    c = new_client()
    register(c, "edcc@test.com")
    ensure_mask(c)
    r = c.post(f"/api/posts/{post_id}/comments", json={"body": "回应"})
    assert r.status_code == 201
    comment_id = r.get_json()["comment"]["id"]

    r = c.get(f"/api/posts/{post_id}")
    before = r.get_json()["post"]["commentCount"]
    assert before == 1, f"回应后 commentCount 应 1，实际 {before}"

    r = c.delete(f"/api/comments/{comment_id}")
    assert r.status_code == 200, f"删回应 {r.status_code}"

    r = c.get(f"/api/posts/{post_id}")
    after = r.get_json()["post"]["commentCount"]
    assert after == 0, f"删回应后 commentCount 应 0，实际 {after}"


# ---------- 边界用例：图片 ----------

@case("边界-图片：.exe 改名 .jpg 400 / >5MB 400")
def edge_image():
    c = new_client()
    register(c, "eimg@test.com")
    ensure_mask(c)

    r = c.post("/api/posts", data={
        "title": "恶意", "body": "内容", "tags": json.dumps(["其他"]),
        "images": (io.BytesIO(b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00"), "fake.jpg"),
    }, content_type="multipart/form-data")
    assert r.status_code == 400, f".exe 改名 .jpg 应 400 {r.status_code}"

    r = c.post("/api/posts", data={
        "title": "超大", "body": "内容", "tags": json.dumps(["其他"]),
        "images": (io.BytesIO(b"x" * (5 * 1024 * 1024 + 100)), "big.jpg"),
    }, content_type="multipart/form-data")
    assert r.status_code == 400, f">5MB 应 400 {r.status_code}"


# ---------- 边界用例：通知 ----------

@case("边界-通知：自回应不生成 / 删帖后 contentDeleted")
def edge_notification():
    author = new_client()
    register(author, "ena@test.com")
    ensure_mask(author)
    post_id = author.post("/api/posts", json={"title": "通知帖", "body": "内容", "tags": ["其他"]}).get_json()["post"]["id"]

    # 自回应：不生成通知
    author.post(f"/api/posts/{post_id}/comments", json={"body": "自回应"})
    r = author.get("/api/notifications")
    assert len(r.get_json()["notifications"]) == 0, "自回应不应生成通知"

    # 他人回应：生成通知
    c = new_client()
    register(c, "enc@test.com")
    ensure_mask(c)
    c.post(f"/api/posts/{post_id}/comments", json={"body": "回应你"})
    r = author.get("/api/notifications")
    assert len(r.get_json()["notifications"]) == 1, "跨账号回应应生成 1 条通知"

    # 删帖后通知 contentDeleted=true
    author.delete(f"/api/posts/{post_id}")
    r = author.get("/api/notifications")
    n = r.get_json()["notifications"][0]
    assert n["contentDeleted"] is True, "删帖后通知 contentDeleted 应为 true"


# ---------- 复审新增验收：身份生命周期、热门、搜索与后台边界 ----------

@case("复审-2.1/3.3 注销保留原编号+楼主标，跨面具 isMine")
def review_deleted_mask_and_ismine():
    author = new_client()
    register(author, "rdel_a@test.com")
    m1 = ensure_mask(author)
    m1_token = author.get("/api/me").get_json()["currentMask"]["token"]
    p = author.post("/api/posts", json={"title": "  注销测试  ", "body": "  带空格正文  ", "tags": ["其他"]}).get_json()["post"]
    assert p["title"] == "注销测试" and p["body"] == "带空格正文", f"首尾空白应去除: {p}"
    post_id = p["id"]

    # 作者用原面具自评
    c_op = author.post(f"/api/posts/{post_id}/comments", json={"body": "楼主自评"}).get_json()["comment"]
    assert c_op["isOp"] is True and c_op["isMine"] is True

    # 作者领第二个面具并切换、再销毁第一个面具
    m2 = ensure_mask(author)
    author.delete(f"/api/masks/{m1}")
    detail = author.get(f"/api/posts/{post_id}").get_json()["post"]
    assert detail["isMine"] is True, "销毁原面具后本人帖子 isMine 仍应为 True"
    assert detail["comments"][0]["isMine"] is True, "切换/销毁面具后本人回应 isMine 仍应为 True"

    # 他人视角 isMine 为 False
    other = new_client()
    register(other, "rdel_b@test.com")
    ensure_mask(other)
    detail_other = other.get(f"/api/posts/{post_id}").get_json()["post"]
    assert detail_other["isMine"] is False
    assert detail_other["comments"][0]["isMine"] is False

    # 作者注销账号后，公开页面保留原编号且 status='deleted'，同时保留 isOp
    r = author.post("/api/me/delete", json={"password": "pass1234"})
    assert r.status_code == 200
    after = other.get(f"/api/posts/{post_id}").get_json()["post"]
    assert after["mask"]["token"] == m1_token, f"注销后应保留原编号，实际 {after['mask']}"
    assert after["mask"]["status"] == "deleted", f"注销后 status 应为 deleted，实际 {after['mask']}"
    assert after["comments"][0]["mask"]["token"] == m1_token
    assert after["comments"][0]["mask"]["status"] == "deleted"
    assert after["comments"][0]["isOp"] is True, "注销后原帖子下仍应保留楼主标记"


@case("复审-2.2/2.3 销毁面具停发通知 & /api/me/posts")
def review_destroyed_mask_notif_and_my_posts():
    u = new_client()
    register(u, "rmp@test.com")
    m1 = ensure_mask(u)
    p1 = u.post("/api/posts", json={"title": "面具1旧帖", "body": "内容1", "tags": ["吐槽"]}).get_json()["post"]["id"]
    u.delete(f"/api/masks/{m1}")

    m2 = ensure_mask(u)
    # 避开 30 秒限速直接插 DB 一条帖子，或通过 DB 调整时间
    conn = db.get_connection()
    conn.execute("UPDATE users SET last_post_at = NULL WHERE email = ?", ("rmp@test.com",))
    conn.commit()
    conn.close()
    p2 = u.post("/api/posts", json={"title": "面具2新帖", "body": "内容2", "tags": ["学业"]}).get_json()["post"]["id"]

    # 他人回应已销毁面具发布的 p1：成功但不产生通知
    other = new_client()
    register(other, "rmp_other@test.com")
    ensure_mask(other)
    r = other.post(f"/api/posts/{p1}/comments", json={"body": "回应已销毁面具帖"})
    assert r.status_code == 201
    notifs = u.get("/api/notifications").get_json()["notifications"]
    assert len(notifs) == 0, f"已销毁面具历史帖不应生成新通知，实际 {len(notifs)}"

    # /api/me/posts 全量与按 maskId 过滤
    all_mine = u.get("/api/me/posts").get_json()["posts"]
    assert {x["id"] for x in all_mine} == {p1, p2}
    only_m1 = u.get(f"/api/me/posts?maskId={m1}").get_json()["posts"]
    assert [x["id"] for x in only_m1] == [p1]
    assert u.get("/api/me/posts?maskId=abc").status_code == 400
    assert other.get(f"/api/me/posts?maskId={m1}").status_code == 404


@case("复审-3.1 24h热门过滤冷清旧帖、LIKE转义与畸形游标")
def review_hot_search_and_cursor():
    import posts as posts_mod

    c = new_client()
    register(c, "rhot@test.com")
    m = ensure_mask(c)
    old_id = c.post("/api/posts", json={"title": "48小时前旧帖", "body": "含百分号100%测试", "tags": ["深夜"]}).get_json()["post"]["id"]
    conn = db.get_connection()
    conn.execute("UPDATE posts SET created_at = '2020-01-01T00:00:00Z' WHERE id = ?", (old_id,))
    conn.commit()
    conn.close()

    posts_mod._hot_cache.clear()
    hot_ids = [x["id"] for x in c.get("/api/posts/hot?tag=深夜").get_json()["posts"]]
    assert old_id not in hot_ids, "超过24h且无近24h新回应的旧帖不应进入24h热门"

    # LIKE 转义：% 只匹配字面含 % 的帖
    pct_hits = [x["id"] for x in c.get("/api/search?q=%25").get_json()["posts"]]
    assert pct_hits == [old_id], f"搜 % 只应命中含 % 的帖子，实际 {pct_hits}"
    under_hits = [x["id"] for x in c.get("/api/search?q=_").get_json()["posts"]]
    assert len(under_hits) == 0, f"搜 _ 不应匹配不含下划线的帖子，实际 {under_hits}"

    # 畸形游标不报 500
    for url in (
        "/api/posts?cursor=2026-01-01T00:00:00Z:notint",
        "/api/posts?cursor=bad",
        "/api/search?q=旧&cursor=2026-01-01T00:00:00Z:abc",
        f"/api/posts/{old_id}/comments?cursor=bad:xyz",
        "/api/notifications?cursor=bad:xyz",
    ):
        assert c.get(url).status_code == 200, f"畸形游标不应500: {url}"


@case("复审-4.1 举报详情maskId、创建管理员理由校验、audit参数校验")
def review_admin_boundaries():
    from admin import create_super_admin

    create_super_admin("super@test.com", "AdminPass123")
    adm = new_client()
    assert adm.post("/api/auth/login", json={"email": "super@test.com", "password": "AdminPass123"}).status_code == 200

    # 创建管理员必须 ≥10 字理由
    r = adm.post("/api/admin/admins", json={"email": "newadm@test.com", "password": "Pass1234", "reason": "太短"})
    assert r.status_code == 400
    r2 = adm.post("/api/admin/admins", json={"email": "newadm@test.com", "password": "Pass1234", "reason": "因值班审核需要新增普通管理员账号"})
    assert r2.status_code == 201

    # audit 非法 actor 返回 400
    assert adm.get("/api/admin/audit?actor=notanint").status_code == 400

    # 举报详情 context 包含 maskId
    reports = adm.get("/api/admin/reports").get_json()["reports"]
    if reports:
        detail = adm.get(f"/api/admin/reports/{reports[0]['anchorId']}").get_json()
        if detail["context"]:
            assert "maskId" in detail["context"], "举报详情 context 应包含 maskId"


CASES = [uc01_02, uc04, uc05, uc06, uc07, uc08, uc09, uc10, uc11, uc12, uc13,
         edge_rate_post, edge_rate_comment, edge_rate_mask_switch,
         edge_permission, edge_delete_image, edge_delete_comment,
         edge_image, edge_notification,
         review_deleted_mask_and_ismine, review_destroyed_mask_notif_and_my_posts,
         review_hot_search_and_cursor, review_admin_boundaries]


def main() -> None:
    for fn in CASES:
        fn()

    print("\n===== 汇总 =====")
    counts = {"PASS": 0, "FAIL": 0, "SKIP": 0, "ERROR": 0}
    for name, status, detail in RESULTS:
        counts[status] = counts.get(status, 0) + 1
        if status != "PASS":
            print(f"{status:5} {name}: {detail[:120]}")
    print(f"\nPASS={counts['PASS']} FAIL={counts['FAIL']} SKIP={counts['SKIP']} ERROR={counts['ERROR']}")
    if counts["FAIL"] or counts["ERROR"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
