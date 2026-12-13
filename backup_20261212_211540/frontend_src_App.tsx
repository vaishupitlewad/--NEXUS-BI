import { useState } from 'react'
import { LayoutDashboard, ChartNoAxesCombined, ShoppingCart, Users, BrainCircuit, Settings, Search, Bell, Menu, TrendingUp, TrendingDown, DollarSign, Package, ArrowUpRight } from 'lucide-react'
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip, CartesianGrid, BarChart, Bar } from 'recharts'
import './App.css'

const salesData = [
  { month: 'Jan', revenue: 12000, profit: 7200 },
  { month: 'Feb', revenue: 18000, profit: 11000 },
  { month: 'Mar', revenue: 15000, profit: 9000 },
  { month: 'Apr', revenue: 24000, profit: 15000 },
  { month: 'May', revenue: 21000, profit: 13000 },
  { month: 'Jun', revenue: 30000, profit: 19000 },
  { month: 'Jul', revenue: 27000, profit: 17000 },
]

const transactions = [
  { id: '#NX-2041', customer: 'Olivia Martin', product: 'Premium Plan', amount: '$2,400', status: 'Completed' },
  { id: '#NX-2042', customer: 'Jackson Lee', product: 'Business Suite', amount: '$1,850', status: 'Pending' },
  { id: '#NX-2043', customer: 'Isabella Chen', product: 'Enterprise Plan', amount: '$3,200', status: 'Completed' },
  { id: '#NX-2044', customer: 'William Kim', product: 'Starter Plan', amount: '$950', status: 'Completed' },
]

function App() {
  const [active, setActive] = useState('Overview')
  const [sidebarOpen, setSidebarOpen] = useState(true)

  const navItems = [
    { name: 'Overview', icon: LayoutDashboard },
    { name: 'Analytics', icon: ChartNoAxesCombined },
    { name: 'Sales', icon: ShoppingCart },
    { name: 'Customers', icon: Users },
    { name: 'AI Analyst', icon: BrainCircuit },
  ]

  return (
    <div className="app-shell">
      <aside className={`sidebar ${sidebarOpen ? '' : 'collapsed'}`}>
        <div className="brand">
          <div className="brand-icon"><ChartNoAxesCombined size={23} /></div>
          {sidebarOpen && <span>NEXUS<span className="brand-light">BI</span></span>}
        </div>
        <p className="nav-label">WORKSPACE</p>
        <nav>
          {navItems.map(item => (
            <button key={item.name} className={`nav-item ${active === item.name ? 'active' : ''}`} onClick={() => setActive(item.name)}>
              <item.icon size={19} />
              {sidebarOpen && <span>{item.name}</span>}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <button className="nav-item"><Settings size={19} />{sidebarOpen && <span>Settings</span>}</button>
          <div className="user-card">
            <div className="avatar">VP</div>
            {sidebarOpen && <div><strong>Vaishnavi P.</strong><small>Administrator</small></div>}
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <button className="icon-button" onClick={() => setSidebarOpen(!sidebarOpen)}><Menu size={21} /></button>
          <div className="breadcrumb">Workspace <span>/</span> <strong>{active}</strong></div>
          <div className="top-actions">
            <div className="search-box"><Search size={17} /><input placeholder="Search anything..." /></div>
            <button className="icon-button notification"><Bell size={20} /><i /></button>
            <div className="avatar">VP</div>
          </div>
        </header>

        <section className="content">
          <div className="welcome-row">
            <div><p className="eyebrow">BUSINESS INTELLIGENCE PLATFORM</p><h1>{active === 'Overview' ? 'Business Overview' : active}</h1><p className="subtitle">Track performance, discover insights, and make smarter decisions.</p></div>
            <button className="date-button">Last 7 months <span>⌄</span></button>
          </div>

          <div className="demo-banner">ⓘ Demonstration dashboard — sample data only. Connect your business data source for live analytics.</div>

          <div className="stats-grid">
            <Stat title="Total Revenue" value="$84,254" change="+12.8%" positive icon={<DollarSign />} />
            <Stat title="Total Profit" value="$32,420" change="+8.2%" positive icon={<TrendingUp />} />
            <Stat title="Total Orders" value="2,845" change="+5.4%" positive icon={<Package />} />
            <Stat title="Customers" value="1,249" change="-2.1%" positive={false} icon={<Users />} />
          </div>

          <div className="charts-grid">
            <div className="panel revenue-panel">
              <div className="panel-heading"><div><h3>Revenue Analytics</h3><p>Revenue and profit performance</p></div><span className="live-tag">● SAMPLE DATA</span></div>
              <div className="chart-legend"><span><i className="legend-revenue" /> Revenue</span><span><i className="legend-profit" /> Profit</span></div>
              <ResponsiveContainer width="100%" height={270}>
                <AreaChart data={salesData}>
                  <defs><linearGradient id="revenueFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#8b5cf6" stopOpacity={0.28} /><stop offset="95%" stopColor="#8b5cf6" stopOpacity={0} /></linearGradient></defs>
                  <CartesianGrid stroke="#252b40" strokeDasharray="4 4" vertical={false} />
                  <XAxis dataKey="month" stroke="#777f98" tickLine={false} axisLine={false} />
                  <YAxis stroke="#777f98" tickLine={false} axisLine={false} tickFormatter={v => `$${v / 1000}k`} />
                  <Tooltip contentStyle={{ background: '#171c2d', border: '1px solid #343b54', borderRadius: 10 }} />
                  <Area type="monotone" dataKey="revenue" stroke="#9b7bff" strokeWidth={3} fill="url(#revenueFill)" />
                  <Area type="monotone" dataKey="profit" stroke="#35c6b0" strokeWidth={2} fill="transparent" />
                </AreaChart>
              </ResponsiveContainer>
            </div>

            <div className="panel">
              <div className="panel-heading"><div><h3>Sales Performance</h3><p>Monthly sales overview</p></div><span className="more">•••</span></div>
              <ResponsiveContainer width="100%" height={300}>
                <BarChart data={salesData}>
                  <CartesianGrid stroke="#252b40" strokeDasharray="4 4" vertical={false} />
                  <XAxis dataKey="month" stroke="#777f98" tickLine={false} axisLine={false} />
                  <YAxis stroke="#777f98" tickLine={false} axisLine={false} />
                  <Tooltip contentStyle={{ background: '#171c2d', border: '1px solid #343b54', borderRadius: 10 }} />
                  <Bar dataKey="revenue" fill="#8b5cf6" radius={[5, 5, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="bottom-grid">
            <div className="panel transactions-panel">
              <div className="panel-heading"><div><h3>Recent Transactions</h3><p>Latest business activity</p></div><button className="view-button">View all <ArrowUpRight size={15} /></button></div>
              <div className="table-wrap"><table><thead><tr><th>TRANSACTION</th><th>CUSTOMER</th><th>PRODUCT</th><th>AMOUNT</th><th>STATUS</th></tr></thead>
                <tbody>{transactions.map(t => <tr key={t.id}><td>{t.id}</td><td>{t.customer}</td><td>{t.product}</td><td className="amount">{t.amount}</td><td><span className={`status ${t.status.toLowerCase()}`}>{t.status}</span></td></tr>)}</tbody>
              </table></div>
            </div>
            <div className="panel insight-panel">
              <div className="ai-heading"><div className="ai-icon"><BrainCircuit size={21} /></div><div><h3>AI Business Insights</h3><p>Intelligence preview</p></div></div>
              <div className="insight-highlight"><span>✦ INSIGHT</span><p>Revenue shows an upward trend in the sample dataset. Review monthly performance to identify growth opportunities.</p></div>
              <button className="ai-button" onClick={() => setActive('AI Analyst')}>Explore AI Analyst <ArrowUpRight size={16} /></button>
            </div>
          </div>
          <footer>© 2026 NEXUS BI · Smart Data. Smarter Decisions.</footer>
        </section>
      </main>
    </div>
  )
}

function Stat({ title, value, change, positive, icon }: { title: string; value: string; change: string; positive: boolean; icon: React.ReactNode }) {
  return <div className="stat-card"><div className="stat-top"><span>{title}</span><div className="stat-icon">{icon}</div></div><h2>{value}</h2><div className={`stat-change ${positive ? 'positive' : 'negative'}`}>{positive ? <TrendingUp size={14} /> : <TrendingDown size={14} />}{change}<span> vs last period</span></div></div>
}

export default App
