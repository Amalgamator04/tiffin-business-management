import {useState} from 'react'; import {NavLink,Route,Routes,useNavigate,useLocation} from 'react-router-dom'; import {LayoutDashboard,Users,ClipboardList,ReceiptIndianRupee,Wallet,FileBarChart,Settings,LogOut,Menu,Plus,Search,RefreshCw,CircleAlert} from 'lucide-react'; import {useQuery} from '@tanstack/react-query'; import {api,getToken} from './api'; import {CustomerManagement,OrderManagement} from './ManagementPages'; import DashboardPage from './DashboardPage'; import ReportsPage from './ReportsPage'; import UnpaidBillsPage from './UnpaidBillsPage'; import InvoicePdfActions,{fetchInvoicePdf,savePdf} from './InvoicePdfActions'; import InvoiceSettingsForm from './InvoiceSettingsForm'; import BillPaymentAction from './BillPaymentAction';
const nav=[['Overview','/',LayoutDashboard],['Customers','/customers',Users],['Daily Orders','/orders',ClipboardList],['Billing','/billing',ReceiptIndianRupee],['Unpaid Bills','/unpaid-bills',CircleAlert],['Payments','/payments',Wallet],['Reports','/reports',FileBarChart],['Settings','/settings',Settings]] as const;
function Shell(){const [open,setOpen]=useState(false);const navigate=useNavigate();return <div className="shell"><aside className={open?'sidebar open':'sidebar'}><div className="brand"><div className="brand-icon">T</div><div><b>TiffinDesk</b><small>BUSINESS MANAGER</small></div></div><div className="nav-label">WORKSPACE</div>{nav.map(([label,path,Icon])=><NavLink key={path} to={path} onClick={()=>setOpen(false)} className={({isActive})=>isActive?'nav-item active':'nav-item'}><Icon size={18}/>{label}</NavLink>)}<div className="sidebar-bottom"><div className="profile"><div className="avatar">O</div><div><b>Business Owner</b><small>Administrator</small></div></div><button className="logout" onClick={()=>{localStorage.clear();navigate('/login')}}><LogOut size={16}/> Sign out</button></div></aside><main className="main"><header className="topbar"><button className="icon-button mobile" onClick={()=>setOpen(!open)}><Menu/></button><div className="breadcrumb">Workspace <span>/</span> <b>Business overview</b></div><div className="top-actions"><span className="live-dot"/> All systems operational <div className="avatar">O</div></div></header><div className="content"><Routes><Route path="/" element={<Dashboard/>}/><Route path="/customers" element={<Customers/>}/><Route path="/orders" element={<Orders/>}/><Route path="/billing" element={<Billing/>}/><Route path="/unpaid-bills" element={<UnpaidBillsPage/>}/><Route path="/payments" element={<Payments/>}/><Route path="/reports" element={<Reports/>}/><Route path="/settings" element={<SettingsPage/>}/><Route path="/login" element={<Login/>}/></Routes></div></main></div>}
function Dashboard(){return <DashboardPage/>}
function Customers(){return <CustomerManagement/>}
function Orders(){return <OrderManagement/>}
function Billing(){
  const today=new Date().toISOString().slice(0,10);
  const [customer,setCustomer]=useState('');
  const [invoicePaymentStatus,setInvoicePaymentStatus]=useState('ALL');
  const [invoiceSearch,setInvoiceSearch]=useState('');
  const [startDate,setStartDate]=useState(today.slice(0,8)+'01');
  const [endDate,setEndDate]=useState(today);
  const [billDate,setBillDate]=useState(today);
  const [selectedOrders,setSelectedOrders]=useState<string[]>([]);
  const [message,setMessage]=useState('');
  const [error,setError]=useState('');
  const [isGenerating,setIsGenerating]=useState(false);
  const {data:customers}=useQuery({queryKey:['customers'],queryFn:()=>api<any>('/customers/?page_size=200')});
  const {data:unbilledData,refetch,isLoading,error:unbilledError}=useQuery({
    queryKey:['unbilled',startDate,endDate],
    queryFn:()=>api<any>(`/bills/unbilled/?from_date=${startDate}&to_date=${endDate}`),
  });
  const {data:billsData,refetch:refreshBills}=useQuery({
    queryKey:['bills',invoicePaymentStatus,invoiceSearch],
    queryFn:()=>{
      const parameters=new URLSearchParams({payment_status:invoicePaymentStatus,page_size:'200'});
      if(invoiceSearch.trim())parameters.set('search',invoiceSearch.trim());
      return api<any>(`/bills/?${parameters.toString()}`);
    },
  });
  const orders=unbilledData?.results||unbilledData||[];
  const bills=billsData?.results||billsData||[];
  const customerOrders=orders.filter((order:any)=>!customer||order.customer===customer);
  const visibleOrderIds=new Set(customerOrders.map((order:any)=>order.id));
  const selectedOrderIds=selectedOrders.filter((id)=>visibleOrderIds.has(id));
  const selectedTotal=customerOrders
    .filter((order:any)=>selectedOrderIds.includes(order.id))
    .reduce((total:number,order:any)=>total+Number(order.breakfast_amount)+Number(order.lunch_amount)+Number(order.extra_amount),0);

  function toggleOrder(id:string){
    setSelectedOrders((current)=>current.includes(id)?current.filter((item)=>item!==id):[...current,id]);
  }

  async function generateBill(){
    setError('');
    setMessage('');
    if(!customer){
      setError('Select one customer before generating an invoice.');
      return;
    }
    if(!selectedOrderIds.length){
      setError('Select at least one unbilled order for this customer.');
      return;
    }
    if(startDate>endDate){
      setError('Period start must be on or before period end.');
      return;
    }
    setIsGenerating(true);
    try{
      let bill:any;
      try{
        bill=await api<any>('/bills/finalize/',{
          method:'POST',
          body:JSON.stringify({
            customer_id:customer,
            order_ids:selectedOrderIds,
            billing_period_start:startDate,
            billing_period_end:endDate,
            bill_date:billDate,
          }),
        });
      }catch(err){
        setError((err as Error).message);
        return;
      }
      setSelectedOrders([]);
      setMessage(`Invoice ${bill.bill_number} finalized for ${money(bill.grand_total)}.`);
      try{
        const pdf=await fetchInvoicePdf(bill.id,false);
        savePdf(pdf,bill.bill_number);
        setMessage(`Invoice ${bill.bill_number} finalized. Its PDF download has started.`);
      }catch(err){
        setError(`Invoice ${bill.bill_number} was finalized, but its PDF could not be generated or downloaded: ${(err as Error).message}`);
      }
      try{
        const [ordersRefresh,billsRefresh]=await Promise.all([refetch(),refreshBills()]);
        if(ordersRefresh.isError||billsRefresh.isError){
          setError(`Invoice ${bill.bill_number} was generated, but one or more lists could not be refreshed.`);
        }
      }catch(err){
        setError(`Invoice ${bill.bill_number} was generated, but the lists could not be refreshed: ${(err as Error).message}`);
      }
    }finally{
      setIsGenerating(false);
    }
  }

  return <><PageTitle title="Billing" subtitle="Review unbilled orders and generate customer invoices."/>
    {error&&<div className="alert" role="alert">{error}</div>}
    {unbilledError&&<div className="alert" role="alert">{(unbilledError as Error).message}</div>}
    {message&&<div className="success-text" role="status">{message}</div>}
    {!customer&&<div className="alert info-alert">Select one customer to enable order selection and invoice generation.</div>}
    <section className="panel">
      <div className="panel-head"><div><h2>Generate invoice</h2><p>Select one customer’s unbilled orders within the billing period.</p></div><button className="secondary" onClick={()=>refetch()}><RefreshCw size={15}/> Refresh</button></div>
      <div className="report-filters billing-filters">
        <label>Customer<select value={customer} onChange={(event)=>{setCustomer(event.target.value);setSelectedOrders([]);}}><option value="">Select customer</option>{(customers?.results||customers||[]).map((item:any)=><option value={item.id} key={item.id}>{item.name} · {item.customer_code}</option>)}</select></label>
        <label>Period start<input type="date" value={startDate} onChange={(event)=>{setStartDate(event.target.value);setSelectedOrders([]);}}/></label>
        <label>Period end<input type="date" value={endDate} onChange={(event)=>{setEndDate(event.target.value);setSelectedOrders([]);}}/></label>
        <label>Invoice date<input type="date" value={billDate} onChange={(event)=>setBillDate(event.target.value)}/></label>
      </div>
      <div className="table-wrap">
        <table><thead><tr><th>Select</th><th>Customer</th><th>Order date</th><th>Breakfast</th><th>Lunch</th><th>Extra</th><th>Total</th></tr></thead>
          <tbody>{isLoading?<tr><td colSpan={7} className="empty">Loading unbilled orders…</td></tr>:customerOrders.length?customerOrders.map((order:any)=>{
            const total=Number(order.breakfast_amount)+Number(order.lunch_amount)+Number(order.extra_amount);
            return <tr key={order.id}><td><input aria-label={`Select order ${order.order_number}`} type="checkbox" disabled={!customer} checked={selectedOrderIds.includes(order.id)} onChange={()=>toggleOrder(order.id)}/></td><td>{order.customer_name||order.customer}</td><td>{order.order_date}</td><td>{money(order.breakfast_amount)}</td><td>{money(order.lunch_amount)}</td><td>{money(order.extra_amount)}</td><td>{money(total)}</td></tr>;
          }):<tr><td colSpan={7} className="empty">No unbilled orders for this customer and period.</td></tr>}</tbody>
        </table>
      </div>
      <div className="form-footer billing-footer"><strong>{selectedOrderIds.length} selected · {money(selectedTotal)}</strong><button className="primary" type="button" disabled={isGenerating||!customer||!selectedOrderIds.length||isLoading} onClick={generateBill}>{isGenerating?'Generating…':'Generate invoice'}</button></div>
    </section>
    <section className="panel"><div className="panel-head"><div><h2>Invoices</h2><p>Choose a payment status to view finalized paid, partially paid, or unpaid invoices.</p></div><button className="secondary" onClick={()=>refreshBills()}><RefreshCw size={15}/> Refresh</button></div>
      <div className="invoice-list-filters">
        <label className="invoice-status-filter">Payment status<select value={invoicePaymentStatus} onChange={(event)=>setInvoicePaymentStatus(event.target.value)}><option value="ALL">All invoices</option><option value="PAID">Paid</option><option value="PARTIAL">Partially paid</option><option value="UNPAID">Unpaid</option></select></label>
        <label className="invoice-search-filter">Search invoices<input type="search" value={invoiceSearch} onChange={(event)=>setInvoiceSearch(event.target.value)} placeholder="Customer name or customer ID"/></label>
      </div>
      <Table headers={['Invoice','Customer','Bill date','Billing period','Amount','Invoice status','Payment status','Actions']} rows={bills.map((bill:any)=>[bill.bill_number,bill.customer_name||bill.customer,bill.bill_date,`${bill.billing_period_start} to ${bill.billing_period_end}`,money(bill.grand_total),bill.status,bill.payment_status,<div className="bill-table-actions" key={bill.id}><InvoicePdfActions billId={bill.id} billNumber={bill.bill_number}/>{bill.payment_status!=='PAID'&&<BillPaymentAction billId={bill.id} billNumber={bill.bill_number} balanceDue={bill.balance_due} onRecorded={()=>{void refreshBills()}}/>}</div>])} empty="No invoices match this payment status."/>
    </section>
  </>;
}
function Payments(){const [customer,setCustomer]=useState('');const [amount,setAmount]=useState('');const [date,setDate]=useState(new Date().toISOString().slice(0,10));const [mode,setMode]=useState('UPI');const [remarks,setRemarks]=useState('');const [message,setMessage]=useState('');const {data:customers}=useQuery({queryKey:['customers'],queryFn:()=>api<any>('/customers/?page_size=200')});const {data,refetch}=useQuery({queryKey:['payments'],queryFn:()=>api<any>('/payments/')});async function submit(e:React.FormEvent){e.preventDefault();try{await api('/payments/',{method:'POST',body:JSON.stringify({customer,payment_date:date,amount,payment_mode:mode,remarks})});setMessage('Payment recorded. Allocate it separately to bills or advance credit.');setAmount('');refetch()}catch(err){setMessage((err as Error).message)}}const rows=data?.results||data||[];return <><PageTitle title="Payments" subtitle="Record payments independently from bill allocation."/><div className="panel form-panel"><h2>Record payment</h2><form onSubmit={submit} className="order-form"><label className="wide">Customer<select required value={customer} onChange={e=>setCustomer(e.target.value)}><option value="">Select customer</option>{(customers?.results||customers||[]).map((c:any)=><option value={c.id} key={c.id}>{c.name} — {c.customer_code}</option>)}</select></label><label>Payment date<input type="date" value={date} onChange={e=>setDate(e.target.value)}/></label><label>Amount (₹)<input type="number" min="0.01" step="0.01" required value={amount} onChange={e=>setAmount(e.target.value)}/></label><label>Mode<select value={mode} onChange={e=>setMode(e.target.value)}><option>UPI</option><option>CASH</option><option>BANK_TRANSFER</option><option>OTHER</option><option>UNKNOWN</option></select></label><label className="wide">Remarks<input value={remarks} onChange={e=>setRemarks(e.target.value)}/></label><div className="wide form-footer"><button className="primary">Save payment</button>{message&&<span className="success-text">{message}</span>}</div></form></div><div className="panel"><h2>Payment history</h2><Table headers={['Payment','Customer','Date','Amount','Mode']} rows={rows.map((p:any)=>[p.payment_number,p.customer,p.payment_date,money(p.amount),p.payment_mode])} empty="No payments recorded."/></div></>}
function Reports(){return <ReportsPage/>}
function SettingsPage(){return <><PageTitle title="Settings & integrations" subtitle="Configure your business and connected services."/><InvoiceSettingsForm/><div className="panel"><h2>Google Sheets integration</h2><p className="panel-sub">PostgreSQL remains the source of truth. Add server-side Google credentials and spreadsheet ID before enabling synchronization.</p><span className="pill amber-pill">Not configured</span><p className="muted">See docs/GOOGLE_SHEETS_SYNC.md for setup and security notes.</p></div></>}
function Login(){const [username,setUsername]=useState('');const [password,setPassword]=useState('');const [error,setError]=useState('');const navigate=useNavigate();const location=useLocation();const registrationComplete=location.state?.registrationComplete;async function submit(e:React.FormEvent){e.preventDefault();setError('');try{const result=await api<any>('/auth/token/',{method:'POST',body:JSON.stringify({username,password})});localStorage.setItem('access_token',result.access);localStorage.setItem('refresh_token',result.refresh);navigate('/')}catch(err){setError((err as Error).message)}}return <div className="login-wrap"><div className="panel login-card"><div className="brand-icon">T</div><h1>Welcome back</h1><p>Sign in to your business workspace.</p>{registrationComplete&&<div className="success-text" role="status">Account created. You can now sign in.</div>}<form onSubmit={submit}><label>Username<input value={username} onChange={e=>setUsername(e.target.value)} required autoComplete="username"/></label><label>Password<input type="password" value={password} onChange={e=>setPassword(e.target.value)} required autoComplete="current-password"/></label>{error&&<div className="alert" role="alert">{error}</div>}<button className="primary full">Sign in</button></form><p className="auth-switch">New here? <NavLink to="/register">Create an account</NavLink></p></div></div>}
function Register(){const [username,setUsername]=useState('');const [email,setEmail]=useState('');const [password,setPassword]=useState('');const [passwordConfirm,setPasswordConfirm]=useState('');const [error,setError]=useState('');const navigate=useNavigate();async function submit(e:React.FormEvent){e.preventDefault();setError('');try{await api('/auth/register/',{method:'POST',body:JSON.stringify({username,email,password,password_confirm:passwordConfirm})});navigate('/login',{state:{registrationComplete:true}})}catch(err){setError((err as Error).message)}}return <div className="login-wrap"><div className="panel login-card"><div className="brand-icon">T</div><h1>Create your account</h1><p>Register to access your business workspace.</p><form onSubmit={submit}><label>Username<input value={username} onChange={e=>setUsername(e.target.value)} required autoComplete="username"/></label><label>Email (optional)<input type="email" value={email} onChange={e=>setEmail(e.target.value)} autoComplete="email"/></label><label>Password<input type="password" value={password} onChange={e=>setPassword(e.target.value)} required autoComplete="new-password"/></label><label>Confirm password<input type="password" value={passwordConfirm} onChange={e=>setPasswordConfirm(e.target.value)} required autoComplete="new-password"/></label>{error&&<div className="alert" role="alert">{error}</div>}<button className="primary full">Create account</button></form><p className="auth-switch">Already registered? <NavLink to="/login">Sign in</NavLink></p></div></div>}
function PageTitle({title,subtitle}:{title:string;subtitle:string}){return <div className="page-heading"><div><h1>{title}</h1><p>{subtitle}</p></div></div>}
function Table({headers,rows,empty}:{headers:string[];rows:any[][];empty:string}){return <div className="table-wrap"><table><thead><tr>{headers.map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{rows.length?rows.map((r,i)=><tr key={i}>{r.map((v,j)=><td key={j}>{v}</td>)}</tr>):<tr><td colSpan={headers.length} className="empty">{empty}</td></tr>}</tbody></table></div>}
function ErrorBox({error}:{error:string}){return <div className="alert">{error}</div>}
function money(v:any){return `₹${Number(v||0).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2})}`}
export default function App(){const location=useLocation();if(!getToken()){if(location.pathname==='/register')return <Register/>;return <Login/>}return <Shell/>}
