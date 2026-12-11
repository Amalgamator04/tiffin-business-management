import { useEffect, useRef, useState } from 'react';
import { API_BASE_URL, api, getToken } from './api';
import { savePdf } from './InvoicePdfActions';

type CustomerDetail = {
  id: string;
  name: string;
  display_name: string;
  customer_code: string;
  phone_number: string;
  address: string;
};

type OrderDetail = {
  id: string;
  customer: string;
  order_date: string;
  breakfast_amount: string;
  lunch_amount: string;
  extra_amount: string;
  remarks: string;
};

type BillDetail = {
  id: string;
  bill_number: string;
  customer: string;
  bill_date: string;
  billing_period_start: string;
  billing_period_end: string;
  items: Array<{
    order: string;
    order_date_snapshot: string;
    description_snapshot: string;
    breakfast_amount_snapshot: string;
    lunch_amount_snapshot: string;
    extra_amount_snapshot: string;
  }>;
};

type PreviewItem = {
  order_id: string;
  description: string;
  breakfast_amount: string;
  lunch_amount: string;
  extra_amount: string;
};

type Props = {
  billId?: string;
  orderIds?: string[];
  customerId?: string;
  billingPeriodStart?: string;
  billingPeriodEnd?: string;
  billDate?: string;
  finalizeMode?: 'selected' | 'create';
  onFinalized?: () => void;
  onClose: () => void;
};

export default function InvoicePreviewDialog({
  billId,
  orderIds = [],
  customerId,
  billingPeriodStart = '',
  billingPeriodEnd = '',
  billDate = '',
  finalizeMode,
  onFinalized,
  onClose,
}: Props) {
  const [customerName, setCustomerName] = useState('');
  const [customerCode, setCustomerCode] = useState('');
  const [customerPhone, setCustomerPhone] = useState('');
  const [customerAddress, setCustomerAddress] = useState('');
  const [previewBillDate, setPreviewBillDate] = useState(billDate);
  const [previewPeriodStart, setPreviewPeriodStart] = useState(billingPeriodStart);
  const [previewPeriodEnd, setPreviewPeriodEnd] = useState(billingPeriodEnd);
  const [items, setItems] = useState<PreviewItem[]>([]);
  const [resolvedCustomerId, setResolvedCustomerId] = useState(customerId || '');
  const [previewBlob, setPreviewBlob] = useState<Blob | null>(null);
  const [previewUrl, setPreviewUrl] = useState('');
  const [isLoading, setIsLoading] = useState(true);
  const [isUpdating, setIsUpdating] = useState(false);
  const [isFinalizing, setIsFinalizing] = useState(false);
  const [error, setError] = useState('');
  const previewUrlRef = useRef('');

  useEffect(() => {
    let active = true;
    async function loadSource() {
      setIsLoading(true);
      setError('');
      try {
        let sourceCustomerId = customerId;
        let sourceItems: PreviewItem[] = [];
        let sourceBillDate = billDate;
        let sourcePeriodStart = billingPeriodStart;
        let sourcePeriodEnd = billingPeriodEnd;

        if (billId) {
          const bill = await api<BillDetail>(`/bills/${billId}/`);
          sourceCustomerId = bill.customer;
          sourceBillDate = bill.bill_date;
          sourcePeriodStart = bill.billing_period_start;
          sourcePeriodEnd = bill.billing_period_end;
          sourceItems = bill.items.map((item) => ({
            order_id: item.order,
            description: item.description_snapshot || '',
            breakfast_amount: item.breakfast_amount_snapshot,
            lunch_amount: item.lunch_amount_snapshot,
            extra_amount: item.extra_amount_snapshot,
          }));
        } else {
          const orders = await Promise.all(orderIds.map((id) => api<OrderDetail>(`/orders/${id}/`)));
          sourceCustomerId = sourceCustomerId || orders[0]?.customer;
          sourceItems = orders.map((order) => ({
            order_id: order.id,
            description: order.remarks || '',
            breakfast_amount: order.breakfast_amount,
            lunch_amount: order.lunch_amount,
            extra_amount: order.extra_amount,
          }));
        }

        if (!sourceCustomerId) throw new Error('Customer information is unavailable.');
        const customer = await api<CustomerDetail>(`/customers/${sourceCustomerId}/`);
        if (!active) return;
        setCustomerName(customer.display_name || customer.name);
        setCustomerCode(customer.customer_code);
        setCustomerPhone(customer.phone_number || '');
        setCustomerAddress(customer.address || '');
        setPreviewBillDate(sourceBillDate);
        setPreviewPeriodStart(sourcePeriodStart);
        setPreviewPeriodEnd(sourcePeriodEnd);
        setItems(sourceItems);
        setResolvedCustomerId(sourceCustomerId);
        setIsLoading(false);
      } catch (loadError) {
        if (!active) return;
        setError((loadError as Error).message);
        setIsLoading(false);
      }
    }
    void loadSource();
    return () => {
      active = false;
    };
  }, [billId, customerId, billingPeriodStart, billingPeriodEnd, billDate, orderIds]);

  useEffect(() => {
    if (isLoading || !items.length) return;
    void updatePreview();
  }, [isLoading]);

  useEffect(() => () => {
    if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
  }, []);

  function previewPayload() {
    return {
      customer_id: resolvedCustomerId,
      order_ids: orderIds,
      billing_period_start: previewPeriodStart,
      billing_period_end: previewPeriodEnd,
      bill_date: previewBillDate,
      customer_name: customerName,
      customer_code: customerCode,
      customer_phone: customerPhone,
      customer_address: customerAddress,
      items,
    };
  }

  async function fetchPreview(): Promise<Blob> {
    const headers = new Headers({ 'Content-Type': 'application/json' });
    const token = getToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const endpoint = billId ? `/bills/${billId}/preview/` : '/bills/preview/';
    const response = await fetch(`${API_BASE_URL}${endpoint}`, {
      method: 'POST',
      headers,
      body: JSON.stringify(billId ? {
        bill_date: previewBillDate,
        billing_period_start: previewPeriodStart,
        billing_period_end: previewPeriodEnd,
        customer_name: customerName,
        customer_code: customerCode,
        customer_phone: customerPhone,
        customer_address: customerAddress,
        items,
      } : previewPayload()),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => null) as { detail?: string } | null;
      throw new Error(data?.detail || `Preview failed (${response.status}).`);
    }
    const blob = await response.blob();
    if (blob.type !== 'application/pdf') throw new Error('The server did not return a PDF preview.');
    return blob;
  }

  async function updatePreview() {
    setError('');
    setIsUpdating(true);
    try {
      const blob = await fetchPreview();
      if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
      const url = URL.createObjectURL(blob);
      previewUrlRef.current = url;
      setPreviewBlob(blob);
      setPreviewUrl(url);
    } catch (previewError) {
      setError((previewError as Error).message);
    } finally {
      setIsUpdating(false);
    }
  }

  async function downloadPreview() {
    setError('');
    setIsUpdating(true);
    try {
      savePdf(await fetchPreview(), 'invoice-preview');
    } catch (downloadError) {
      setError((downloadError as Error).message);
    } finally {
      setIsUpdating(false);
    }
  }

  async function finalizeInvoice() {
    setError('');
    setIsFinalizing(true);
    try {
      let bill: { id: string; bill_number: string };
      if (finalizeMode === 'create') {
        const createdBill = await api<{ bill_id: string; bill_number: string }>(`/orders/${orderIds[0]}/create-invoice/`, {
          method: 'POST',
        });
        bill = { id: createdBill.bill_id, bill_number: createdBill.bill_number };
      } else {
        bill = await api<{ id: string; bill_number: string }>('/bills/finalize/', {
          method: 'POST',
          body: JSON.stringify({
            customer_id: customerId,
            order_ids: orderIds,
            billing_period_start: previewPeriodStart,
            billing_period_end: previewPeriodEnd,
            bill_date: previewBillDate,
          }),
        });
      }
      const headers = new Headers();
      const token = getToken();
      if (token) headers.set('Authorization', `Bearer ${token}`);
      const response = await fetch(`${API_BASE_URL}/bills/${bill.id}/pdf/`, { headers });
      if (!response.ok) throw new Error(`The finalized invoice PDF could not be downloaded (${response.status}).`);
      savePdf(await response.blob(), bill.bill_number);
      onFinalized?.();
      onClose();
    } catch (finalizeError) {
      setError((finalizeError as Error).message);
    } finally {
      setIsFinalizing(false);
    }
  }

  function updateItem(orderId: string, field: keyof PreviewItem, value: string) {
    setItems((current) => current.map((item) => item.order_id === orderId ? { ...item, [field]: value } : item));
  }

  return (
    <div className="invoice-preview-backdrop" role="presentation">
      <div className="invoice-preview-dialog" role="dialog" aria-modal="true" aria-label="Invoice preview">
        <div className="invoice-preview-header">
          <div><h2>Invoice preview</h2><p>Edit the invoice details, update the preview, then download or finalize.</p></div>
          <button type="button" className="secondary" onClick={onClose}>Close</button>
        </div>
        {error && <div className="alert invoice-preview-error" role="alert">{error}</div>}
        {isLoading ? <div className="panel">Loading invoice preview…</div> : (
          <div className="invoice-preview-body">
            <div className="invoice-preview-editor">
              <label>Customer name<input value={customerName} onChange={(event) => setCustomerName(event.target.value)} /></label>
              <label>Customer code<input value={customerCode} onChange={(event) => setCustomerCode(event.target.value)} /></label>
              <label>Phone<input value={customerPhone} onChange={(event) => setCustomerPhone(event.target.value)} /></label>
              <label>Address<textarea rows={3} value={customerAddress} onChange={(event) => setCustomerAddress(event.target.value)} /></label>
              <div className="invoice-preview-dates">
                <label>Invoice date<input type="date" value={previewBillDate} onChange={(event) => setPreviewBillDate(event.target.value)} /></label>
                <label>Period start<input type="date" value={previewPeriodStart} onChange={(event) => setPreviewPeriodStart(event.target.value)} /></label>
                <label>Period end<input type="date" value={previewPeriodEnd} onChange={(event) => setPreviewPeriodEnd(event.target.value)} /></label>
              </div>
              {items.map((item) => (
                <div className="invoice-preview-item" key={item.order_id}>
                  <label>Description<input value={item.description} onChange={(event) => updateItem(item.order_id, 'description', event.target.value)} /></label>
                  <div>
                    <label>Breakfast<input type="number" min="0" step="0.01" value={item.breakfast_amount} onChange={(event) => updateItem(item.order_id, 'breakfast_amount', event.target.value)} /></label>
                    <label>Lunch<input type="number" min="0" step="0.01" value={item.lunch_amount} onChange={(event) => updateItem(item.order_id, 'lunch_amount', event.target.value)} /></label>
                    <label>Extra<input type="number" min="0" step="0.01" value={item.extra_amount} onChange={(event) => updateItem(item.order_id, 'extra_amount', event.target.value)} /></label>
                  </div>
                </div>
              ))}
              <div className="invoice-preview-actions">
                <button type="button" className="secondary" disabled={isUpdating} onClick={() => void updatePreview()}>
                  {isUpdating ? 'Updating…' : 'Update preview'}
                </button>
                <button type="button" className="primary" disabled={isUpdating || !previewBlob} onClick={() => void downloadPreview()}>
                  Download PDF
                </button>
                {finalizeMode && (
                  <button type="button" className="primary" disabled={isFinalizing} onClick={() => void finalizeInvoice()}>
                    {isFinalizing ? 'Finalizing…' : 'Finalize invoice'}
                  </button>
                )}
              </div>
            </div>
            <div className="invoice-preview-pdf">
              {previewUrl ? <iframe title="Invoice PDF preview" src={previewUrl} /> : <div className="empty">Preparing PDF preview…</div>}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
