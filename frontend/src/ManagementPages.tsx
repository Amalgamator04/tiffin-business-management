import { useEffect, useState } from 'react';
import { Pencil, Plus, X } from 'lucide-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api } from './api';
import InvoicePdfActions from './InvoicePdfActions';
import CustomerLink from './CustomerLink';

type CustomerRecord = {
  id: string;
  customer_code: string;
  name: string;
  display_name: string;
  phone_number: string;
  alternate_phone: string;
  address: string;
  area: string;
  distinguishing_label: string;
  notes: string;
  is_active: boolean;
};

type CustomerForm = Omit<CustomerRecord, 'id' | 'customer_code'>;

type OrderRecord = {
  id: string;
  customer: string;
  customer_name: string;
  order_date: string;
  breakfast_amount: string;
  lunch_amount: string;
  extra_amount: string;
  remarks: string;
  billing_status: string;
  bill: { id: string; bill_number: string } | null;
  source_payment_status: string;
  entry_source: string;
};

type OrderForm = Pick<
  OrderRecord,
  'customer' | 'order_date' | 'breakfast_amount' | 'lunch_amount' | 'extra_amount' | 'remarks'
>;

type ListResponse<T> = T[] | {
  results: T[];
  count?: number;
  next?: string | null;
  previous?: string | null;
};

function listItems<T>(data: ListResponse<T> | undefined): T[] {
  if (!data) return [];
  return Array.isArray(data) ? data : data.results;
}

function today(): string {
  const date = new Date();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

function emptyCustomer(): CustomerForm {
  return {
    name: '',
    display_name: '',
    phone_number: '',
    alternate_phone: '',
    address: '',
    area: '',
    distinguishing_label: '',
    notes: '',
    is_active: true,
  };
}

function emptyOrder(): OrderForm {
  return {
    customer: '',
    order_date: today(),
    breakfast_amount: '',
    lunch_amount: '',
    extra_amount: '',
    remarks: '',
  };
}

export function CustomerManagement() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { customerId } = useParams();
  const [form, setForm] = useState<CustomerForm>(emptyCustomer);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [feedback, setFeedback] = useState<{ error: boolean; text: string } | null>(null);
  const customers = useQuery({
    queryKey: ['customers', search],
    queryFn: () => api<ListResponse<CustomerRecord>>(`/customers/?search=${encodeURIComponent(search)}`),
  });
  const selectedCustomer = useQuery({
    queryKey: ['customer', customerId],
    queryFn: () => api<CustomerRecord>(`/customers/${customerId}/`),
    enabled: Boolean(customerId),
  });
  const rows = listItems(customers.data);
  const filteredRows = rows.filter((customer) =>
    [customer.name, customer.display_name, customer.customer_code, customer.phone_number]
      .join(' ')
      .toLowerCase()
      .includes(search.toLowerCase()),
  );

  useEffect(() => {
    if (!selectedCustomer.data) return;
    startEdit(selectedCustomer.data);
  }, [selectedCustomer.data]);

  function startCreate() {
    navigate('/customers');
    setForm(emptyCustomer());
    setEditingId(null);
    setFeedback(null);
    setFormOpen(true);
  }

  function startEdit(customer: CustomerRecord) {
    setForm({
      name: customer.name,
      display_name: customer.display_name,
      phone_number: customer.phone_number,
      alternate_phone: customer.alternate_phone,
      address: customer.address,
      area: customer.area,
      distinguishing_label: customer.distinguishing_label,
      notes: customer.notes,
      is_active: customer.is_active,
    });
    setEditingId(customer.id);
    setFeedback(null);
    setFormOpen(true);
  }

  function cancelEdit() {
    setForm(emptyCustomer());
    setEditingId(null);
    setFormOpen(false);
    setFeedback(null);
    navigate('/customers');
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFeedback(null);
    try {
      await api(editingId ? `/customers/${editingId}/` : '/customers/', {
        method: editingId ? 'PATCH' : 'POST',
        body: JSON.stringify(form),
      });
      await queryClient.invalidateQueries({ queryKey: ['customers'] });
      await queryClient.invalidateQueries({ queryKey: ['orders'] });
      setFeedback({ error: false, text: editingId ? 'Customer updated.' : 'Customer added.' });
      setForm(emptyCustomer());
      setEditingId(null);
      setFormOpen(false);
    } catch (error) {
      setFeedback({ error: true, text: (error as Error).message });
    }
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Customers</h1>
          <p>Manage customer profiles and unique identities.</p>
        </div>
        <button className="primary" type="button" onClick={startCreate}>
          <Plus size={16} /> Add customer
        </button>
      </div>

      {feedback && !formOpen && (
        <div className={feedback.error ? 'alert' : 'success-banner'} role={feedback.error ? 'alert' : 'status'}>
          {feedback.text}
        </div>
      )}

      {formOpen && (
        <section className="panel form-panel">
          <div className="panel-head">
            <div>
              <h2>{editingId ? 'Edit customer' : 'New customer'}</h2>
              <p>Customer records can be deactivated without deleting order history.</p>
            </div>
            <button className="icon-button" type="button" onClick={cancelEdit} aria-label="Close customer form">
              <X size={16} />
            </button>
          </div>
          <form className="customer-form" onSubmit={submit}>
            <label>
              Name
              <input
                required
                value={form.name}
                onChange={(event) => setForm({ ...form, name: event.target.value })}
              />
            </label>
            <label>
              Display name
              <input
                value={form.display_name}
                onChange={(event) => setForm({ ...form, display_name: event.target.value })}
              />
            </label>
            <label>
              Phone
              <input
                value={form.phone_number}
                onChange={(event) => setForm({ ...form, phone_number: event.target.value })}
              />
            </label>
            <label>
              Alternate phone
              <input
                value={form.alternate_phone}
                onChange={(event) => setForm({ ...form, alternate_phone: event.target.value })}
              />
            </label>
            <label>
              Area
              <input
                value={form.area}
                onChange={(event) => setForm({ ...form, area: event.target.value })}
              />
            </label>
            <label>
              Distinguishing label
              <input
                value={form.distinguishing_label}
                onChange={(event) => setForm({ ...form, distinguishing_label: event.target.value })}
                placeholder="Apartment, office, or family"
              />
            </label>
            <label className="field-wide">
              Address
              <textarea
                rows={2}
                value={form.address}
                onChange={(event) => setForm({ ...form, address: event.target.value })}
              />
            </label>
            <label className="field-wide">
              Notes
              <textarea
                rows={2}
                value={form.notes}
                onChange={(event) => setForm({ ...form, notes: event.target.value })}
              />
            </label>
            <label className="checkbox-field">
              <input
                type="checkbox"
                checked={form.is_active}
                onChange={(event) => setForm({ ...form, is_active: event.target.checked })}
              />
              Active customer
            </label>
            {feedback?.error && <div className="alert field-wide" role="alert">{feedback.text}</div>}
            <div className="field-wide form-footer">
              <button className="primary" type="submit">{editingId ? 'Save changes' : 'Add customer'}</button>
              <button className="secondary" type="button" onClick={cancelEdit}>Cancel</button>
            </div>
          </form>
        </section>
      )}

      <section className="panel">
        <div className="table-toolbar">
          <div className="search">
            <input
              placeholder="Search customers"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              aria-label="Search customers"
            />
          </div>
          <span className="muted">{rows.length} customers</span>
        </div>
        {customers.error ? (
          <div className="alert" role="alert">{(customers.error as Error).message}</div>
        ) : customers.isLoading ? (
          <div className="empty">Loading customers…</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Customer</th><th>Customer ID</th><th>Phone</th><th>Status</th><th>Actions</th></tr>
              </thead>
              <tbody>
                {filteredRows.length ? filteredRows.map((customer) => (
                  <tr key={customer.id}>
                    <td><CustomerLink customerId={customer.id}><b>{customer.display_name || customer.name}</b></CustomerLink>{customer.distinguishing_label && <small className="muted"> · {customer.distinguishing_label}</small>}</td>
                    <td>{customer.customer_code}</td>
                    <td>{customer.phone_number || '—'}</td>
                    <td><span className={`pill ${customer.is_active ? 'green-pill' : 'amber-pill'}`}>{customer.is_active ? 'Active' : 'Inactive'}</span></td>
                    <td>
                      <button className="table-action" type="button" onClick={() => startEdit(customer)}>
                        <Pencil size={14} /> Edit
                      </button>
                    </td>
                  </tr>
                )) : (
                  <tr><td colSpan={5} className="empty">{search ? 'No matching customers.' : 'No customers yet. Add your first customer above.'}</td></tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

export function OrderManagement() {
  const queryClient = useQueryClient();
  const [form, setForm] = useState<OrderForm>(emptyOrder);
  const [ordersDate, setOrdersDate] = useState(() => today());
  const [ordersDateManuallySelected, setOrdersDateManuallySelected] = useState(false);
  const [showAllOrders, setShowAllOrders] = useState(false);
  const [allOrdersPage, setAllOrdersPage] = useState(1);
  const [billingStatusFilter, setBillingStatusFilter] = useState('ALL');
  const [sourcePaymentFilter, setSourcePaymentFilter] = useState('ALL');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ error: boolean; text: string } | null>(null);
  const [workbook, setWorkbook] = useState<File | null>(null);
  const [allowDuplicates, setAllowDuplicates] = useState(false);
  const [isImporting, setIsImporting] = useState(false);
  const customers = useQuery({
    queryKey: ['customers', 'order-select'],
    queryFn: () => api<ListResponse<CustomerRecord>>('/customers/?page_size=1000'),
  });
  const latestOrders = useQuery({
    queryKey: ['orders', 'latest-date', billingStatusFilter, sourcePaymentFilter],
    queryFn: () => {
      const parameters = new URLSearchParams({ status: 'ACTIVE', ordering: '-order_date' });
      if (billingStatusFilter !== 'ALL') parameters.set('billing_status', billingStatusFilter);
      if (sourcePaymentFilter !== 'ALL') parameters.set('source_payment_status', sourcePaymentFilter);
      return api<ListResponse<OrderRecord>>(`/orders/?${parameters.toString()}`);
    },
  });
  const orders = useQuery({
    queryKey: ['orders', showAllOrders ? 'all' : ordersDate, showAllOrders ? allOrdersPage : 1, billingStatusFilter, sourcePaymentFilter],
    queryFn: () => {
      const parameters = new URLSearchParams(showAllOrders
        ? { ordering: '-order_date', page: String(allOrdersPage) }
        : { from_date: ordersDate, to_date: ordersDate });
      if (billingStatusFilter !== 'ALL') parameters.set('billing_status', billingStatusFilter);
      if (sourcePaymentFilter !== 'ALL') parameters.set('source_payment_status', sourcePaymentFilter);
      return api<ListResponse<OrderRecord>>(`/orders/?${parameters.toString()}`);
    },
  });
  const customerRows = listItems(customers.data).filter(
    (customer) => customer.is_active || customer.id === form.customer,
  );
  const orderRows = listItems(orders.data);
  const latestOrderDate = listItems(latestOrders.data)[0]?.order_date;
  const paginatedOrderResponse = orders.data && !Array.isArray(orders.data) ? orders.data : undefined;
  const orderCount = paginatedOrderResponse?.count ?? orderRows.length;

  useEffect(() => {
    if (
      showAllOrders ||
      ordersDateManuallySelected ||
      orders.isLoading ||
      orderRows.length ||
      !latestOrderDate ||
      latestOrderDate === ordersDate
    ) return;
    setOrdersDate(latestOrderDate);
  }, [showAllOrders, ordersDateManuallySelected, orders.isLoading, orderRows.length, latestOrderDate, ordersDate]);

  function resetForm() {
    setForm({ ...emptyOrder(), order_date: form.order_date });
    setEditingId(null);
    setFeedback(null);
  }

  function startEdit(order: OrderRecord) {
    setForm({
      customer: order.customer,
      order_date: order.order_date,
      breakfast_amount: order.breakfast_amount,
      lunch_amount: order.lunch_amount,
      extra_amount: order.extra_amount,
      remarks: order.remarks,
    });
    setEditingId(order.id);
    setFeedback(null);
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFeedback(null);
    try {
      const successMessage = editingId ? 'Order updated.' : 'Order saved successfully.';
      await api(editingId ? `/orders/${editingId}/` : '/orders/', {
        method: editingId ? 'PATCH' : 'POST',
        body: JSON.stringify(form),
      });
      if (showAllOrders) {
        setAllOrdersPage(1);
      } else {
        setOrdersDate(form.order_date);
        setOrdersDateManuallySelected(true);
      }
      await queryClient.invalidateQueries({ queryKey: ['orders'] });
      resetForm();
      setFeedback({ error: false, text: successMessage });
    } catch (error) {
      setFeedback({ error: true, text: (error as Error).message });
    }
  }

  async function importWorkbook(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workbook) return;
    const formElement = event.currentTarget;
    setIsImporting(true);
    setFeedback(null);
    try {
      const upload = new FormData();
      upload.append('workbook', workbook);
      upload.append('allow_duplicates', String(allowDuplicates));
      const summary = await api<{
        imported_orders: number;
        updated_imported_orders: number;
        imported_billed_orders: number;
        imported_not_billed_orders: number;
        imported_paid_orders: number;
        imported_unpaid_orders: number;
        imported_unknown_payment_status_orders: number;
        import_errors: number;
      }>('/imports/daily-orders/', { method: 'POST', body: upload });
      setShowAllOrders(false);
      setAllOrdersPage(1);
      setOrdersDate(today());
      setOrdersDateManuallySelected(false);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['customers'] }),
        queryClient.invalidateQueries({ queryKey: ['orders'] }),
        queryClient.invalidateQueries({ queryKey: ['unbilled'] }),
        queryClient.invalidateQueries({ queryKey: ['billing-orders'] }),
        queryClient.invalidateQueries({ queryKey: ['order-billing-summary'] }),
        queryClient.invalidateQueries({ queryKey: ['unbilled-customer-summary'] }),
      ]);
      setWorkbook(null);
      setAllowDuplicates(false);
      formElement.reset();
      setFeedback({
        error: false,
        text: `Imported ${summary.imported_orders} orders (${summary.imported_billed_orders} billed, ${summary.imported_not_billed_orders} not billed; ${summary.imported_paid_orders} paid, ${summary.imported_unpaid_orders} unpaid, ${summary.imported_unknown_payment_status_orders} unknown). Updated ${summary.updated_imported_orders} prior imports. ${summary.import_errors} row(s) need review.`,
      });
    } catch (error) {
      setFeedback({ error: true, text: (error as Error).message });
    } finally {
      setIsImporting(false);
    }
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Daily orders</h1>
          <p>Add orders and edit them until they are billed.</p>
        </div>
      </div>
      {feedback && <div className={feedback.error ? 'alert' : 'success-banner'} role={feedback.error ? 'alert' : 'status'}>{feedback.text}</div>}
      <section className="panel form-panel">
        <div className="panel-head">
          <div>
            <h2>Import daily orders</h2>
            <p>Imports the Daily Orders sheet’s billed and paid flags. PAID is saved as a workbook status, not a payment transaction. Orders marked not billed remain available for bill generation.</p>
          </div>
        </div>
        <form className="order-form" onSubmit={importWorkbook}>
          <label className="wide">
            Workbook
            <input
              type="file"
              accept=".xlsx"
              onChange={(event) => setWorkbook(event.target.files?.[0] ?? null)}
            />
          </label>
          <label className="checkbox-field wide">
            <input
              type="checkbox"
              checked={allowDuplicates}
              onChange={(event) => setAllowDuplicates(event.target.checked)}
            />
            <span>Allow duplicate rows</span>
          </label>
          <div className="wide form-footer">
            <button className="primary" type="submit" disabled={!workbook || isImporting}>
              {isImporting ? 'Importing…' : 'Import daily orders'}
            </button>
          </div>
        </form>
      </section>
      <section className="panel form-panel">
        <div className="panel-head">
          <div>
            <h2>{editingId ? 'Edit order' : 'New order'}</h2>
            <p>Finalized, billed orders are locked from editing.</p>
          </div>
          {editingId && <button className="secondary" type="button" onClick={resetForm}><X size={15} /> Cancel edit</button>}
        </div>
        {customers.error && <div className="alert" role="alert">{(customers.error as Error).message}</div>}
        <form onSubmit={submit} className="order-form">
          <label>
            Order date
            <input type="date" value={form.order_date} onChange={(event) => {
              const orderDate = event.target.value;
              setForm({ ...form, order_date: orderDate });
              setShowAllOrders(false);
              setAllOrdersPage(1);
              setOrdersDate(orderDate);
              setOrdersDateManuallySelected(true);
            }} required />
          </label>
          <label className="wide">
            Customer
            <select value={form.customer} onChange={(event) => setForm({ ...form, customer: event.target.value })} required>
              <option value="">Select customer</option>
              {customerRows.map((customer) => (
                <option value={customer.id} key={customer.id}>
                  {customer.display_name || customer.name} {customer.distinguishing_label ? `— ${customer.distinguishing_label}` : ''} ({customer.customer_code})
                </option>
              ))}
            </select>
          </label>
          <label>Breakfast (₹)<input type="number" min="0" step="0.01" value={form.breakfast_amount} onChange={(event) => setForm({ ...form, breakfast_amount: event.target.value })} /></label>
          <label>Lunch (₹)<input type="number" min="0" step="0.01" value={form.lunch_amount} onChange={(event) => setForm({ ...form, lunch_amount: event.target.value })} /></label>
          <label>Extra (₹)<input type="number" min="0" step="0.01" value={form.extra_amount} onChange={(event) => setForm({ ...form, extra_amount: event.target.value })} /></label>
          <label className="wide">Remarks<input value={form.remarks} onChange={(event) => setForm({ ...form, remarks: event.target.value })} placeholder="Optional notes" /></label>
          {feedback?.error && <div className="alert wide" role="alert">{feedback.text}</div>}
          <div className="wide form-footer">
            <button className="primary" type="submit">{editingId ? 'Save changes' : 'Save order'}</button>
            {editingId && <button className="secondary" type="button" onClick={resetForm}>Cancel</button>}
          </div>
        </form>
      </section>
      <section className="panel">
        <div className="panel-head">
          <div><h2>{showAllOrders ? `All daily orders (${orderCount.toLocaleString('en-IN')})` : `Orders for ${ordersDate}`}</h2><p>Green dots mark billed rows. Imported billed rows without an invoice can create a one-order invoice dated today; Excel payment flags do not create app payment records.</p></div>
          <div className="orders-date-controls">
            <label className="date-filter">Show date<input type="date" value={ordersDate} onChange={(event) => {
              const orderDate = event.target.value;
              setShowAllOrders(false);
              setAllOrdersPage(1);
              setOrdersDate(orderDate);
              setOrdersDateManuallySelected(true);
              setForm({ ...form, order_date: orderDate });
            }} /></label>
            <label className="daily-order-filter">Billing status
              <select value={billingStatusFilter} onChange={(event) => {
                setBillingStatusFilter(event.target.value);
                setAllOrdersPage(1);
              }}>
                <option value="ALL">All</option>
                <option value="NOT_BILLED">Unbilled</option>
                <option value="BILLED">Billed</option>
              </select>
            </label>
            <label className="daily-order-filter">Paid (Excel)
              <select value={sourcePaymentFilter} onChange={(event) => {
                setSourcePaymentFilter(event.target.value);
                setAllOrdersPage(1);
              }}>
                <option value="ALL">All</option>
                <option value="PAID">Paid</option>
                <option value="UNPAID">Unpaid</option>
                <option value="UNKNOWN">Unknown</option>
              </select>
            </label>
            <button className="secondary" type="button" onClick={()=>{
              setShowAllOrders((isShowingAll)=>!isShowingAll);
              setAllOrdersPage(1);
            }}>{showAllOrders?'Show selected date':'Show all dates'}</button>
          </div>
        </div>
        {orders.error ? (
          <div className="alert" role="alert">{(orders.error as Error).message}</div>
        ) : orders.isLoading || (!orderRows.length && !ordersDateManuallySelected && latestOrders.isLoading) ? (
          <div className="empty">Loading orders…</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Customer</th><th>Date</th><th>Breakfast</th><th>Lunch</th><th>Extra</th><th>Total</th><th>Source</th><th>Billing</th><th>Paid (Excel)</th><th>Actions</th></tr>
              </thead>
              <tbody>
                {orderRows.length ? orderRows.map((order) => {
                  const total = Number(order.breakfast_amount) + Number(order.lunch_amount) + Number(order.extra_amount);
                  const source = order.entry_source === 'IMPORT' ? 'Excel' : order.entry_source === 'MANUAL' ? 'Manual' : order.entry_source;
                  return (
                    <tr key={order.id}>
                      <td><CustomerLink customerId={order.customer}>{order.customer_name}</CustomerLink></td>
                      <td>{order.order_date}</td>
                      <td>{money(order.breakfast_amount)}</td>
                      <td>{money(order.lunch_amount)}</td>
                      <td>{money(order.extra_amount)}</td>
                      <td>{money(total)}</td>
                      <td>{source}</td>
                      <td>{order.billing_status === 'BILLED'
                        ? <span className="billed-status"><span className="billed-status-dot" aria-hidden="true"/>Already billed</span>
                        : <Link to={`/billing?customer=${encodeURIComponent(order.customer)}`} className="pill amber-pill order-billing-link">{order.billing_status}</Link>}</td>
                      <td><span className={`pill ${order.source_payment_status === 'PAID' ? 'green-pill' : order.source_payment_status === 'UNPAID' ? 'amber-pill' : ''}`}>{order.source_payment_status === 'UNKNOWN' ? 'Unknown' : order.source_payment_status}</span></td>
                      <td>{order.billing_status === 'BILLED' ? order.bill
                        ? <InvoicePdfActions billId={order.bill.id} billNumber={order.bill.bill_number} mode="download"/>
                        : order.entry_source === 'IMPORT'
                          ? <InvoicePdfActions orderId={order.id} mode="create" onInvoiceCreated={()=>{void queryClient.invalidateQueries({queryKey:['orders']});}}/>
                          : <span className="muted" title="This billed order has no linked invoice record.">No invoice PDF</span> : (
                        <button className="table-action" type="button" onClick={() => startEdit(order)}><Pencil size={14} /> Edit</button>
                      )}</td>
                    </tr>
                  );
                }) : (
                  <tr><td colSpan={10} className="empty">{latestOrders.error && !ordersDateManuallySelected
                    ? `Could not find recent order data: ${(latestOrders.error as Error).message}`
                    : showAllOrders
                      ? 'No orders match these filters.'
                      : `No orders match ${ordersDate} and these filters. Excel and manually entered orders are available under Show all dates.`}</td></tr>
                )}
              </tbody>
            </table>
          </div>
        )}
        {showAllOrders && <div className="daily-orders-pagination">
          <span>{orderCount.toLocaleString('en-IN')} orders · Page {allOrdersPage}</span>
          <div><button className="secondary" type="button" disabled={!paginatedOrderResponse?.previous} onClick={()=>setAllOrdersPage((page)=>Math.max(1,page-1))}>Previous</button><button className="secondary" type="button" disabled={!paginatedOrderResponse?.next} onClick={()=>setAllOrdersPage((page)=>page+1)}>Next</button></div>
        </div>}
      </section>
    </>
  );
}

function money(value: string | number): string {
  return `₹${Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
