import { useQuery } from '@tanstack/react-query';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Link, useNavigate } from 'react-router-dom';
import { api } from './api';
import CustomerLink from './CustomerLink';

type DashboardData = {
  total_orders: number;
  total_customers: number;
  total_sales: string;
  breakfast_revenue: string;
  lunch_revenue: string;
  extra_revenue: string;
  total_bills_generated: number;
  total_billed_amount: string;
  total_excel_paid_amount: string;
  excel_paid_entries: number;
  total_outstanding_amount: string;
  unbilled_orders: number;
  unbilled_amount: string;
  charts: {
    daily_sales_trend: Array<{ date: string; orders: number; sales: string }>;
    monthly_revenue_trend: Array<{ month: string; sales: string; breakfast: string; lunch: string; extra: string }>;
    category_revenue: Array<{ category: string; value: string }>;
    top_customers: Array<{ customer_id: string; customer: string; customer_code: string; order_value: string; orders: number }>;
    billed_vs_unbilled_orders: Array<{ status: string; orders: number; amount: string }>;
  };
  alerts: {
    customers_with_dues: { count: number; amount: string; items: Array<{ customer_id: string; customer: string; customer_code: string; amount: string }> };
    unpaid_bills: {
      count: number;
      amount: string;
      items: Array<{
        bill_id: string;
        customer_id: string;
        order_id?: string;
        record_type: string;
        bill: string;
        order_reference: string;
        bill_date: string;
        customer: string;
        customer_code: string;
        bill_amount: string;
        paid_amount: string;
        balance_due: string;
        last_payment_date: string | null;
        days_outstanding: number;
        payment_status: string;
      }>;
    };
    orders_not_billed: { count: number; amount: string };
    daily_order_mismatches: { count: number; items: Array<{ reconciliation_date: string; difference: number }> };
    bills_pending_generation: { count: number; amount: string };
    unresolved_adjustments: { count: number };
  };
  recent_activity: Array<{ timestamp: string; type: string; description: string; amount: string | null }>;
};

const colors = ['#B85C38', '#D98250', '#78845A'];

function money(value: string | number | null | undefined): string {
  return `₹${Number(value || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
}

function ChartPanel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="panel analytics-card">
      <h2>{title}</h2>
      {children}
    </section>
  );
}

export default function DashboardPage() {
  const navigate = useNavigate();
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['dashboard'],
    queryFn: () => api<DashboardData>('/dashboard/'),
  });

  const kpis = data ? [
    { title: 'Total orders', value: data.total_orders, note: '' },
    { title: 'Total customers', value: data.total_customers, note: '' },
    { title: 'Total sales / order value', value: money(data.total_sales), note: '' },
    { title: 'Breakfast revenue', value: money(data.breakfast_revenue), note: '' },
    { title: 'Lunch revenue', value: money(data.lunch_revenue), note: '' },
    { title: 'Extra revenue', value: money(data.extra_revenue), note: '' },
    { title: 'Bills generated (G)', value: data.total_bills_generated, note: money(data.total_billed_amount) },
    { title: 'Paid amount (H)', value: money(data.total_excel_paid_amount), note: `${data.excel_paid_entries} entries marked PAID` },
    { title: 'Outstanding amount', value: money(data.total_outstanding_amount), note: '' },
    { title: 'Unbilled orders', value: data.unbilled_orders, note: 'Open billing', to: data.unbilled_orders > 0 ? '/billing' : undefined },
    { title: 'Unbilled amount', value: money(data.unbilled_amount), note: 'Open billing', to: data.unbilled_orders > 0 ? '/billing' : undefined },
  ] : [];

  function customerTick(props: { x?: number; y?: number; payload?: { value?: string }; index?: number }) {
    const item = props.index === undefined ? undefined : data?.charts.top_customers[props.index];
    return (
      <text
        x={props.x}
        y={props.y}
        dy={4}
        textAnchor="end"
        fill="#596574"
        fontSize={10}
        style={{ cursor: item ? 'pointer' : 'default' }}
        onClick={() => item && navigate(`/reports/customer/${item.customer_id}`)}
      >
        {props.payload?.value}
      </text>
    );
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <div className="eyebrow">{new Date().toLocaleDateString('en-IN', { dateStyle: 'full' }).toUpperCase()}</div>
          <h1>Business overview</h1>
          <p>Sales, billing, collections and daily activity.</p>
        </div>
        <button className="secondary" onClick={() => refetch()}>Refresh</button>
      </div>

      <aside className="dashboard-zero-order-note" role="note">
        <strong>Note:</strong> Some orders are listed in the excel data as <strong>Unbilled with ₹0 order value</strong>. These records still contain the customer&apos;s name and order date, even though no amount has been recorded. They have been retained for the owner&apos;s reference and visibility, so the owner is aware that these orders exist and can review them if needed. <strong>Example:</strong> Komal&apos;s order on 2026-07-06 has a ₹0.00 total and is marked NOT BILLED and UNPAID. Entries with no customer name are not included in this note even if they have the value in different categories.
      </aside>

      {error && <div className="alert" role="alert">{(error as Error).message}</div>}
      <div className="stats-grid owner-kpi-grid">
        {isLoading ? <div className="panel">Loading business metrics…</div> : kpis.map(({ title, value, note, to }) => {
          const content = <><div className="stat-top"><span>{title}</span></div><strong>{value}</strong>{note && <small>{note}</small>}</>;
          return to
            ? <Link className="stat-card stat-card-link" key={title} to={to}>{content}</Link>
            : <div className="stat-card" key={title}>{content}</div>;
        })}
      </div>

      {data && (
        <>
          <div className="analytics-grid">
            <ChartPanel title="Daily sales trend">
              <p className="analytics-card-subtitle">Orders from the last 30 days</p>
              <ResponsiveContainer width="100%" height={260}>
                <LineChart data={data.charts.daily_sales_trend}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="date" tick={{ fontSize: 10 }} />
                  <YAxis tick={{ fontSize: 10 }} />
                  <Tooltip formatter={(value) => money(String(value))} />
                  <Line type="monotone" dataKey="sales" name="Sales" stroke="#B85C38" strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </ChartPanel>
            <ChartPanel title="Monthly revenue trend">
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={data.charts.monthly_revenue_trend}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="month" tick={{ fontSize: 10 }} />
                  <YAxis tick={{ fontSize: 10 }} />
                  <Tooltip formatter={(value) => money(String(value))} />
                  <Legend />
                  <Bar dataKey="breakfast" stackId="sales" fill="#B85C38" />
                  <Bar dataKey="lunch" stackId="sales" fill="#D98250" />
                  <Bar dataKey="extra" stackId="sales" fill="#78845A" />
                </BarChart>
              </ResponsiveContainer>
            </ChartPanel>
            <ChartPanel title="Top 10 customers by order value">
              <ResponsiveContainer width="100%" height={300}>
                <BarChart data={data.charts.top_customers} layout="vertical" margin={{ left: 18 }}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis type="number" tick={{ fontSize: 10 }} />
                  <YAxis type="category" dataKey="customer" width={110} tick={customerTick} />
                  <Tooltip formatter={(value) => money(String(value))} />
                  <Bar dataKey="order_value" name="Order value" fill="#78845A" />
                </BarChart>
              </ResponsiveContainer>
            </ChartPanel>
            <ChartPanel title="Billed vs unbilled orders">
              <ResponsiveContainer width="100%" height={300}>
                <PieChart>
                  <Pie data={data.charts.billed_vs_unbilled_orders} dataKey="orders" nameKey="status" outerRadius={90} label>
                    {data.charts.billed_vs_unbilled_orders.map((entry, index) => (
                      <Cell key={entry.status} fill={colors[index]} />
                    ))}
                  </Pie>
                  <Tooltip />
                  <Legend />
                </PieChart>
              </ResponsiveContainer>
              {data.unbilled_orders > 0 && <Link className="analytics-drilldown" to="/billing">Review unbilled orders</Link>}
            </ChartPanel>
          </div>

          <section className="panel">
            <div className="panel-head"><div><h2>Important alerts</h2><p>Items that may need attention</p></div></div>
            <div className="dashboard-alert-grid">
              <AlertCard title="Customers with pending dues" count={data.alerts.customers_with_dues.count} detail={money(data.alerts.customers_with_dues.amount)} />
              <AlertCard title="Unpaid bills" count={data.alerts.unpaid_bills.count} detail={money(data.alerts.unpaid_bills.amount)} tone="danger" to="/unpaid-bills" />
              <AlertCard title="Orders not yet billed" count={data.alerts.orders_not_billed.count} detail={money(data.alerts.orders_not_billed.amount)} to={data.alerts.orders_not_billed.count > 0 ? '/billing' : undefined} />
              <AlertCard title="Daily order count mismatches" count={data.alerts.daily_order_mismatches.count} detail="Pending reconciliation" />
              <AlertCard title="Bills pending generation" count={data.alerts.bills_pending_generation.count} detail={money(data.alerts.bills_pending_generation.amount)} to={data.alerts.bills_pending_generation.count > 0 ? '/billing' : undefined} />
              <AlertCard title="Unresolved adjustments" count={data.alerts.unresolved_adjustments.count} detail="Requires review" />
            </div>
            {data.alerts.customers_with_dues.items.length > 0 && (
              <div className="due-list">
                <b>Customers with highest outstanding balances</b>
                {data.alerts.customers_with_dues.items.map((item) => (
                  <div key={item.customer_code}><span><CustomerLink customerId={item.customer_id}>{item.customer} · {item.customer_code}</CustomerLink></span><strong>{money(item.amount)}</strong></div>
                ))}
              </div>
            )}
          </section>

          <section className="panel unpaid-bills-panel">
            <div className="panel-head">
              <div><h2>Unpaid bills</h2><p>{data.alerts.unpaid_bills.count} unpaid bills / Excel entries · {money(data.alerts.unpaid_bills.amount)} outstanding</p></div>
              <Link className="secondary" to="/unpaid-bills">View all unpaid bills</Link>
            </div>
            {data.alerts.unpaid_bills.items.length ? (
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Date</th><th>Record</th><th>Bill / order reference</th><th>Customer</th><th>Billed</th><th>Paid</th><th>Balance due</th><th>Status</th></tr></thead>
                  <tbody>{data.alerts.unpaid_bills.items.map((bill) => (
                    <tr key={bill.bill_id}>
                      <td>{bill.bill_date}</td>
                      <td>{bill.record_type==='Workbook billed order'?'Excel row':'Invoice'}</td>
                      <td>{bill.record_type==='Workbook billed order'?bill.order_reference:bill.bill}</td>
                      <td><CustomerLink customerId={bill.customer_id}>{bill.customer} · {bill.customer_code}</CustomerLink></td>
                      <td>{money(bill.bill_amount)}</td>
                      <td>{money(bill.paid_amount)}</td>
                      <td><strong>{money(bill.balance_due)}</strong></td>
                      <td>{bill.payment_status}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            ) : <div className="empty">No unpaid bills.</div>}
          </section>

          <section className="panel">
            <div className="panel-head"><div><h2>Recent activity</h2><p>Latest orders, bills, payments and customer changes</p></div></div>
            {data.recent_activity.length ? (
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Time</th><th>Activity</th><th>Details</th><th>Amount</th></tr></thead>
                  <tbody>{data.recent_activity.map((activity, index) => (
                    <tr key={`${activity.timestamp}-${index}`}>
                      <td>{new Date(activity.timestamp).toLocaleString('en-IN')}</td>
                      <td>{activity.type}</td>
                      <td>{activity.description}</td>
                      <td>{activity.amount ? money(activity.amount) : '—'}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            ) : <div className="empty">No recent activity.</div>}
          </section>
        </>
      )}
    </>
  );
}

function AlertCard({ title, count, detail, tone, to }: { title: string; count: number; detail: string; tone?: 'danger'; to?: string }) {
  const content = (
    <>
      <span>{title}</span>
      <strong>{count}</strong>
      <small>{detail}</small>
    </>
  );
  const className = `dashboard-alert-card${tone ? ` ${tone}` : ''}${to ? ' dashboard-alert-link' : ''}`;
  return to ? <Link to={to} className={className}>{content}</Link> : <div className={className}>{content}</div>;
}
