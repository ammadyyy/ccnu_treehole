# 技术设计方案

## Context

本项目为课程设计校园匿名树洞「回声洞」，采用前后端分离开发、生产由 Waitress 单实例同源托管的轻量架构：后端基于 Flask + 原生 SQLite（`backend/db.py` 每次请求创建短连接，启用 `PRAGMA foreign_keys = ON`）+ FTS5 `trigram` 全文索引；前端基于 Vite + React 19 + TypeScript + React Router 7 + Tailwind CSS 4，通过 httpOnly Cookie 维护服务端会话。

关于本次变更的业务背景与范围，见 [proposal.md](proposal.md) 及各能力规格文件（`specs/*/spec.md`）。本设计严格保留现有技术栈与数据库表结构，不引入新中间件、不新增数据库迁移表，仅在现有接口、SQL 查询、前端页面与 SRS 文档层面做闭环补齐与缺陷修复。

## Goals / Non-Goals

**Goals:**
- 按复审确认决议修复身份状态透传（D-01）、销毁面具停发通知（D-02）、24 小时热门活跃筛选（D-03）及个人/后台闭环（D-04）。
- 根除前端无限滚动重置、删评权限错位、畸形参数 500 报错、`LIKE` 通配符绕过及 SQLite 多线程锁库问题。
- 抽取共享工具（安全游标解析、`LIKE` 转义、统一面具载荷构造），保持代码简洁、无重复逻辑。

**Non-Goals:**
- 不改变课程 Demo 运行定位（D-05）：不新增登录/注册/改密限流、邮箱验证码、敏感词拦截/待审、账号封禁解封及反向代理可信 IP 头处理。
- 不修改现有数据库核心 Schema 或破坏已有 19 个验收测试用例的接口契约主路径。

## Decisions

### 1. 已注销账号面具状态的传递方式（保留 `token` + 动态映射 `status`）
- **决策**：保持 `masks.status` 仅表达面具自身生命周期（`active | destroyed`），在公开接口（`posts.py`、`comments.py`、`notifications.py`）和后台内容接口（`content.py`）查询中统一 `JOIN users u ON m.user_id = u.id`，当 `u.deleted_at IS NOT NULL` 时在返回 JSON 的 `mask.status` 中映射为 `'deleted'`，同时**保留原始 `m.token`**。前端各处共用统一的 `maskLabel(token, status)` 辅助函数：
  - `status === 'deleted'` → `${token} · 已注销面具`
  - `status === 'destroyed'` → `${token} · 已销毁面具`
  - `status === 'active'` → `${token}`
- **备选方案与取舍**：
  - *备选 A*：在 `account.py` 注销账号时直接把 `masks.status` 更新为 `'deleted'`。放弃原因是 `001_init.sql` 与 SRS 6.3 定义 `masks.status` 为 `active | destroyed`，且改写 `masks.status` 会丢失面具此前是否曾被手动销毁的状态；动态关联 `users.deleted_at` 无需数据迁移且对历史数据立即生效。
- **补充**：`content.py` 当前在 `author_deleted_at` 为真时将 `mask.token` 替换为 `"已注销面具"`，将改为保留原 `r["mask_token"]` 并返回 `status: "deleted"` 与 `deleted: True`，与公开侧 D-01 保持一致。

### 2. 回应归属与删除权限判定（服务端返回 `isMine`）
- **决策**：在 `GET /api/posts/<id>` 与 `GET /api/posts/<id>/comments` 中通过可选鉴权 `auth.current_user()` 读取当前登录用户 ID；在查询 SQL 中附带 `m.user_id AS mask_user_id`，对每条回应计算 `"isMine": bool(current_user and r["mask_user_id"] == current_user["id"])`（未登录恒为 `false`）；同样可在 `get_post` 的 `post` 对象中直接返回 `"isMine"`（替代前端再额外请求 `/api/masks` 判断 `isAuthor`）。
- **备选方案与取舍**：
  - *备选 A*：让前端在 `PostDetail.tsx` 用 `/api/masks` 返回的列表同时比对帖子和每一条评论的 `token`。放弃原因是多了一次额外请求，且未来若调整匿名策略会暴露前端耦合；服务端直接返回 `isMine` 布尔值，不暴露任何用户 ID 或其他面具关联，且完美支持「切换面具或销毁面具后依然能删除历史回应，且不误显举报按钮」。

### 3. 销毁面具后的通知生成控制
- **决策**：在 `backend/comments.py` 的 `create_comment` 中，查询帖子作者时增加条件 `m.status = 'active' AND u.status = 'active'`（关联 `users` 表）：
  ```sql
  SELECT m.user_id AS author_id
  FROM posts p
  JOIN masks m ON p.mask_id = m.id
  JOIN users u ON m.user_id = u.id
  WHERE p.id = ? AND m.status = 'active' AND u.status = 'active'
  ```
  仅当查询到有效 `author_id` 且 `author_id != g.user["id"]` 时写入通知。
- **理由**：零额外表字段开销，同时覆盖「面具已销毁」与「作者账号已停用/已注销」两种无需打扰的场景。

### 4. 「24 小时最热」冷清期过滤口径与缓存
- **决策**：保持 `HOT_CACHE_TTL = 300`（5 分钟 SWR 进程内缓存，全站 + 7 标签共 8 份），将 `backend/posts.py` 中 `_compute_hot` 的筛选条件从 `p.status = 'published'` 调整为：
  ```sql
  p.status = 'published'
  AND (
    p.created_at >= ?
    OR EXISTS (SELECT 1 FROM comments c2 WHERE c2.post_id = p.id AND c2.created_at >= ?)
  )
  ```
  排序仍保持 `ORDER BY hot_count DESC, p.created_at DESC, p.id DESC LIMIT 20`。
- **理由**：与 D-03 完全吻合——近期新帖即便暂时 0 回复也有机会进入 24 小时榜单，超过 24 小时的老帖只有收到新回应才重新上榜，彻底避免冷清期老帖倒序霸榜。

### 5. 无限滚动稳定性与详情页 30 秒新回应提示
- **无限滚动修复**：在 `Home.tsx`、`PostDetail.tsx`、`Notifications.tsx` 中，将游标状态从 `useCallback`/`useEffect` 的初始化依赖中剥离。具体模式：
  - 使用独立函数 `fetchPage(cursorParam: string | null, reset: boolean)`；
  - 筛选/搜索/路由 ID 变化时在 `useEffect` 内直接调用 `fetchPage(null, true)`；
  - `IntersectionObserver` 触发加载更多时读取当前 `cursor` 调用 `fetchPage(cursor, false)`（配合 `loadingMoreRef` 锁防止重入）。
- **详情页新回应轮询**：在 `PostDetail.tsx` 增加 30 秒定时器（复用 `Navbar` / `AdminHome` 的 `setInterval` + `visibilitychange`/窗口聚焦模式，仅当页面可见且未在加载时执行）：
  - 请求 `GET /api/posts/<id>/comments?cursor=<lastLoadedCursor>`（当最后一页已全部加载且无 `commentCursor` 时，若以当前最后一条回应的 `createdAt:id` 作为探测游标，可精准获知新增条数 `res.comments.length`，且可缓存探测结果；若用户尚未滚动到底部，则提示文案或仅通过轻量对比 `GET /api/posts/<id>` 返回的 `commentCount` 差值展示「有 N 条新回应」）。
  - **具体采用**：每 30 秒调用 `GET /api/posts/<id>` 校验 `commentCount`（同时同步刷新帖子存在性），当最新 `commentCount > loadedOrKnownCount` 且差值 `N > 0` 时，在回应区顶部/输入区上方显示「有 N 条新回应，点击加载」提示条；用户点击后，若当前无未翻完的 `commentCursor`，则从最后一条已加载回应的 `createdAt:id` 作为游标请求 `/comments?cursor=...` 增量追加并滚至新回应处；若本来还有未加载分页，则提示点击直接触发加载或提示已更新总数，不强制重置当前滚动位置。

### 6. `GET /api/me/posts` 与个人/后台闭环接口
- **`GET /api/me/posts`**：
  - 鉴权：`@auth.login_required`。
  - 查询参数：可选 `maskId`（整数，校验非法值返回 400）与 `cursor`（`created_at:id`）。
  - 逻辑：查询 `posts p JOIN masks m ON p.mask_id = m.id WHERE m.user_id = ? AND p.status = 'published'`（若传 `maskId` 追加 `AND p.mask_id = ?`），按 `created_at DESC, id DESC` 游标分页（每页 20 条），返回卡片结构复用 `posts.py` 卡片构造器。
  - 前端接入：新增 `/me/posts` 页面（复用卡片样式并直接提供「删除」按钮 + 二次确认），`Me.tsx` 的「我的帖子」指向 `/me/posts`；`Masks.tsx` 的「已销毁面具」分组增加「查看历史帖（N）」展开或跳转到 `/me/posts?maskId=<id>` 管理并删除。
- **后台内容管理与举报详情面具映射**：
  - `backend/reports.py` 的 `report_detail` 在返回 `context` 时补充 `"maskId": p["mask_id"]` / `c["mask_id"]`，`AdminReportDetail.tsx` 在被举报内容区块增加「查看账号映射」按钮，点击后请求 `GET /api/admin/masks/:maskId/identity` 并以弹窗/折叠卡片展示账号邮箱（含注销快照）、注册时间、最后登录时间/IP/UA 及名下全部面具。
  - 新增前端路由 `/admin/content`（`AdminContent.tsx`），在 `AdminHome.tsx` 导航卡片增加入口，完整对接 `GET /api/admin/content`（关键词、`filter`、`deletedMask`、`range` 游标分页）和 `POST /api/admin/content/:id/delete`。
  - `AdminAudit.tsx` 的 `ACTION_LABELS` 补齐 `delete_post`、`delete_comment`、`view_deleted_mask`；`Navbar.tsx`（或 `App.tsx` 页脚）及 `Login.tsx` / `Register.tsx` 底部增加 `/privacy` 隐私说明链接。

### 7. 公共参数防护、SQLite 并发与工具抽取
- **抽取共享工具（`backend/utils.py`）**：
  - `parse_cursor(raw: str | None) -> tuple[str | None, int | None]`：校验两段格式且对 ID 做 `int()` 转换并捕获 `ValueError`，统一替换 `posts.py`、`comments.py`、`notifications.py`、`content.py` 中的重复解析逻辑；
  - `escape_like(q: str) -> str`：转义 `\`、`%`、`\_`，配合 SQL `LIKE ? ESCAPE '\'` 供 `posts.py` 与 `content.py` 复用。
- **`admin.py`**：`list_audit` 对 `actor` 参数校验合法整数，非数字返回 `400 INVALID_PARAM`；`create_admin` 增加 `len(reason.strip()) < 10` 校验并返回 `400 REASON_REQUIRED`，前端 `AdminAdmins.tsx` 对创建弹窗同步校验 10 字理由。
- **`db.py`**：`get_connection` 增加 `conn.execute("PRAGMA busy_timeout = 5000")` 与 `conn.execute("PRAGMA journal_mode = WAL")`（非内存库且可写时生效，消除 Waitress 多线程下潜在 `database is locked`）。

## Risks / Trade-offs

- **SRS 原文冲突需同步修订** → 在 `tasks.md` 显式列出更新 `docs/软件需求规格说明书-v0.5.md`（修订 FR-08 热门口径与 FR-15/UC-13 已注销面具展示格式），确保验收基准文档与代码一致。
- **详情页 30 秒轮询叠加 Waitress 并发写入** → `GET /api/posts/<id>` 为纯只读查询，配合 SQLite `WAL` 模式允许读写并发无阻塞，不会引发锁表。
- **删评后旧通知或已有删除测试的兼容性** → `isMine` 为新增只读布尔字段，不改变既有接口字段结构与状态码，现有 `tests/acceptance.py` 19 个用例保持向后兼容，同时可在 `tasks.md` 中补充针对新规则的测试用例。
