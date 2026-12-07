# 回声洞（ccnu_treehole）需求与设计复审报告

> 复审基准：[软件需求规格说明书 v0.5](软件需求规格说明书-v0.5.md) 与当前可运行 Demo 代码实现  
> 复审日期：2026-12-07  
> 文档用途：作为后续 OpenSpec 变更提案（Specs / Design / Tasks）的权威输入基线。

---

## 1. 复审结论摘要

当前 Demo 已完成账号与面具双层身份、发帖与 WebP 图片处理、树洞墙最新/24 小时热门/FTS5 中文搜索、单层匿名回应、站内通知、举报队列与两级管理员审计等核心主链路，验收测试基线完整，整体架构克制且工程闭环度高。

本次复审识别出 **5 项需业务确认的规格分歧/范围决策**（已通过两轮访谈确认）以及 **若干明确的功能缺口、代码 Bug 与常规边界加固项**。所有已确认事项均不扩大产品原始范围，旨在使代码实现、SRS 文档与演示体验完全对齐。

---

## 2. 已确认的业务决策（User Confirmed）

| 编号 | 决策主题 | 确认结论 | 影响范围与约束 |
|---|---|---|---|
| D-01 | 账号注销后的公开身份展示 | 保留原面具编号并附加「已注销」后缀（如 `匿名者·k7f2 · 已注销面具`），同时保留原帖下该用户的「楼主」标记（`isOp`） | 需修订 SRS FR-15 / UC-13（原文档为统一抹除编号仅显示「已注销面具」）；公开接口需关联 `users.deleted_at` 返回 `status='deleted'` 且保留原 `token`，前端统一渲染编号 + 已注销后缀，管理后台内容列表亦应保持一致 |
| D-02 | 面具销毁后历史帖的新回应通知 | 销毁面具后，该面具历史发布的帖子**不再产生新通知**（严格按 SRS FR-12 执行） | `backend/comments.py` 创建通知前需校验帖子所属面具 `status = 'active'` 且作者账号 `status = 'active'`；用户仍可通过个人中心/我的帖子主动查看历史帖 |
| D-03 | 「24 小时最热」榜单冷清期策略 | 仅展示**最近 24 小时内发布或收到过新回应**的帖子，有多少显示多少（不超过 20 条，冷清时允许少于 20 条或为空） | 需调整 `backend/posts.py` 热门查询条件，不再用超过 24 小时且零新互动的旧帖凑满 20 条；需同步在 SRS FR-08 中明确该筛选口径 |
| D-04 | SRS 已约定但未接通的功能缺口 | **全部按 SRS v0.5 补齐**，形成前后端完整闭环 | 补齐：1）`GET /api/me/posts` 与个人中心「我的帖子」/「已销毁面具历史帖查看删除」；2）详情页 30 秒新回应检测与非打断式「有 N 条新回应」提示；3）管理后台「内容管理」页面及举报详情「查看被举报人面具映射」入口；4）`/privacy` 隐私说明页入口与审计动作中文标签 |
| D-05 | 运行定位与安全水位 | **仅作课程演示 Demo**，只修复现有功能 Bug 与常规异常，不额外增加防暴破限流、防批量注册或反代改造 | 维持无邮箱验证码、无登录/注册/改密限速、无额外账号封禁与敏感词待审功能；不扩展超出 SRS v0.5 第 13 章范围的新需求 |

---

## 3. 常规技术默认方案与必改缺陷清单（无需额外确认）

以下问题为复审中通过代码核实的明确缺陷或常规工程实践，直接作为整改默认方案纳入后续实现：

### 3.1 必须修复的功能与交互 Bug

1. **无限滚动列表翻页重置 Bug**
   - **现状**：`frontend/src/pages/Home.tsx`、`frontend/src/pages/PostDetail.tsx`、`frontend/src/pages/Notifications.tsx` 均将 `cursor`（或 `commentCursor`）放入 `useCallback` 依赖，并由负责重置加载的 `useEffect` 监听该函数，导致滚动加载下一页更新 `cursor` 后会重新触发 `load(true)` 重置列表回第一页。
   - **方案**：将游标作为参数传入翻页加载函数（或使用 ref/独立 `loadMore` 回调），确保初始加载 `useEffect` 仅响应筛选条件/路由参数变化。

2. **详情页删除自己回应的权限判定错位**
   - **现状**：`frontend/src/pages/PostDetail.tsx` 使用 `c.mask.token === user?.currentMask?.token` 判断是否显示「删除」按钮，用户切换其他面具或销毁面具后，前端隐藏删除按钮并误显「举报」按钮，与 SRS FR-10 及后端按账号校验归属的逻辑不一致。
   - **方案**：由后端在详情/回应列表中（已登录态下）直接返回 `isMine` 布尔值（按 `mask.user_id == current_user.id` 计算），或前端对齐帖子作者逻辑比对名下全部面具；保留已登录用户对他人内容举报、对自己内容显示删除的准确互斥行为。

3. **公开接口缺失账号注销状态透传**
   - **现状**：`backend/account.py` 注销账号仅更新 `users.status` 与 `deleted_at`，而 `backend/posts.py`（列表、热门、详情、搜索）、`backend/comments.py`（创建/列表）、`backend/notifications.py`（列表）只读取 `masks.status`，导致已注销账号的历史内容仍按正常面具展示。
   - **方案**：公开接口统一关联 `users`，当 `u.deleted_at IS NOT NULL` 时将返回的面具 `status` 统一映射为 `'deleted'`（保留 `token`），前端各处 `maskLabel` 统一渲染为 `匿名者·xxxx · 已注销面具`（或按 D-01 统一后缀文案）。

4. **个人中心与管理后台前端缺口补全（对应 D-04）**
   - **我的帖子**：后端新增 `GET /api/me/posts`（支持 `maskId` 可选过滤及 `created_at + id` 游标分页），前端新增「我的帖子」页面并在 `Me.tsx` 正确跳转；`Masks.tsx` 的「已销毁面具」分组支持展开查看或跳转查看并删除该面具的历史帖子。
   - **详情页新回应轮询**：`PostDetail.tsx` 每 30 秒检查一次最新回应数/最新回应游标，发现新增时展示「有 N 条新回应」提示条，用户点击后增量加载，不打断当前阅读滚动位置。
   - **后台内容管理与面具映射**：新增 `/admin/content` 页面及 `AdminHome.tsx` 入口，对接 `backend/content.py` 已有接口（关键词搜索、类型与已注销面具筛选、直接删帖/删回应）；在 `backend/reports.py` 的举报详情 `context` 中补充被举报内容的 `maskId`，在 `AdminReportDetail.tsx` 增加「查看发帖/回帖面具账号映射」操作并展示 `GET /api/admin/masks/:id/identity` 返回结果。
   - **审计标签与隐私入口**：在 `AdminAudit.tsx` 的 `ACTION_LABELS` 补齐 `delete_post`、`delete_comment`、`view_deleted_mask`；在顶部导航/页脚或登录注册页增加 `/privacy`（隐私说明）入口。

5. **表单与媒体细节**
   - **文本首尾空白一致性**：`backend/posts.py` 对 `title` 和 `body` 在入库前统一 `strip()`（与长度校验口径一致）。
   - **预览对象内存释放**：`frontend/src/pages/NewPost.tsx` 在移除待上传图片或组件卸载时调用 `URL.revokeObjectURL` 释放预览 URL。

### 3.2 边界校验与稳定性加固（常规技术实践）

1. **畸形查询参数防 500 报错**
   - `backend/posts.py`（`list_posts`、`search` 的 `cursor`）、`backend/content.py`（`_parse_cursor`）、`backend/admin.py`（`list_audit` 的 `actor` 参数）中直接调用 `int()` 未捕获 `ValueError`，畸形参数会触发 500。统一改为捕获 `ValueError` 并安全忽略畸形游标或返回 `400 INVALID_PARAM`。
2. **SQL `LIKE` 通配符转义**
   - `backend/posts.py`（1–2 字短关键词搜索）和 `backend/content.py`（后台关键词筛选）在构造 `LIKE` 条件时，应对用户输入中的 `\`、`%`、`_` 进行转义并配合 `ESCAPE '\'`，避免输入 `%` 或 `_` 意外匹配全表。
3. **管理员创建操作审计理由对齐**
   - `backend/admin.py` 的 `create_admin` 接口应与 `disable` / `restore` / `reset_password` 保持一致，强制校验 `reason` 不少于 10 字（前端 `AdminAdmins.tsx` 同步校验），确保所有敏感管理动作的审计记录完整合规。
4. **SQLite 多线程并发防锁库**
   - `backend/db.py` 的 `get_connection` 在 `PRAGMA foreign_keys = ON` 之外补充 `PRAGMA busy_timeout = 5000` 及 `PRAGMA journal_mode = WAL`，防止 Waitress 多线程及前台 30 秒轮询并发写入时出现 `database is locked`。
5. **默认配置与范围边界声明**
   - `APP_ENV=demo` 下沿用轻量配置，不新增登录/注册/改密暴破限流、不新增敏感词拦截/待审流、不修改账号封禁逻辑、不引入反代 IP 头改造（严格维持 D-05 的 Demo 范围定位）。

---

## 4. 对现有文档与 OpenSpec 的后续建议

1. **SRS 文档同步修订建议**（`docs/软件需求规格说明书-v0.5.md`）：
   - 更新 FR-08（明确「24 小时最热」仅包含近 24h 新发布或有新回应的帖子，不足 20 条不以老帖凑数）。
   - 更新 FR-15 / UC-13 / FR-08（明确账号注销后历史内容显示格式为 `匿名者·xxxx · 已注销面具`，且保留原帖 `楼主` 标记）。
2. **OpenSpec 变更拆分建议**：
   - **Change 1（核心规范对齐与缺陷修复）**：修复注销面具状态透传、销毁面具停发通知、24h 热门筛选逻辑、前端翻页重置 Bug、删评权限 `isMine` 对齐、后端参数/LIKE/管理员理由/SQLite WAL 加固。
   - **Change 2（SRS 闭环补齐）**：补齐 `GET /api/me/posts` 与「我的帖子/已销毁面具历史帖」、详情页 30 秒新回应提示、后台内容管理页与举报详情查看面具映射入口、审计标签及隐私页入口。
