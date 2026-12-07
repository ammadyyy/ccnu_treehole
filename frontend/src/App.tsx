import { Link, Outlet, ScrollRestoration } from 'react-router-dom'
import Navbar from './components/Navbar'

/**
 * 应用布局：顶部导航 + 路由出口 + 页脚隐私入口 + 滚动位置恢复。
 * 使用 data router（createBrowserRouter）时，ScrollRestoration 自动保存/恢复
 * 树洞墙、通知、搜索等列表页的滚动位置。
 */
export default function App() {
  return (
    <div className="flex min-h-screen flex-col bg-gray-50">
      <ScrollRestoration />
      <Navbar />
      <main className="mx-auto w-full max-w-2xl flex-1 px-4 py-6">
        <Outlet />
      </main>
      <footer className="border-t border-gray-200 bg-white py-4 text-center text-xs text-gray-400">
        <Link to="/privacy" className="hover:text-gray-600 hover:underline">
          隐私说明
        </Link>
      </footer>
    </div>
  )
}
