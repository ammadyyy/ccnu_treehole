# 开发与整改任务清单

## 1. 数据库并发与公共工具模块

- [x] 1.1 在 `backend/db.py` 的 `get_connection` 中开启 `PRAGMA busy_timeout = 5000` 与 `PRAGMA journal_mode = WAL`，验证多连接并发读写场景下不再出现 `database is locked` 异常
- [x] 1.2 在 `backend/utils.py` 新增共享工具函数 `parse_cursor`（安全捕获 `ValueError`）和 `escape_like`（转义 `\`、`%`、`_` 配合 `ESCAPE '\'`），通过单元测试或 `tests/acceptance.py` 验证畸形游标与通配符字面匹配均按预期处理

## 2. 身份生命周期与个人历史内容模块

- [x] 2.1 在 `backend/posts.py`、`backend/comments.py`、`backend/notifications.py`、`backend/content.py` 中统一关联 `users.deleted_at`，当用户已注销时保留原 `mask.token` 并将 `mask.status` 映射为 `deleted`，前端共用 `maskLabel` 渲染为 `匿名者·xxxx · 已注销面具` 且保留原帖 `isOp`（「楼主」）标记；在 `tests/acceptance.py` 中补充注销账号后公开身份格式与 `isOp` 保留断言并验证通过
- [x] 2.2 在 `backend/comments.py` 的 `create_comment` 通知写入前增加 `m.status = 'active' AND u.status = 'active'` 校验，确保已销毁面具或已停用/注销账号的历史帖不再产生新通知；在 `tests/acceptance.py` 中补充销毁面具后他人回应不生成新通知的用例并验证通过
- [x] 2.3 在 `backend/posts.py` 新增 `GET /api/me/posts` 接口（鉴权、支持可选 `maskId` 校验与 `created_at + id` 游标分页），在 `tests/acceptance.py` 中补充查询本人全量及指定已销毁面具历史帖的验证用例并确保通过
- [x] 2.4 前端新增 `frontend/src/pages/MyPosts.tsx` 与 `/me/posts` 路由，修复 `Me.tsx` 中「我的帖子」跳转地址，并在 `Masks.tsx` 的「已销毁面具」分组增加查看及删除历史帖子入口；验证跨面具查看与删除历史帖流程正常
- [x] 2.5 同步更新 `docs/软件需求规格说明书-v0.5.md` 中的 FR-15、UC-13 与 FR-08，明确账号注销后历史内容显示格式为 `匿名者·xxxx · 已注销面具` 且保留「楼主」标记，检查文档与实现一致

## 3. 树洞墙、搜索与帖子详情模块

- [x] 3.1 修改 `backend/posts.py` 中 `_compute_hot` 过滤条件为仅纳入近 24 小时新发布或近 24 小时有新回应的公开帖子（不足 20 条不以老帖凑数），入库前对 `title` 和 `body` 执行 `strip()`，并在列表/搜索接入 `parse_cursor` 与 `escape_like`；在 `tests/acceptance.py` 补充冷清期 24 小时热门、短关键词 `%`/`_` 搜索与畸形游标验证用例并确保通过
- [x] 3.2 同步更新 `docs/软件需求规格说明书-v0.5.md` 中的 FR-08 与 UC-05，明确「24 小时最热」冷清期不足 20 条时如实返回或显示空状态，检查文档口径与实现一致
- [x] 3.3 在 `backend/posts.py`（`get_post`）与 `backend/comments.py`（`list_comments`、`create_comment`）中为登录用户返回 `isMine` 字段（按 `mask.user_id == current_user.id` 计算），并在 `tests/acceptance.py` 验证切换面具或销毁面具后本人回应 `isMine` 仍为真且他人查看为假
- [x] 3.4 修复 `frontend/src/pages/Home.tsx`、`PostDetail.tsx`、`Notifications.tsx` 中无限滚动的 `cursor` Hook 依赖重置缺陷，并在 `NewPost.tsx` 移除图片或卸载时调用 `URL.revokeObjectURL`；在多页数据（>20 条）下验证滚动翻页正常追加且不重置回第一页
- [x] 3.5 更新 `frontend/src/pages/PostDetail.tsx` 使用 `isMine` 控制本人帖子/回应的删除与举报按钮互斥显示，并增加 30 秒轮询检查新回应及「有 N 条新回应」提示条（点击增量加载不打断阅读位置）；通过双账号同时浏览与回应验证提示条与局部追加表现符合预期

## 4. 管理后台治理与隐私入口模块

- [x] 4.1 在 `backend/reports.py` 的 `report_detail` 返回 `context` 中补充被举报内容的 `maskId`；在 `backend/admin.py` 的 `create_admin` 增加 ≥10 字 `reason` 校验并对 `list_audit` 的非法 `actor` 参数返回 400；在 `backend/content.py` 接入 `parse_cursor` 与 `escape_like`；在 `tests/acceptance.py` 补充上述接口校验用例并验证通过
- [x] 4.2 前端新增 `frontend/src/pages/admin/AdminContent.tsx`（路由 `/admin/content`）并在 `AdminHome.tsx` 增加入口卡片，完整对接 `/api/admin/content` 筛选与管理员直接删除帖子交互；验证筛选已注销面具内容及删除写审计日志功能正常
- [x] 4.3 更新 `frontend/src/pages/admin/AdminReportDetail.tsx` 在被举报内容区域增加「查看账号映射」按钮并展示 `/api/admin/masks/:id/identity` 返回结果，在 `AdminAdmins.tsx` 创建管理员弹窗增加 ≥10 字理由提示与校验，在 `AdminAudit.tsx` 的 `ACTION_LABELS` 补全 `delete_post`、`delete_comment`、`view_deleted_mask` 中文名称；验证管理员查看已注销面具映射时在审计日志显示正确中文标签
- [x] 4.4 在 `frontend/src/components/Navbar.tsx`（或全站页脚）及 `Login.tsx`、`Register.tsx` 中补充 `/privacy` 隐私说明链接入口；验证游客与登录用户均可直接点击进入隐私说明页

## 5. 全量集成验证

- [x] 5.1 在仓库根目录执行 `python tests/acceptance.py`，验证全部既有与新增验收用例通过（0 FAIL / 0 ERROR / 0 SKIP）
- [x] 5.2 在 `frontend/` 目录执行 `npx tsc --noEmit` 与 `npm run build`，验证 TypeScript 类型检查与生产静态资源构建全部成功
- [x] 5.3 启动后端 `python backend/app.py` 同源托管构建产物，手动走通树洞墙滚动分页、24h 热门、详情页 30 秒新回应提示、个人「我的帖子」、后台内容管理与面具账号映射追溯闭环
