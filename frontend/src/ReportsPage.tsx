import { useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useParams } from 'react-router-dom';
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
type CustomerOrder = {
  id: string;
  order_number: string;
  order_date: string;
  breakfast_amount: string;
  lunch_amount: string;
  extra_amount: string;
  remarks: string;
  billing_status: string;
  source_payment_status: string;
  entry_source: string;
};
type CustomerOrderResponse = CustomerOrder[] | { results: CustomerOrder[] };
type CustomerOrderEdit = Pick<CustomerOrder, 'id' | 'order_date' | 'breakfast_amount' | 'lunch_amount' | 'extra_amount' | 'remarks'>;
type CustomerSummaryRow = Record<string, string | number | null> & { customer_id?: string };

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
  const { customerId } = useParams();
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
  const [previewBillingStatus, setPreviewBillingStatus] = useState('ALL');
  const [previewPaymentStatus, setPreviewPaymentStatus] = useState('ALL');
  const [previewFromDate, setPreviewFromDate] = useState('');
  const [previewToDate, setPreviewToDate] = useState('');
  const [editingPreviewOrder, setEditingPreviewOrder] = useState<CustomerOrderEdit | null>(null);
  const [previewError, setPreviewError] = useState('');
  const [orderReportDownloading, setOrderReportDownloading] = useState(false);
  const [orderReportDownloadError, setOrderReportDownloadError] = useState('');
  const [summaryFromDate, setSummaryFromDate] = useState(today);
  const [summaryToDate, setSummaryToDate] = useState(today);
  const [summaryBillingStatus, setSummaryBillingStatus] = useState('ALL');
  const [summaryPaymentStatus, setSummaryPaymentStatus] = useState('ALL');
  const [summaryDownloadError, setSummaryDownloadError] = useState('');
  const [summaryDownloading, setSummaryDownloading] = useState(false);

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
  useEffect(() => {
    if (!customerId) return;
    const routeCustomer = customerLookup.byId.get(customerId);
    if (!routeCustomer) return;
    setCustomer(customerId);
    setCustomerSearch(`${routeCustomer.display_name || routeCustomer.name} · ${routeCustomer.customer_code}`);
    setReportType('statement');
  }, [customerId, customerLookup]);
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
  const summaryDateRangeValid = summaryFromDate <= summaryToDate;
  const summaryParameters = useMemo(() => {
    const query = new URLSearchParams({
      report_type: 'customer_summary',
      from_date: summaryFromDate,
      to_date: summaryToDate,
    });
    if (summaryBillingStatus !== 'ALL') query.set('billing_status', summaryBillingStatus);
    if (summaryPaymentStatus !== 'ALL') query.set('source_payment_status', summaryPaymentStatus);
    return query;
  }, [summaryFromDate, summaryToDate, summaryBillingStatus, summaryPaymentStatus]);
  const customerSummary = useQuery({
    queryKey: ['customer-summary-report', summaryParameters.toString()],
    queryFn: () => api<ReportData>(`/reports/?${summaryParameters.toString()}`),
    enabled: !customerId && summaryDateRangeValid,
  });
  const customerSummaryRows = (customerSummary.data?.tables[0]?.rows || []) as CustomerSummaryRow[];
  const previewDateRangeValid = !previewFromDate || !previewToDate || previewFromDate <= previewToDate;
  const previewOrders = useQuery({
    queryKey: ['customer-report-orders', customerId, previewBillingStatus, previewPaymentStatus, previewFromDate, previewToDate],
    enabled: Boolean(customerId) && previewDateRangeValid,
    queryFn: () => {
      const query = new URLSearchParams({ customer: customerId || '', ordering: '-order_date', page_size: '1000' });
      if (previewBillingStatus !== 'ALL') query.set('billing_status', previewBillingStatus);
      if (previewPaymentStatus !== 'ALL') query.set('source_payment_status', previewPaymentStatus);
      if (previewFromDate) query.set('from_date', previewFromDate);
      if (previewToDate) query.set('to_date', previewToDate);
      return api<CustomerOrderResponse>(`/orders/?${query.toString()}`);
    },
  });
  const previewOrderRows = previewOrders.data
    ? (Array.isArray(previewOrders.data) ? previewOrders.data : previewOrders.data.results)
    : [];

  async function savePreviewOrder() {
    if (!editingPreviewOrder) return;
    setPreviewError('');
    try {
      await api(`/orders/${editingPreviewOrder.id}/`, {
        method: 'PATCH',
        body: JSON.stringify({
          order_date: editingPreviewOrder.order_date,
          breakfast_amount: editingPreviewOrder.breakfast_amount,
          lunch_amount: editingPreviewOrder.lunch_amount,
          extra_amount: editingPreviewOrder.extra_amount,
          remarks: editingPreviewOrder.remarks,
        }),
      });
      await previewOrders.refetch();
      setEditingPreviewOrder(null);
    } catch (error) {
      setPreviewError((error as Error).message);
    }
  }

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

  async function downloadCustomerOrderReport(format: 'csv' | 'xlsx') {
    if (!customerId) return;
    setOrderReportDownloadError('');
    if (!previewDateRangeValid) {
      setOrderReportDownloadError('The start date must be on or before the end date.');
      return;
    }
    setOrderReportDownloading(true);
    try {
      const query = new URLSearchParams({
        report_type: 'customer_orders',
        customer: customerId,
        from_date: previewFromDate,
        to_date: previewToDate,
        file_format: format,
      });
      if (previewBillingStatus !== 'ALL') query.set('billing_status', previewBillingStatus);
      if (previewPaymentStatus !== 'ALL') query.set('source_payment_status', previewPaymentStatus);
      const headers = new Headers();
      const token = getToken();
      if (token) headers.set('Authorization', `Bearer ${token}`);
      const response = await fetch(`${API_BASE_URL}/reports/export/?${query.toString()}`, { headers });
      if (!response.ok) {
        const data = await response.json().catch(() => null) as { detail?: string } | null;
        throw new Error(data?.detail || `Customer order report failed (${response.status}).`);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `customer-order-report.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      setOrderReportDownloadError((error as Error).message);
    } finally {
      setOrderReportDownloading(false);
    }
  }

  async function downloadCustomerSummary(format: 'csv' | 'xlsx' | 'pdf') {
    setSummaryDownloadError('');
    if (!summaryDateRangeValid) {
      setSummaryDownloadError('The start date must be on or before the end date.');
      return;
    }
    setSummaryDownloading(true);
    try {
      const query = new URLSearchParams(summaryParameters);
      query.set('file_format', format);
      const headers = new Headers();
      const token = getToken();
      if (token) headers.set('Authorization', `Bearer ${token}`);
      const response = await fetch(`${API_BASE_URL}/reports/export/?${query.toString()}`, { headers });
      if (!response.ok) {
        const data = await response.json().catch(() => null) as { detail?: string } | null;
        throw new Error(data?.detail || `Customer summary export failed (${response.status}).`);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `customer-summary.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      setSummaryDownloadError((error as Error).message);
    } finally {
      setSummaryDownloading(false);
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
        <div>
          <h1>{customerId ? 'Customer report' : 'Reports'}</h1>
          <p>{customerId
            ? 'Generate the selected customer report, review its details, and edit customer orders.'
            : 'Filter, review, export and print business reports.'}</p>
        </div>
      </div>
      {!customerId && <section className="panel report-filters">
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
      </section>}

      {!customerId && <div className="report-actions">
        <button className="primary" type="button" disabled={!canGenerate||report.isFetching} onClick={() => report.refetch()}>
          {report.isFetching ? 'Generating…' : 'Generate report'}
        </button>
        <button className="secondary" type="button" disabled={downloading||!canGenerate} onClick={() => download('pdf')}>PDF</button>
        <button className="secondary" type="button" disabled={downloading||!canGenerate} onClick={() => download('xlsx')}>Excel</button>
        <button className="secondary" type="button" disabled={downloading||!canGenerate} onClick={() => download('csv')}>CSV</button>
        <button className="secondary" type="button" onClick={() => window.print()}>Print</button>
      </div>}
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
      {customerId && (
        <section className="panel customer-report-generator">
          <div className="panel-head">
            <div>
              <h2>Customer report generator</h2>
              <p>Generate this customer’s report separately from the main Reports page.</p>
            </div>
          </div>
          <div className="customer-report-generator-fields">
            <label>From<input type="date" value={fromDate} onChange={(event) => setFromDate(event.target.value)} /></label>
            <label>To<input type="date" value={toDate} onChange={(event) => setToDate(event.target.value)} /></label>
          </div>
          <div className="report-actions customer-report-generator-actions">
            <button className="primary" type="button" disabled={!canGenerate||report.isFetching} onClick={() => report.refetch()}>
              {report.isFetching ? 'Generating…' : 'Generate customer report'}
            </button>
            <button className="secondary" type="button" disabled={downloading||!canGenerate} onClick={() => download('pdf')}>PDF</button>
            <button className="secondary" type="button" disabled={downloading||!canGenerate} onClick={() => download('xlsx')}>Excel</button>
            <button className="secondary" type="button" disabled={downloading||!canGenerate} onClick={() => download('csv')}>CSV</button>
          </div>
        </section>
      )}
      {!customerId && (
        <section className="panel customer-summary-section">
          <div className="panel-head">
            <div>
              <h2>Unique customer summary</h2>
              <p>Filter all customers by date, billing status, and payment status. This section is separate from the report generator.</p>
            </div>
          </div>
          <div className="customer-summary-filters">
            <label>From date<input type="date" value={summaryFromDate} onChange={(event) => setSummaryFromDate(event.target.value)} /></label>
            <label>To date<input type="date" value={summaryToDate} onChange={(event) => setSummaryToDate(event.target.value)} /></label>
            <label>Billing status
              <select value={summaryBillingStatus} onChange={(event) => setSummaryBillingStatus(event.target.value)}>
                <option value="ALL">All</option>
                <option value="BILLED">Billed</option>
                <option value="NOT_BILLED">Unbilled</option>
              </select>
            </label>
            <label>Payment status
              <select value={summaryPaymentStatus} onChange={(event) => setSummaryPaymentStatus(event.target.value)}>
                <option value="ALL">All</option>
                <option value="PAID">Paid</option>
                <option value="UNPAID">Unpaid</option>
                <option value="UNKNOWN">Unknown</option>
              </select>
            </label>
          </div>
          <div className="customer-summary-actions">
            <button type="button" className="primary" disabled={customerSummary.isFetching||!summaryDateRangeValid} onClick={() => customerSummary.refetch()}>
              {customerSummary.isFetching ? 'Loading…' : 'Apply filters'}
            </button>
            <button type="button" className="secondary" disabled={summaryDownloading||!summaryDateRangeValid} onClick={() => void downloadCustomerSummary('csv')}>CSV</button>
            <button type="button" className="secondary" disabled={summaryDownloading||!summaryDateRangeValid} onClick={() => void downloadCustomerSummary('xlsx')}>Excel</button>
          </div>
          {!summaryDateRangeValid && <div className="alert" role="alert">The start date must be on or before the end date.</div>}
          {summaryDownloadError && <div className="alert" role="alert">{summaryDownloadError}</div>}
          {customerSummary.error && <div className="alert" role="alert">{(customerSummary.error as Error).message}</div>}
          <div className="table-wrap">
            <table>
              <thead><tr>
                <th>Customer</th><th>Customer ID</th><th>Phone</th><th>Area</th><th>Address</th>
                <th>Orders</th><th>Billed</th><th>Unbilled</th><th>Paid</th><th>Unpaid</th><th>Unknown</th>
                <th>Total amount</th><th>Paid amount</th><th>Unpaid amount</th>
              </tr></thead>
              <tbody>
                {customerSummary.isLoading ? <tr><td colSpan={14} className="empty">Loading customer summary…</td></tr>
                  : customerSummaryRows.length ? customerSummaryRows.map((row) => (
                    <tr key={String(row.customer_id)}>
                      <td><CustomerLink customerId={String(row.customer_id)}>{String(row.customer || '—')}</CustomerLink></td>
                      <td>{String(row.customer_code || '—')}</td>
                      <td>{String(row.phone_number || '—')}</td>
                      <td>{String(row.area || '—')}</td>
                      <td>{String(row.address || '—')}</td>
                      <td>{String(row.orders || 0)}</td>
                      <td>{String(row.billed_orders || 0)}</td>
                      <td>{String(row.unbilled_orders || 0)}</td>
                      <td>{String(row.paid_orders || 0)}</td>
                      <td>{String(row.unpaid_orders || 0)}</td>
                      <td>{String(row.unknown_orders || 0)}</td>
                      <td>{moneyOrText(Number(row.total_amount || 0))}</td>
                      <td>{moneyOrText(Number(row.paid_amount || 0))}</td>
                      <td>{moneyOrText(Number(row.unpaid_amount || 0))}</td>
                    </tr>
                  )) : <tr><td colSpan={14} className="empty">No customers match these filters.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {customerId && (
        <section className="panel customer-report-editor">
          <div className="panel-head">
            <div>
              <h2>{customerLookup.byId.get(customerId)?.display_name || customerLookup.byId.get(customerId)?.name || 'Customer'} order editor</h2>
              <p>Filter and edit this customer’s order details from the customer-specific report route.</p>
            </div>
          </div>
          <div className="customer-report-editor-filters">
            <label>Billing status
              <select value={previewBillingStatus} onChange={(event) => setPreviewBillingStatus(event.target.value)}>
                <option value="ALL">All</option>
                <option value="BILLED">Billed</option>
                <option value="NOT_BILLED">Unbilled</option>
              </select>
            </label>
            <label>Payment status
              <select value={previewPaymentStatus} onChange={(event) => setPreviewPaymentStatus(event.target.value)}>
                <option value="ALL">All</option>
                <option value="PAID">Paid</option>
                <option value="UNPAID">Unpaid</option>
                <option value="UNKNOWN">Unknown</option>
              </select>
            </label>
            <label>From date<input type="date" value={previewFromDate} onChange={(event) => setPreviewFromDate(event.target.value)} /></label>
            <label>To date<input type="date" value={previewToDate} onChange={(event) => setPreviewToDate(event.target.value)} /></label>
          </div>
          {!previewDateRangeValid && <div className="alert" role="alert">The start date must be on or before the end date.</div>}
          {previewError && <div className="alert" role="alert">{previewError}</div>}
          {previewOrders.error && <div className="alert" role="alert">{(previewOrders.error as Error).message}</div>}
          <div className="customer-order-report-actions">
            <span>Download the filtered order report separately from the customer account statement.</span>
            <button type="button" className="secondary" disabled={orderReportDownloading||!previewDateRangeValid} onClick={() => void downloadCustomerOrderReport('csv')}>CSV</button>
            <button type="button" className="secondary" disabled={orderReportDownloading||!previewDateRangeValid} onClick={() => void downloadCustomerOrderReport('xlsx')}>Excel</button>
          </div>
          {orderReportDownloadError && <div className="alert" role="alert">{orderReportDownloadError}</div>}
          <div className="table-wrap">
            <table>
              <thead><tr><th>Order number</th><th>Date</th><th>Breakfast</th><th>Lunch</th><th>Extra</th><th>Remarks</th><th>Total</th><th>Billing</th><th>Payment</th><th>Source</th><th>Actions</th></tr></thead>
              <tbody>
                {previewOrders.isLoading ? <tr><td colSpan={11} className="empty">Loading customer orders…</td></tr>
                  : previewOrderRows.length ? previewOrderRows.map((order) => {
                    const isEditing = editingPreviewOrder?.id === order.id;
                    const total = Number(isEditing ? editingPreviewOrder.breakfast_amount : order.breakfast_amount)
                      + Number(isEditing ? editingPreviewOrder.lunch_amount : order.lunch_amount)
                      + Number(isEditing ? editingPreviewOrder.extra_amount : order.extra_amount);
                    return (
                      <tr key={order.id}>
                        <td>{order.order_number}</td>
                        <td>{isEditing ? <input aria-label="Order date" type="date" value={editingPreviewOrder.order_date} onChange={(event) => setEditingPreviewOrder({ ...editingPreviewOrder, order_date: event.target.value })} /> : order.order_date}</td>
                        <td>{isEditing ? <input aria-label="Breakfast amount" type="number" min="0" step="0.01" value={editingPreviewOrder.breakfast_amount} onChange={(event) => setEditingPreviewOrder({ ...editingPreviewOrder, breakfast_amount: event.target.value })} /> : moneyOrText(order.breakfast_amount)}</td>
                        <td>{isEditing ? <input aria-label="Lunch amount" type="number" min="0" step="0.01" value={editingPreviewOrder.lunch_amount} onChange={(event) => setEditingPreviewOrder({ ...editingPreviewOrder, lunch_amount: event.target.value })} /> : moneyOrText(order.lunch_amount)}</td>
                        <td>{isEditing ? <input aria-label="Extra amount" type="number" min="0" step="0.01" value={editingPreviewOrder.extra_amount} onChange={(event) => setEditingPreviewOrder({ ...editingPreviewOrder, extra_amount: event.target.value })} /> : moneyOrText(order.extra_amount)}</td>
                        <td>{isEditing ? <input aria-label="Remarks" value={editingPreviewOrder.remarks} onChange={(event) => setEditingPreviewOrder({ ...editingPreviewOrder, remarks: event.target.value })} /> : order.remarks || '—'}</td>
                        <td>{moneyOrText(total)}</td>
                        <td><span className={`pill ${order.billing_status === 'BILLED' ? 'green-pill' : 'amber-pill'}`}>{order.billing_status === 'NOT_BILLED' ? 'UNBILLED' : order.billing_status}</span></td>
                        <td><span className={`pill ${order.source_payment_status === 'PAID' ? 'green-pill' : order.source_payment_status === 'UNPAID' ? 'amber-pill' : ''}`}>{order.source_payment_status}</span></td>
                        <td>{order.entry_source}</td>
                        <td>{isEditing
                          ? <><button type="button" className="table-action" onClick={() => void savePreviewOrder()}>Save</button><button type="button" className="table-action" onClick={() => setEditingPreviewOrder(null)}>Cancel</button></>
                          : order.billing_status === 'BILLED'
                            ? <span className="muted">Locked</span>
                            : <button type="button" className="table-action" onClick={() => setEditingPreviewOrder({
                              id: order.id,
                              order_date: order.order_date,
                              breakfast_amount: order.breakfast_amount,
                              lunch_amount: order.lunch_amount,
                              extra_amount: order.extra_amount,
                              remarks: order.remarks,
                            })}>Edit</button>}</td>
                      </tr>
                    );
                  }) : <tr><td colSpan={11} className="empty">No orders match these filters.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}
