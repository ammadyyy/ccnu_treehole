# 变更提案：对齐 SRS v0.5 闭环与修复复审缺陷

## Why

根据《回声洞需求与设计复审报告》（[docs/requirements-review.md](../../../docs/requirements-review.md)），当前可运行 Demo 在核心匿名主链路之外，仍存在三类问题需要收敛：一是「账号注销后公开展示」「面具销毁停发通知」「24 小时最热榜单」与 SRS 存在逻辑分歧；二是 SRS 已约定的部分闭环（个人「我的帖子」与已销毁面具历史帖管理、详情页 30 秒新回应提示、后台内容管理与面具账号映射入口、隐私页入口）尚未在前端与接口间完全打通；三是无限滚动翻页重置、删评权限判定错位、畸形参数 500 报错及 SQLite 多线程锁库隐患影响了演示稳定性。

在不扩大课程演示 Demo 范围、不重构现有技术架构的前提下，本次变更统一对齐已确认的业务决策并补齐上述闭环与缺陷修复。

## What Changes

- **身份生命周期与个人内容管理**：
  - 公开接口关联用户注销状态，对已注销账号的历史帖子、回应、通知与后台内容列表保留原 `token` 并将状态标记为 `deleted`，前端统一展示为 `匿名者·xxxx · 已注销面具`，同时在原帖下保留「楼主」（`isOp`）标识。
  - 回应创建时校验帖子作者面具与账号均为有效状态，面具销毁后历史帖子不再生成新通知。
  - 新增 `GET /api/me/posts` 接口及前端「我的帖子」页面，同时在「我的面具」已销毁分组支持查看与删除历史帖子。
- **树洞墙、搜索与帖子详情交互修正**：
  - 「24 小时最热」榜单改为仅统计最近 24 小时内发布或收到过新回应的帖子，不足 20 条时不以无互动老帖凑数。
  - 修复树洞墙、搜索、帖子详情回应、通知列表在滚动加载下一页时因 Hook 依赖导致重置回第一页的缺陷。
  - 帖子详情回应列表向当前登录用户返回 `isMine`（按账号归属全部面具判定），支持在切换或销毁面具后仍可删除自己历史回应并准确互斥「举报」按钮。
  - 帖子详情页补齐 30 秒轮询检查新回应，发现新回应时以「有 N 条新回应」提示条增量加载，不打断当前阅读位置。
  - 修复发帖标题/正文入库去首尾空白一致性、`LIKE` 搜索 `%`/`_` 通配符未转义、游标畸形参数 `ValueError` 500 错误，以及新建帖子本地图片预览 URL 未释放的问题。
- **后台治理闭环与合规提示**：
  - 新增前端 `/admin/content` 内容管理页，对接已有内容搜索、筛选与管理员直删接口；在举报详情页补充被举报内容 `maskId` 返回与「查看账号映射」入口。
  - `POST /api/admin/admins` 创建普通管理员强制校验不少于 10 字的操作理由并与审计列表标签对齐；修复 `/api/admin/audit` 的 `actor` 非数字参数 500 问题。
  - 在公开导航/页脚与登录注册页补充 `/privacy` 隐私说明入口。
- **运行稳定性与文档同步**：
  - SQLite 连接层启用 `WAL` 日志模式与 `busy_timeout`，消除 Waitress 多线程并发写入锁库风险。
  - 同步更新 `docs/软件需求规格说明书-v0.5.md` 中已确认修订的口径（D-01 注销面具展示、D-03 24h 热门冷清期规则），并补充验收测试覆盖。
  - **边界声明**：维持课程演示 Demo 定位，本变更**不新增**登录/注册/改密防暴破限流、邮箱验证码、敏感词待审、账号封禁解封及反向代理 IP 改造。

## Capabilities

### New Capabilities
- `mask-identity-lifecycle`: 规范面具销毁后通知拦截、账号注销后历史内容保留原编号并标注已注销面具（含保留 `isOp`）、以及账号名下全量/已销毁面具历史帖查询与管理能力。
- `treehole-feed-and-posts`: 规范 24 小时最热榜单活跃筛选口径、无限滚动游标分页稳定性、短关键词搜索通配符转义与畸形参数防护、详情页 30 秒新回应非打断提醒及跨面具删评权限校验。
- `moderation-and-admin-console`: 规范管理后台内容管理前端闭环、举报详情查看被举报人面具映射、创建普通管理员 10 字理由审计约束、审计动作中文标签及隐私说明公开入口。

### Modified Capabilities
<!-- 当前 openspec/specs/ 下尚无既有主规范文件，上述能力均以新增能力规格定义基线 -->

## Impact

- **后端模块**：`backend/db.py`、`backend/posts.py`、`backend/comments.py`、`backend/notifications.py`、`backend/content.py`、`backend/reports.py`、`backend/admin.py`。
- **前端页面与路由**：`frontend/src/router.tsx`、`frontend/src/lib/types.ts`、`frontend/src/pages/Home.tsx`、`frontend/src/pages/PostDetail.tsx`、`frontend/src/pages/Notifications.tsx`、`frontend/src/pages/Me.tsx`、`frontend/src/pages/Masks.tsx`、`frontend/src/pages/NewPost.tsx`、新增 `MyPosts.tsx` 与 `admin/AdminContent.tsx`，以及 `admin/AdminHome.tsx`、`admin/AdminReportDetail.tsx`、`admin/AdminAdmins.tsx`、`admin/AdminAudit.tsx`、`components/Navbar.tsx`。
- **文档与测试**：`docs/软件需求规格说明书-v0.5.md`、`tests/acceptance.py`。
