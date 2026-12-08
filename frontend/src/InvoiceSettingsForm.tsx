import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from './api';

type InvoiceSettings = {
  business_name: string;
  tagline: string;
  business_address: string;
  phone_number: string;
  email: string;
  logo: string | null;
  upi_id: string;
  payment_instructions: string;
  footer_message: string;
  theme: 'TERRACOTTA';
};

const emptySettings: InvoiceSettings = {
  business_name: '',
  tagline: '',
  business_address: '',
  phone_number: '',
  email: '',
  logo: null,
  upi_id: '',
  payment_instructions: '',
  footer_message: 'Thank you for choosing us. We appreciate your business!',
  theme: 'TERRACOTTA',
};

export default function InvoiceSettingsForm() {
  const [settings, setSettings] = useState(emptySettings);
  const [logoFile, setLogoFile] = useState<File | null>(null);
  const [clearLogo, setClearLogo] = useState(false);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [logoPreview, setLogoPreview] = useState<string | null>(null);
  const invoiceSettings = useQuery({
    queryKey: ['invoice-settings'],
    queryFn: () => api<InvoiceSettings>('/invoice-settings/'),
  });

  useEffect(() => {
    if (invoiceSettings.data) {
      setSettings(invoiceSettings.data);
      setLogoFile(null);
      setClearLogo(false);
    }
  }, [invoiceSettings.data]);

  useEffect(() => {
    if (!logoFile) {
      setLogoPreview(null);
      return;
    }
    const url = URL.createObjectURL(logoFile);
    setLogoPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [logoFile]);

  function update<K extends keyof InvoiceSettings>(key: K, value: InvoiceSettings[K]) {
    setSettings((current) => ({ ...current, [key]: value }));
  }

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage('');
    setError('');
    setSaving(true);
    const formData = new FormData();
    formData.append('business_name', settings.business_name);
    formData.append('tagline', settings.tagline);
    formData.append('business_address', settings.business_address);
    formData.append('phone_number', settings.phone_number);
    formData.append('email', settings.email);
    formData.append('upi_id', settings.upi_id);
    formData.append('payment_instructions', settings.payment_instructions);
    formData.append('footer_message', settings.footer_message);
    formData.append('theme', settings.theme);
    if (logoFile) formData.append('logo', logoFile);
    if (clearLogo) formData.append('clear_logo', 'true');

    try {
      const saved = await api<InvoiceSettings>('/invoice-settings/', {
        method: 'PATCH',
        body: formData,
      });
      setSettings(saved);
      setLogoFile(null);
      setClearLogo(false);
      setMessage('Invoice settings saved.');
    } catch (saveError) {
      setError((saveError as Error).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="panel invoice-settings-panel">
      <div className="panel-head">
        <div>
          <h2>Invoice business details</h2>
          <p>These details appear on customer invoices and PDF exports.</p>
        </div>
      </div>
      {invoiceSettings.error && <div className="alert" role="alert">{(invoiceSettings.error as Error).message}</div>}
      {error && <div className="alert" role="alert">{error}</div>}
      {message && <div className="success-text" role="status">{message}</div>}
      {invoiceSettings.isLoading ? <div className="empty">Loading invoice settings…</div> : (
        <form className="invoice-settings-form" onSubmit={save}>
          <label>
            Business name
            <input required maxLength={160} value={settings.business_name} onChange={(event) => update('business_name', event.target.value)} />
          </label>
          <label>
            Tagline
            <input maxLength={200} value={settings.tagline} onChange={(event) => update('tagline', event.target.value)} />
          </label>
          <label className="invoice-settings-wide">
            Business address
            <textarea rows={2} value={settings.business_address} onChange={(event) => update('business_address', event.target.value)} />
          </label>
          <label>
            Contact number
            <input maxLength={30} value={settings.phone_number} onChange={(event) => update('phone_number', event.target.value)} />
          </label>
          <label>
            Email
            <input type="email" value={settings.email} onChange={(event) => update('email', event.target.value)} />
          </label>
          <label>
            UPI ID
            <input maxLength={120} value={settings.upi_id} onChange={(event) => update('upi_id', event.target.value)} />
          </label>
          <label className="invoice-settings-wide">
            Payment instructions
            <textarea rows={2} value={settings.payment_instructions} onChange={(event) => update('payment_instructions', event.target.value)} />
          </label>
          <label className="invoice-settings-wide">
            Invoice footer message
            <input maxLength={240} value={settings.footer_message} onChange={(event) => update('footer_message', event.target.value)} />
          </label>
          <label>
            Invoice theme
            <select value={settings.theme} onChange={(event) => update('theme', event.target.value as InvoiceSettings['theme'])}>
              <option value="TERRACOTTA">Terracotta, Burnt Orange &amp; Olive</option>
            </select>
          </label>
          <label>
            Business logo (PNG or JPEG, max 3 MB)
            <input
              type="file"
              accept="image/png,image/jpeg"
              onChange={(event) => {
                setLogoFile(event.target.files?.[0] || null);
                setClearLogo(false);
              }}
            />
          </label>
          {(logoPreview || (settings.logo && !clearLogo)) && (
            <div className="invoice-logo-preview">
              <img src={logoPreview || settings.logo || ''} alt="Business logo preview" />
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  setLogoFile(null);
                  setClearLogo(true);
                }}
              >
                Remove logo
              </button>
            </div>
          )}
          <div className="invoice-settings-wide form-footer">
            <button type="submit" className="primary" disabled={saving || !settings.business_name.trim()}>
              {saving ? 'Saving…' : 'Save invoice settings'}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
