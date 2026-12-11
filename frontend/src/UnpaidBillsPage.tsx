import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from './api';
import InvoicePdfActions from './InvoicePdfActions';
import BillPaymentAction from './BillPaymentAction';
import CustomerLink from './CustomerLink';

type ReportRow = Record<string, string | number | null>;
type OutstandingReport = {
  summary: Record<string, string | number | null>;
  tables: Array<{ title: string; rows: ReportRow[] }>;
};

function localDate(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

function money(value: string | number | null | undefined): string {
  return `₹${Number(value || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
}

function text(value: string | number | null | undefined): string {
  return value === null || value === undefined || value === '' ? '—' : String(value);
}

function matchesSearch(row: ReportRow, search: string): boolean {
  const content = ['customer', 'customer_code', 'phone_number', 'area', 'address']
    .map((key) => String(row[key] || ''))
    .join(' ')
    .toLowerCase();
  return content.includes(search.toLowerCase());
}

export default function UnpaidBillsPage() {
  const [asOfDate, setAsOfDate] = useState(() => localDate(new Date()));
  const [customerSearch, setCustomerSearch] = useState('');
  const report = useQuery({
    queryKey: ['unpaid-bills', asOfDate],
    queryFn: () => api<OutstandingReport>(
      `/reports/?report_type=outstanding&to_date=${encodeURIComponent(asOfDate)}`,
    ),
  });

  const customerRows = useMemo(
    () => report.data?.tables.find((table) => table.title === 'Outstanding Report')?.rows || [],
    [report.data],
  );
  const billRows = useMemo(
    () => report.data?.tables.find((table) => table.title === 'Unpaid bill details')?.rows || [],
    [report.data],
  );
  const search = customerSearch.trim();
  const filteredCustomers = customerRows.filter((row) => matchesSearch(row, search));
  const filteredBills = billRows.filter((row) => matchesSearch(row, search));
  const filteredOutstanding = filteredBills.reduce(
    (total, row) => total + Number(row.balance_due || 0),
    0,
  );

  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Unpaid Bills</h1>
          <p>Customers with Excel rows marked BILLED and UNPAID, plus unpaid generated invoices.</p>
        </div>
      </div>

      <section className="panel unpaid-page-filters">
        <label>
          Outstanding as of
          <input type="date" value={asOfDate} onChange={(event) => setAsOfDate(event.target.value)} />
        </label>
        <label>
          Search customer
          <input
            type="search"
            value={customerSearch}
            onChange={(event) => setCustomerSearch(event.target.value)}
            placeholder="Name, customer ID, phone or area"
          />
        </label>
        <button className="secondary" type="button" onClick={() => report.refetch()}>Refresh</button>
      </section>

      {report.error && <div className="alert" role="alert">{(report.error as Error).message}</div>}
      {report.isLoading && <div className="panel">Loading unpaid bills…</div>}
      {report.data && (
        <>
          <div className="stats-grid owner-kpi-grid unpaid-kpis">
            <div className="stat-card"><span>Customers with dues</span><strong>{filteredCustomers.length}</strong></div>
            <div className="stat-card"><span>Open bills / Excel rows</span><strong>{filteredBills.length}</strong></div>
            <div className="stat-card"><span>Total outstanding</span><strong>{money(filteredOutstanding)}</strong></div>
          </div>

          <section className="panel unpaid-bills-panel">
            <div className="panel-head">
              <div><h2>Customers with outstanding balances</h2><p>Customer contact details and current account balance.</p></div>
            </div>
            <div className="table-wrap">
              <table>
                <thead><tr>
                  <th>Customer</th><th>Customer ID</th><th>Phone</th><th>Area</th><th>Address</th>
                  <th>Outstanding</th>
                  <th>0–30 days</th><th>31–60 days</th><th>61–89 days</th><th>90+ days</th>
                </tr></thead>
                <tbody>{filteredCustomers.length ? filteredCustomers.map((row) => (
                  <tr key={String(row.customer_id)}>
                    <td><CustomerLink customerId={String(row.customer_id)}>{text(row.customer)}</CustomerLink></td>
                    <td>{text(row.customer_code)}</td>
                    <td>{text(row.phone_number)}</td>
                    <td>{text(row.area)}</td>
                    <td>{text(row.address)}</td>
                    <td><strong>{money(row.outstanding)}</strong></td>
                    <td>{money(row.age_0_30)}</td>
                    <td>{money(row.age_31_60)}</td>
                    <td>{money(row.age_61_89)}</td>
                    <td>{money(row.age_90_plus)}</td>
                  </tr>
                )) : <tr><td className="empty" colSpan={10}>No customers with unpaid bills match this search.</td></tr>}</tbody>
              </table>
            </div>
          </section>

          <section className="panel unpaid-bills-panel">
            <div className="panel-head">
              <div><h2>Unpaid bill details</h2><p>Excel rows marked BILLED/UNPAID and unpaid generated invoices as of {asOfDate}.</p></div>
            </div>
            <div className="table-wrap">
              <table>
                <thead><tr>
                  <th>Bill / order date</th><th>Record</th><th>Bill / order reference</th><th>Customer</th><th>Customer ID</th>
                  <th>Phone</th><th>Area</th><th>Bill amount</th><th>Paid</th><th>Balance due</th>
                  <th>Last payment</th><th>Days outstanding</th><th>Status</th><th>Actions</th>
                </tr></thead>
                <tbody>{filteredBills.length ? filteredBills.map((row) => (
                  <tr key={String(row.bill_id || row.order_id)}>
                    <td>{text(row.bill_date)}</td>
                    <td>{text(row.record_type)}</td>
                    <td>{text(row.record_type === 'Workbook billed order' ? row.order_reference : row.bill)}</td>
                    <td><CustomerLink customerId={String(row.customer_id)}>{text(row.customer)}</CustomerLink></td>
                    <td>{text(row.customer_code)}</td>
                    <td>{text(row.phone_number)}</td>
                    <td>{text(row.area)}</td>
                    <td>{money(row.bill_amount)}</td>
                    <td>{money(row.paid_amount)}</td>
                    <td><strong>{money(row.balance_due)}</strong></td>
                    <td>{text(row.last_payment_date)}</td>
                    <td>{text(row.days_outstanding)}</td>
                    <td><span className="pill unpaid-status-pill">{text(row.payment_status)}</span></td>
                    <td>{row.record_type === 'Invoice' ? <div className="bill-table-actions"><InvoicePdfActions billId={String(row.bill_id)} billNumber={String(row.bill)}/><BillPaymentAction billId={String(row.bill_id)} billNumber={String(row.bill)} balanceDue={String(row.balance_due)} onRecorded={()=>{void report.refetch()}}/></div> : <span className="muted">From Excel</span>}</td>
                  </tr>
                )) : <tr><td className="empty" colSpan={14}>No unpaid bills match this search.</td></tr>}</tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </>
  );
}
