import { useState } from 'react';
import { API_BASE_URL, api, getToken } from './api';
import InvoicePreviewDialog from './InvoicePreviewDialog';

type Props = {
  billId?: string;
  billNumber?: string;
  orderId?: string;
  mode?: 'generate' | 'download' | 'create';
  onInvoiceCreated?: () => void;
};

export async function fetchInvoicePdf(billId: string, regenerate: boolean): Promise<Blob> {
  if (regenerate) {
    await api(`/bills/${billId}/generate-pdf/`, { method: 'POST' });
  }

  const headers = new Headers();
  const token = getToken();
  if (token) headers.set('Authorization', `Bearer ${token}`);

  let response = await fetch(`${API_BASE_URL}/bills/${billId}/pdf/`, { headers });
  if (response.status === 404 && !regenerate) {
    await api(`/bills/${billId}/generate-pdf/`, { method: 'POST' });
    response = await fetch(`${API_BASE_URL}/bills/${billId}/pdf/`, { headers });
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null) as { detail?: string } | null;
    throw new Error(data?.detail || `Invoice PDF request failed (${response.status}).`);
  }

  const pdf = await response.blob();
  if (pdf.type !== 'application/pdf') throw new Error('The server did not return a PDF file.');
  return pdf;
}

export function savePdf(pdf: Blob, billNumber: string) {
  const url = URL.createObjectURL(pdf);
  const link = document.createElement('a');
  link.href = url;
  link.download = `${billNumber}.pdf`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function InvoicePdfActions({
  billId,
  billNumber,
  orderId,
  mode = 'generate',
  onInvoiceCreated,
}: Props) {
  const [isGenerating, setIsGenerating] = useState(false);
  const [error, setError] = useState('');
  const [previewOpen, setPreviewOpen] = useState(false);

  async function generateAndDownload() {
    setError('');
    setIsGenerating(true);
    let createdBill: { bill_id: string; bill_number: string; created: boolean } | null = null;
    try {
      let targetBillId = billId;
      let targetBillNumber = billNumber;
      let regenerate = mode === 'generate';
      if (mode === 'create') {
        if (!orderId) throw new Error('Order information is unavailable.');
        createdBill = await api<{ bill_id: string; bill_number: string; created: boolean }>(
          `/orders/${orderId}/create-invoice/`,
          { method: 'POST' },
        );
        targetBillId = createdBill.bill_id;
        targetBillNumber = createdBill.bill_number;
        regenerate = createdBill.created;
        onInvoiceCreated?.();
      }

      if (!targetBillId || !targetBillNumber) throw new Error('Invoice information is unavailable.');
      savePdf(await fetchInvoicePdf(targetBillId, regenerate), targetBillNumber);
    } catch (requestError) {
      const errorMessage = (requestError as Error).message;
      setError(createdBill
        ? `Invoice ${createdBill.bill_number} ${createdBill.created ? 'was created' : 'is available'}, but its PDF could not be generated or downloaded: ${errorMessage}`
        : errorMessage);
    } finally {
      setIsGenerating(false);
    }
  }

  function openPreview() {
    setError('');
    setPreviewOpen(true);
  }

  return (
    <div className="invoice-pdf-actions">
      <button type="button" className="primary" disabled={isGenerating} onClick={openPreview}>
        {mode === 'download' ? 'Preview & edit' : mode === 'create' ? 'Preview invoice' : 'Preview PDF'}
      </button>
      {mode === 'download' && (
        <button type="button" className="secondary" disabled={isGenerating} onClick={generateAndDownload}>
          {isGenerating ? 'Preparing…' : 'Download PDF'}
        </button>
      )}
      {error && <span className="invoice-action-error" role="alert">{error}</span>}
      {previewOpen && (
        <InvoicePreviewDialog
          billId={billId}
          orderIds={orderId ? [orderId] : undefined}
          finalizeMode={mode === 'create' ? 'create' : undefined}
          onFinalized={onInvoiceCreated}
          onClose={() => setPreviewOpen(false)}
        />
      )}
    </div>
  );
}
