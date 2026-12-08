import { useState } from 'react';
import { api } from './api';

type Props = {
  billId: string;
  billNumber: string;
  balanceDue: number | string;
  onRecorded: () => void;
};

function localDate(): string {
  const date = new Date();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

export default function BillPaymentAction({
  billId,
  billNumber,
  balanceDue,
  onRecorded,
}: Props) {
  const due = Number(balanceDue);
  const [open, setOpen] = useState(false);
  const [amount, setAmount] = useState('');
  const [paymentDate, setPaymentDate] = useState(localDate);
  const [paymentMode, setPaymentMode] = useState('CASH');
  const [referenceNumber, setReferenceNumber] = useState('');
  const [remarks, setRemarks] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  function showForm() {
    setAmount(due.toFixed(2));
    setPaymentDate(localDate());
    setError('');
    setOpen(true);
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    setSaving(true);
    try {
      await api(`/bills/${billId}/record-payment/`, {
        method: 'POST',
        body: JSON.stringify({
          amount,
          payment_date: paymentDate,
          payment_mode: paymentMode,
          reference_number: referenceNumber,
          remarks,
        }),
      });
      setOpen(false);
      onRecorded();
    } catch (requestError) {
      setError((requestError as Error).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <button type="button" className="secondary" onClick={showForm}>
        Record payment
      </button>
      {open && (
        <div
          className="bill-payment-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget && !saving) setOpen(false);
          }}
        >
          <section
            className="bill-payment-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby={`bill-payment-title-${billId}`}
          >
            <h2 id={`bill-payment-title-${billId}`}>Record payment · {billNumber}</h2>
            <p>Remaining balance: ₹{due.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</p>
            <form onSubmit={submit}>
              <label>
                Amount received (₹)
                <input
                  type="number"
                  min="0.01"
                  max={due.toFixed(2)}
                  step="0.01"
                  value={amount}
                  onChange={(event) => setAmount(event.target.value)}
                  required
                />
              </label>
              <label>
                Payment date
                <input
                  type="date"
                  value={paymentDate}
                  onChange={(event) => setPaymentDate(event.target.value)}
                  required
                />
              </label>
              <label>
                Payment mode
                <select value={paymentMode} onChange={(event) => setPaymentMode(event.target.value)}>
                  <option value="CASH">Cash</option>
                  <option value="UPI">UPI</option>
                  <option value="BANK_TRANSFER">Bank transfer</option>
                  <option value="OTHER">Other</option>
                  <option value="UNKNOWN">Unknown</option>
                </select>
              </label>
              <label>
                Reference number (optional)
                <input value={referenceNumber} onChange={(event) => setReferenceNumber(event.target.value)} />
              </label>
              <label className="bill-payment-wide">
                Remarks (optional)
                <input value={remarks} onChange={(event) => setRemarks(event.target.value)} />
              </label>
              {error && <div className="alert bill-payment-wide" role="alert">{error}</div>}
              <div className="bill-payment-footer bill-payment-wide">
                <button type="button" className="secondary" disabled={saving} onClick={() => setOpen(false)}>
                  Cancel
                </button>
                <button type="submit" className="primary" disabled={saving}>
                  {saving ? 'Saving…' : 'Record payment'}
                </button>
              </div>
            </form>
          </section>
        </div>
      )}
    </>
  );
}
