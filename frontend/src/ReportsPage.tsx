import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { API_BASE_URL, api, getToken } from './api';
import CustomerLink from './CustomerLink';

type ReportType =
  | 'daily'
  | 'monthly'
  | 'billing'
  | 'bill_timeline'
  | 'payments'
  | 'outstanding'
  | 'statement'
  | 'closing';

type ReportColumn = { key: string; label: string };
type ReportTable = {
  title: string;
  columns: ReportColumn[];
  rows: Array<Record<string, string | number | null> & { customer_id?: string }>;
};
type ReportData = {
  title: string;
  summary: Record<string, string | number | null>;
  tables: ReportTable[];
};
type Customer = { id: string; name: string; customer_code: string; display_name: string };
type CustomerResponse = Customer[] | { results: Customer[] };

const reportOptions: Array<{ value: ReportType; label: string }> = [
  { value: 'daily', label: 'Daily Business Report' },
  { value: 'monthly', label: 'Monthly Sales Report' },
  { value: 'billing', label: 'Billing Report' },
  { value: 'bill_timeline', label: 'Bill Payment Timeline' },
  { value: 'payments', label: 'Payment Collection Report' },
  { value: 'outstanding', label: 'Outstanding Report' },
  { value: 'statement', label: 'Customer Account Statement' },
  { value: 'closing', label: 'Month Closing Report' },
];

const countSummaryKeys = new Set([
  'bills',
  'bills_generated',
  'customers',
  'orders',
  'payments',
  'pending_orders',
  'reconciliation_mismatches',
  'unpaid_bills',
]);

function localDate(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

function monthStart(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), 1);
}

function summaryValue(key: string, value: string | number | null): string {
  if (value === null || value === undefined || value === '') return '—';
  if (countSummaryKeys.has(key)) {
    const count = Number(value);
    if (Number.isFinite(count)) return count.toLocaleString('en-IN');
  }
  return moneyOrText(value);
}

function moneyOrText(value: string | number): string {
  if (typeof value === 'string' && value.includes(' to ')) return value;
  if (typeof value === 'string' && !/^-?\d+(\.\d+)?$/.test(value)) return value;
  return `₹${Number(value).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
}

export default function ReportsPage() {
  const today = localDate(new Date());
  const [reportType, setReportType] = useState<ReportType>('daily');
  const [fromDate, setFromDate] = useState(today);
  const [toDate, setToDate] = useState(today);
  const [customer, setCustomer] = useState('');
  const [customerSearch, setCustomerSearch] = useState('');
  const [customerDropdownOpen, setCustomerDropdownOpen] = useState(false);
  const [paymentStatus, setPaymentStatus] = useState('ALL');
  const [downloadError, setDownloadError] = useState('');
  const [downloading, setDownloading] = useState(false);

  const customers = useQuery({
    queryKey: ['report-customer-list'],
    queryFn: () => api<CustomerResponse>('/customers/?page_size=1000&ordering=name'),
  });
  const customerRows = useMemo(
    () => (customers.data ? (Array.isArray(customers.data) ? customers.data : customers.data.results) : []),
    [customers.data],
  );
  const searchTerms = customerSearch.toLowerCase().split(/\s+/).filter(Boolean);
  const matchingCustomers = customerRows.filter((item) => {
    const customerDetails = `${item.name} ${item.display_name} ${item.customer_code}`.toLowerCase();
    return searchTerms.every((term) => customerDetails.includes(term));
  });
  const customerLookup = useMemo(() => {
    const byId = new Map(customerRows.map((item) => [item.id, item]));
    const byNameAndCode = new Map(customerRows.map((item) => [`${item.name}::${item.customer_code}`, item]));
    return { byId, byNameAndCode };
  }, [customerRows]);
  const parameters = useMemo(() => {
    const query = new URLSearchParams({ report_type: reportType, from_date: fromDate, to_date: toDate });
    if (customer) query.set('customer', customer);
    if (reportType === 'billing' || reportType === 'bill_timeline') query.set('payment_status', paymentStatus);
    return query;
  }, [reportType, fromDate, toDate, customer, paymentStatus]);
  const report = useQuery({
    queryKey: ['report', parameters.toString()],
    queryFn: () => api<ReportData>(`/reports/?${parameters.toString()}`),
    enabled: reportType !== 'statement' || Boolean(customer),
  });
  const dateRangeValid = !fromDate || !toDate || fromDate <= toDate;
  const canGenerate = dateRangeValid && (reportType !== 'statement' || Boolean(customer));

  function findCustomer(row: Record<string, string | number | null> & { customer_id?: string }): Customer | undefined {
    if (row.customer_id) {
      const found = customerLookup.byId.get(String(row.customer_id));
      if (found) return found;
    }
    const name = String(row.customer || row.customer_name || '');
    const code = String(row.customer_code || '');
    return customerLookup.byNameAndCode.get(`${name}::${code}`)
      || customerRows.find((item) => item.name === name || item.display_name === name);
  }

  function choosePreset(preset: 'today' | 'yesterday' | 'this-month' | 'previous-month') {
    const now = new Date();
    if (preset === 'today') {
      setFromDate(localDate(now));
      setToDate(localDate(now));
    } else if (preset === 'yesterday') {
      const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
      setFromDate(localDate(yesterday));
      setToDate(localDate(yesterday));
    } else if (preset === 'this-month') {
      setFromDate(localDate(monthStart(now)));
      setToDate(localDate(now));
    } else {
      const previousMonth = new Date(now.getFullYear(), now.getMonth() - 1, 1);
      setFromDate(localDate(previousMonth));
      setToDate(localDate(new Date(now.getFullYear(), now.getMonth(), 0)));
    }
  }

  async function download(format: 'csv' | 'xlsx' | 'pdf') {
    setDownloadError('');
    if (!canGenerate) {
      setDownloadError('Choose a customer for the statement and a valid date range before exporting.');
      return;
    }
    setDownloading(true);
    try {
      const query = new URLSearchParams(parameters);
      query.set('file_format', format);
      const headers = new Headers();
      const token = getToken();
      if (token) headers.set('Authorization', `Bearer ${token}`);
      const response = await fetch(`${API_BASE_URL}/reports/export/?${query.toString()}`, { headers });
      if (!response.ok) {
        const data = await response.json().catch(() => null) as { detail?: string } | null;
        throw new Error(data?.detail || `Report export failed (${response.status}).`);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `${report.data?.title || 'report'}.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      setDownloadError((error as Error).message);
    } finally {
      setDownloading(false);
    }
  }

  return (
    <>
      <div className="page-heading">
        <div><h1>Reports</h1><p>Filter, review, export and print business reports.</p></div>
      </div>
      <section className="panel report-filters">
        <label>
          Report
          <select value={reportType} onChange={(event) => setReportType(event.target.value as ReportType)}>
            {reportOptions.map((option) => <option value={option.value} key={option.value}>{option.label}</option>)}
          </select>
        </label>
        <label className="customer-dropdown-label">
          Search customer
          <div className="customer-combobox">
            <input
              role="combobox"
              aria-expanded={customerDropdownOpen}
              aria-controls="report-customer-options"
              aria-autocomplete="list"
              value={customerSearch}
              onFocus={() => setCustomerDropdownOpen(true)}
              onBlur={() => setCustomerDropdownOpen(false)}
              onChange={(event) => {
                setCustomerSearch(event.target.value);
                setCustomer('');
                setCustomerDropdownOpen(true);
              }}
              placeholder="Choose a customer or search by name / ID"
            />
            {customerDropdownOpen && (
              <div id="report-customer-options" className="customer-option-list" role="listbox">
                <button
                  type="button"
                  role="option"
                  aria-selected={!customer}
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => {
                    setCustomer('');
                    setCustomerSearch('');
                    setCustomerDropdownOpen(false);
                  }}
                >
                  All customers
                </button>
                {matchingCustomers.map((item) => (
                  <button
                    type="button"
                    role="option"
                    aria-selected={customer === item.id}
                    key={item.id}
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => {
                      setCustomer(item.id);
                      setCustomerSearch(`${item.display_name || item.name} · ${item.customer_code}`);
                      setCustomerDropdownOpen(false);
                    }}
                  >
                    {item.display_name || item.name} · {item.customer_code}
                  </button>
                ))}
                {!matchingCustomers.length && <div className="customer-option-empty">No matching customers.</div>}
              </div>
            )}
          </div>
        </label>
        {(reportType === 'billing' || reportType === 'bill_timeline') && (
          <label>
            Payment status
            <select value={paymentStatus} onChange={(event) => setPaymentStatus(event.target.value)}>
              <option value="ALL">All statuses</option>
              <option value="PAID">Paid</option>
              <option value="PARTIAL">Partially paid</option>
              <option value="UNPAID">Unpaid</option>
              {reportType === 'billing' && <option value="UNBILLED">Not yet billed</option>}
            </select>
          </label>
        )}
        <div className="report-date-fields">
          <label>From<input type="date" value={fromDate} onChange={(event) => setFromDate(event.target.value)} /></label>
          <label>To<input type="date" value={toDate} onChange={(event) => setToDate(event.target.value)} /></label>
        </div>
        <div className="report-preset-buttons">
          <button type="button" className="secondary" onClick={() => choosePreset('today')}>Today</button>
          <button type="button" className="secondary" onClick={() => choosePreset('yesterday')}>Yesterday</button>
          <button type="button" className="secondary" onClick={() => choosePreset('this-month')}>This month</button>
          <button type="button" className="secondary" onClick={() => choosePreset('previous-month')}>Previous month</button>
        </div>
      </section>

      <div className="report-actions">
        <button className="primary" type="button" disabled={!canGenerate||report.isFetching} onClick={() => report.refetch()}>
          {report.isFetching ? 'Generating…' : 'Generate report'}
        </button>
        <button className="secondary" type="button" disabled={downloading||!canGenerate} onClick={() => download('pdf')}>PDF</button>
        <button className="secondary" type="button" disabled={downloading||!canGenerate} onClick={() => download('xlsx')}>Excel</button>
        <button className="secondary" type="button" disabled={downloading||!canGenerate} onClick={() => download('csv')}>CSV</button>
        <button className="secondary" type="button" onClick={() => window.print()}>Print</button>
      </div>
      {downloadError && <div className="alert" role="alert">{downloadError}</div>}
      {!dateRangeValid && <div className="alert" role="alert">The start date must be on or before the end date.</div>}
      {reportType === 'statement' && !customer && (
        <div className="alert info-alert">Select a customer to view their account statement.</div>
      )}
      {report.error && <div className="alert" role="alert">{(report.error as Error).message}</div>}
      {report.isLoading && reportType !== 'statement' && <div className="panel">Loading report…</div>}
      {report.data && (
        <div className="report-output">
          <section className="panel report-summary">
            <div className="panel-head"><div><h2>{report.data.title}</h2><p>{fromDate} to {toDate}</p></div></div>
            <div className="report-summary-grid">
              {Object.entries(report.data.summary).map(([key, value]) => (
                <div className="report-summary-item" key={key}>
                  <small>{key.replaceAll('_', ' ')}</small>
                  <strong>{summaryValue(key, value)}</strong>
                </div>
              ))}
            </div>
          </section>
          {report.data.tables.map((table) => (
            <section className="panel report-table-panel" key={table.title}>
              <h2>{table.title}</h2>
              <div className="table-wrap">
                <table>
                  <thead><tr>{table.columns.map((column) => <th key={column.key}>{column.label}</th>)}</tr></thead>
                  <tbody>
                    {table.rows.length ? table.rows.map((row, index) => (
                      <tr key={index}>{table.columns.map((column) => {
                        const value = String(row[column.key] ?? '—');
                        const customer = (column.key === 'customer' || column.key === 'customer_name') ? findCustomer(row) : undefined;
                        return (
                          <td key={column.key}>
                            {customer
                              ? <CustomerLink customerId={customer.id}>{value}</CustomerLink>
                              : value}
                          </td>
                        );
                      })}</tr>
                    )) : (
                      <tr><td className="empty" colSpan={table.columns.length}>No records in this date range.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          ))}
          {report.data.summary.note && <div className="panel report-note">{String(report.data.summary.note)}</div>}
        </div>
      )}
    </>
  );
}
