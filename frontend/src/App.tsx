import {useEffect,useRef,useState} from 'react'; import {NavLink,Route,Routes,useNavigate,useLocation} from 'react-router-dom'; import {LayoutDashboard,Users,ClipboardList,ReceiptIndianRupee,Wallet,FileBarChart,Settings,LogOut,Menu,Plus,Search,RefreshCw,CircleAlert,Pencil,Save,X} from 'lucide-react'; import {useQuery} from '@tanstack/react-query'; import {API_BASE_URL,api,getToken} from './api'; import {CustomerManagement,OrderManagement} from './ManagementPages'; import DashboardPage from './DashboardPage'; import ReportsPage from './ReportsPage'; import UnpaidBillsPage from './UnpaidBillsPage'; import InvoicePdfActions,{fetchInvoicePdf,savePdf} from './InvoicePdfActions'; import InvoiceSettingsForm from './InvoiceSettingsForm'; import BillPaymentAction from './BillPaymentAction';
import CustomerLink from './CustomerLink';
type BillingOrderSummary={customer_id:string;customer_name:string;customer_code:string;order_count:number;billed_order_count:number;unbilled_order_count:number;billed_amount:string;unbilled_amount:string;source_paid_order_count:number;source_unpaid_order_count:number;unknown_source_payment_order_count:number;first_unbilled_date:string|null;last_unbilled_date:string|null};
type BillingOrder={id:string;order_date:string;breakfast_amount:string;lunch_amount:string;extra_amount:string;remarks:string;billing_status:string;source_payment_status:string;entry_source:string;bill:{id:string;bill_number:string}|null};
type BillingOrderEdit=Pick<BillingOrder,'id'|'order_date'|'breakfast_amount'|'lunch_amount'|'extra_amount'|'remarks'>;
type PaymentCustomer={id:string;name:string;display_name:string;customer_code:string};
type PaymentCustomerResponse=PaymentCustomer[]|{results:PaymentCustomer[]};
type PaymentRecord={payment_number:string;customer:string;customer_name:string;payment_date:string;amount:string;payment_mode:string};
type PaymentResponse=PaymentRecord[]|{results:PaymentRecord[]};
const nav=[['Overview','/',LayoutDashboard],['Customers','/customers',Users],['Daily Orders','/orders',ClipboardList],['Billing','/billing',ReceiptIndianRupee],['Unpaid Bills','/unpaid-bills',CircleAlert],['Payments','/payments',Wallet],['Reports','/reports',FileBarChart],['Settings','/settings',Settings]] as const;
function Shell(){const [open,setOpen]=useState(false);const navigate=useNavigate();return <div className="shell"><aside className={open?'sidebar open':'sidebar'}><div className="brand"><div className="brand-icon">T</div><div><b>TiffinDesk</b><small>BUSINESS MANAGER</small></div></div><div className="nav-label">WORKSPACE</div>{nav.map(([label,path,Icon])=><NavLink key={path} to={path} onClick={()=>setOpen(false)} className={({isActive})=>isActive?'nav-item active':'nav-item'}><Icon size={18}/>{label}</NavLink>)}<div className="sidebar-bottom"><div className="profile"><div className="avatar">O</div><div><b>Business Owner</b><small>Administrator</small></div></div><button className="logout" onClick={()=>{localStorage.clear();navigate('/login')}}><LogOut size={16}/> Sign out</button></div></aside><main className="main"><header className="topbar"><button className="icon-button mobile" onClick={()=>setOpen(!open)}><Menu/></button><div className="breadcrumb">Workspace <span>/</span> <b>Business overview</b></div><div className="top-actions"><span className="live-dot"/> All systems operational <div className="avatar">O</div></div></header><div className="content"><Routes><Route path="/" element={<Dashboard/>}/><Route path="/customers" element={<Customers/>}/><Route path="/customers/:customerId" element={<Customers/>}/><Route path="/orders" element={<Orders/>}/><Route path="/billing" element={<Billing/>}/><Route path="/unpaid-bills" element={<UnpaidBillsPage/>}/><Route path="/payments" element={<Payments/>}/><Route path="/reports" element={<Reports/>}/><Route path="/settings" element={<SettingsPage/>}/><Route path="/login" element={<Login/>}/></Routes></div></main></div>}
function Dashboard(){return <DashboardPage/>}
function Customers(){return <CustomerManagement/>}
function Orders(){return <OrderManagement/>}
function Billing(){
  const location=useLocation();
  const navigate=useNavigate();
  const today=new Date().toISOString().slice(0,10);
  const [customer,setCustomer]=useState('');
  const [customerSearch,setCustomerSearch]=useState('');
  const [customerDropdownOpen,setCustomerDropdownOpen]=useState(false);
  const [activeCustomerOption,setActiveCustomerOption]=useState(0);
  const [reviewCustomerId,setReviewCustomerId]=useState<string|null>(null);
  const [editingOrder,setEditingOrder]=useState<BillingOrderEdit|null>(null);
  const [invoicePaymentStatus,setInvoicePaymentStatus]=useState('ALL');
  const [startDate,setStartDate]=useState(today.slice(0,8)+'01');
  const [endDate,setEndDate]=useState(today);
  const [unbilledFromDate,setUnbilledFromDate]=useState('');
  const [unbilledToDate,setUnbilledToDate]=useState('');
  const [billDate,setBillDate]=useState(today);
  const [selectedOrders,setSelectedOrders]=useState<string[]>([]);
  const [message,setMessage]=useState('');
  const [error,setError]=useState('');
  const [isGenerating,setIsGenerating]=useState(false);
  const invoicePanelRef=useRef<HTMLElement|null>(null);
  const invoiceListRef=useRef<HTMLElement|null>(null);
  const {data:billingOrderData,refetch:refreshBillingOrders,isLoading:isBillingOrdersLoading,error:billingOrdersError}=useQuery({
    queryKey:['billing-orders',customer,startDate,endDate],
    enabled:Boolean(customer),
    queryFn:()=>api<BillingOrder[]>(`/orders/billing-orders/?${new URLSearchParams({customer,from_date:startDate,to_date:endDate})}`),
  });
  const unbilledDateRangeValid=!unbilledFromDate||!unbilledToDate||unbilledFromDate<=unbilledToDate;
  const {data:unbilledCustomerData,refetch:refreshUnbilledCustomerSummary,error:unbilledCustomerError,isLoading:isUnbilledCustomerLoading}=useQuery({
    queryKey:['unbilled-customer-summary',unbilledFromDate,unbilledToDate],
    enabled:unbilledDateRangeValid,
    queryFn:()=>{
      const parameters=new URLSearchParams({unbilled_only:'true'});
      if(unbilledFromDate)parameters.set('from_date',unbilledFromDate);
      if(unbilledToDate)parameters.set('to_date',unbilledToDate);
      return api<BillingOrderSummary[]>(`/orders/billing-summary/?${parameters.toString()}`);
    },
  });
  const {data:billingSummaryData,refetch:refreshBillingSummary,error:billingSummaryError,isLoading:isBillingSummaryLoading}=useQuery({
    queryKey:['order-billing-summary',startDate,endDate],
    queryFn:()=>api<BillingOrderSummary[]>(`/orders/billing-summary/?from_date=${startDate}&to_date=${endDate}`),
  });
  const unbilledCustomers=unbilledCustomerData||[];
  const requestedCustomerId=new URLSearchParams(location.search).get('customer');
  const customerSearchTerms=customerSearch.toLowerCase().replace(/[·]/g,' ').split(/\s+/).filter(Boolean);
  const matchingUnbilledCustomers=unbilledCustomers.filter((item)=>{
    const details=`${item.customer_name} ${item.customer_code}`.toLowerCase();
    return customerSearchTerms.every((term)=>details.includes(term));
  });
  const visibleCustomerOptions=matchingUnbilledCustomers.slice(0,12);
  const selectedUnbilledCustomer=unbilledCustomers.find((item)=>item.customer_id===customer);
  const invoiceSearchTerm=selectedUnbilledCustomer?.customer_name||customerSearch.trim();
  const {data:billsData,refetch:refreshBills}=useQuery({
    queryKey:['bills',invoicePaymentStatus,invoiceSearchTerm],
    queryFn:()=>{
      const parameters=new URLSearchParams({payment_status:invoicePaymentStatus,page_size:'200'});
      if(invoiceSearchTerm)parameters.set('search',invoiceSearchTerm);
      return api<any>(`/bills/?${parameters.toString()}`);
    },
  });
  const billingOrders=billingOrderData||[];
  const billingSummary=billingSummaryData||[];
  const bills=billsData?.results||billsData||[];
  const selectedCustomerSummary=billingSummary.find((item)=>item.customer_id===customer);
  const normalizedCustomerSearch=customerSearch.trim().toLowerCase();
  const visibleBillingSummary=billingSummary.filter((item)=>customer
    ?item.customer_id===customer
    :`${item.customer_name} ${item.customer_code}`.toLowerCase().includes(normalizedCustomerSearch),
  );
  const visibleUnbilledCustomers=unbilledCustomers.filter((item)=>customer
    ?item.customer_id===customer
    :`${item.customer_name} ${item.customer_code}`.toLowerCase().includes(normalizedCustomerSearch),
  );
  const customerOrders=billingOrders;
  const orderKeyCounts=new Map<string,number>();
  customerOrders.forEach((order)=>{
    const key=JSON.stringify([order.order_date,order.breakfast_amount,order.lunch_amount,order.extra_amount,order.remarks]);
    orderKeyCounts.set(key,(orderKeyCounts.get(key)||0)+1);
  });
  const duplicateOrderIds=new Set(customerOrders.filter((order)=>{
    const key=JSON.stringify([order.order_date,order.breakfast_amount,order.lunch_amount,order.extra_amount,order.remarks]);
    return (orderKeyCounts.get(key)||0)>1;
  }).map((order)=>order.id));
  const unbilledOrders=customerOrders.filter((order)=>order.billing_status==='NOT_BILLED');
  const visibleOrderIds=new Set(unbilledOrders.map((order)=>order.id));
  const selectedOrderIds=selectedOrders.filter((id)=>visibleOrderIds.has(id));
  const selectedTotal=unbilledOrders
    .filter((order)=>selectedOrderIds.includes(order.id))
    .reduce((total,order)=>total+Number(order.breakfast_amount)+Number(order.lunch_amount)+Number(order.extra_amount),0);
  useEffect(()=>{
    if(!reviewCustomerId||reviewCustomerId!==customer||isBillingOrdersLoading)return;
    setSelectedOrders(unbilledOrders.map((order)=>order.id));
    setReviewCustomerId(null);
  },[reviewCustomerId,customer,isBillingOrdersLoading,billingOrders]);

  useEffect(()=>{
    if(!requestedCustomerId||!unbilledCustomerData)return;
    const requestedCustomer=unbilledCustomers.find((item)=>item.customer_id===requestedCustomerId);
    if(requestedCustomer){
      reviewUnbilledCustomer(requestedCustomer);
    }else{
      setError('This customer has no unbilled orders available for review.');
    }
    navigate('/billing',{replace:true});
  },[requestedCustomerId,unbilledCustomerData,navigate]);

  function toggleOrder(id:string){
    setSelectedOrders((current)=>current.includes(id)?current.filter((item)=>item!==id):[...current,id]);
  }

  function reviewUnbilledCustomer(item:BillingOrderSummary){
    setCustomer(item.customer_id);
    setCustomerSearch(`${item.customer_name} · ${item.customer_code}`);
    setCustomerDropdownOpen(false);
    setStartDate(unbilledFromDate||item.first_unbilled_date||startDate);
    setEndDate(unbilledToDate||item.last_unbilled_date||endDate);
    setSelectedOrders([]);
    setEditingOrder(null);
    setReviewCustomerId(item.customer_id);
    window.setTimeout(()=>invoicePanelRef.current?.scrollIntoView({behavior:'smooth',block:'start'}),0);
  }

  async function saveOrderChanges(){
    if(!editingOrder)return;
    setError('');
    const {id,...changes}=editingOrder;
    try{
      await api(`/orders/${id}/`,{method:'PATCH',body:JSON.stringify(changes)});
      setEditingOrder(null);
      setSelectedOrders((current)=>current.filter((orderId)=>orderId!==id));
      const [ordersRefresh,summaryRefresh,customersRefresh]=await Promise.all([refreshBillingOrders(),refreshBillingSummary(),refreshUnbilledCustomerSummary()]);
      if(ordersRefresh.isError||summaryRefresh.isError||customersRefresh.isError){
        setError('Order was updated, but its billing status could not be refreshed.');
      }
    }catch(err){
      setError((err as Error).message);
    }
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
        const [ordersRefresh,billsRefresh,summaryRefresh,customersRefresh]=await Promise.all([refreshBillingOrders(),refreshBills(),refreshBillingSummary(),refreshUnbilledCustomerSummary()]);
        if(ordersRefresh.isError||billsRefresh.isError||summaryRefresh.isError||customersRefresh.isError){
          setError(`Invoice ${bill.bill_number} was generated, but one or more lists could not be refreshed.`);
        }
      }catch(err){
        setError(`Invoice ${bill.bill_number} was generated, but the lists could not be refreshed: ${(err as Error).message}`);
      }
      window.setTimeout(()=>invoiceListRef.current?.scrollIntoView({behavior:'smooth',block:'start'}),0);
    }finally{
      setIsGenerating(false);
    }
  }

  return <><PageTitle title="Billing" subtitle="Review unbilled orders and generate customer invoices."/>
    {error&&<div className="alert" role="alert">{error}</div>}
    {billingOrdersError&&<div className="alert" role="alert">{(billingOrdersError as Error).message}</div>}
    {unbilledCustomerError&&<div className="alert" role="alert">{(unbilledCustomerError as Error).message}</div>}
    {message&&<div className="success-text" role="status">{message}</div>}
    {!customer&&<div className="alert info-alert">Search for a customer and select them above, or choose Review &amp; generate from the unbilled customer list.</div>}
    <section className="panel">
      <div className="panel-head"><div><h2>Select customer</h2><p>Search by name or customer code, then choose a customer with unbilled orders.</p></div></div>
      <div className="report-filters billing-filters">
        <label>Customer
          <div className="customer-combobox billing-customer-picker">
            <input
              type="search"
              role="combobox"
              aria-expanded={customerDropdownOpen}
              aria-controls="billing-customer-options"
              aria-activedescendant={customerDropdownOpen&&visibleCustomerOptions.length?`billing-customer-option-${activeCustomerOption}`:undefined}
              aria-autocomplete="list"
              value={customerSearch}
              autoComplete="off"
              placeholder="Search or select a customer name/code"
              onFocus={()=>setCustomerDropdownOpen(true)}
              onBlur={()=>setCustomerDropdownOpen(false)}
              onChange={(event)=>{
                setCustomerSearch(event.target.value);
                setActiveCustomerOption(0);
                setCustomerDropdownOpen(true);
                if(customer){setCustomer('');setSelectedOrders([]);setEditingOrder(null);setReviewCustomerId(null);}
              }}
              onKeyDown={(event)=>{
                if(event.key==='ArrowDown'){
                  event.preventDefault();
                  setCustomerDropdownOpen(true);
                  setActiveCustomerOption((index)=>Math.min(index+1,visibleCustomerOptions.length-1));
                }else if(event.key==='ArrowUp'){
                  event.preventDefault();
                  setActiveCustomerOption((index)=>Math.max(index-1,0));
                }else if(event.key==='Enter'&&customerDropdownOpen&&visibleCustomerOptions[activeCustomerOption]){
                  event.preventDefault();
                  reviewUnbilledCustomer(visibleCustomerOptions[activeCustomerOption]);
                }else if(event.key==='Escape'){
                  setCustomerDropdownOpen(false);
                }
              }}
            />
            {customerDropdownOpen&&<div id="billing-customer-options" className="customer-option-list" role="listbox">
              {visibleCustomerOptions.map((item,index)=><button
                type="button"
                role="option"
                id={`billing-customer-option-${index}`}
                aria-selected={activeCustomerOption===index}
                className="billing-customer-option"
                key={item.customer_id}
                onMouseDown={(event)=>event.preventDefault()}
                onMouseEnter={()=>setActiveCustomerOption(index)}
                onClick={()=>reviewUnbilledCustomer(item)}
              >
                <span className="billing-customer-option-main"><strong>{item.customer_name} · {item.customer_code}</strong><small>{item.unbilled_order_count} unbilled {item.unbilled_order_count===1?'entry':'entries'}</small></span>
                <span className="billing-customer-option-amount">{money(item.unbilled_amount)}</span>
              </button>)}
              {!visibleCustomerOptions.length&&<div className="customer-option-empty">{unbilledCustomers.length?'No matching unbilled customers.':'No unbilled customers available.'}</div>}
              {matchingUnbilledCustomers.length>visibleCustomerOptions.length&&<div className="billing-customer-option-hint">Showing 12 results. Type to narrow the list.</div>}
            </div>}
          </div>
        </label>
      </div>
    </section>
    <section className="panel">
      <div className="panel-head"><div><h2>Customers with orders NOT BILLED</h2><p>Filter unbilled customer totals and dates by order date. Leave the range blank to include all dates.</p></div></div>
      <div className="report-filters billing-filters">
        <label>Order date from<input type="date" value={unbilledFromDate} onChange={(event)=>setUnbilledFromDate(event.target.value)}/></label>
        <label>Order date to<input type="date" value={unbilledToDate} onChange={(event)=>setUnbilledToDate(event.target.value)}/></label>
        <button className="secondary" type="button" disabled={!unbilledFromDate&&!unbilledToDate} onClick={()=>{setUnbilledFromDate('');setUnbilledToDate('');}}>Clear date range</button>
      </div>
      <div className="table-wrap">
        <table><thead><tr><th>Customer</th><th>Unbilled entries</th><th>Unbilled amount</th><th>First unbilled date</th><th>Last unbilled date</th><th></th></tr></thead>
          <tbody>{!unbilledDateRangeValid?<tr><td colSpan={6} className="empty">The start date must be on or before the end date.</td></tr>:isUnbilledCustomerLoading?<tr><td colSpan={6} className="empty">Loading customers with unbilled orders…</td></tr>:visibleUnbilledCustomers.length?visibleUnbilledCustomers.map((item)=>(
            <tr key={item.customer_id} className="unbilled-customer-row"><td className="unbilled-customer-name"><CustomerLink customerId={item.customer_id}>{item.customer_name} · {item.customer_code}</CustomerLink></td><td>{item.unbilled_order_count}</td><td>{money(item.unbilled_amount)}</td><td>{item.first_unbilled_date||'—'}</td><td>{item.last_unbilled_date||'—'}</td><td><button className="primary" type="button" onClick={()=>reviewUnbilledCustomer(item)}>Review &amp; generate</button></td></tr>
          )):<tr><td colSpan={6} className="empty">{unbilledCustomers.length?'No customers match this search.':'No unbilled orders found.'}</td></tr>}</tbody>
        </table>
      </div>
    </section>
    <section className="panel" ref={invoicePanelRef}>
      <div className="panel-head"><div><h2>Generate invoice</h2><p>Select one customer’s unbilled orders within the billing period.</p></div><button className="secondary" onClick={()=>{void refreshBillingOrders();void refreshBillingSummary();}}><RefreshCw size={15}/> Refresh</button></div>
      <div className="report-filters billing-filters">
        <label>Period start<input type="date" value={startDate} onChange={(event)=>{setStartDate(event.target.value);setSelectedOrders([]);setEditingOrder(null);}}/></label>
        <label>Period end<input type="date" value={endDate} onChange={(event)=>{setEndDate(event.target.value);setSelectedOrders([]);setEditingOrder(null);}}/></label>
        <label>Invoice date<input type="date" value={billDate} onChange={(event)=>setBillDate(event.target.value)}/></label>
      </div>
      <div className="panel-head"><div><h3>Bill status by customer</h3><p>Counts and amounts for daily orders in this period. Creating an invoice combines selected unbilled entries for one customer.</p></div><button className="secondary" type="button" onClick={()=>void refreshBillingSummary()}><RefreshCw size={15}/> Refresh status</button></div>
      {billingSummaryError&&<div className="alert" role="alert">{(billingSummaryError as Error).message}</div>}
      <div className="table-wrap">
        <table><thead><tr><th>Customer</th><th>Order entries</th><th>Billed</th><th>Not billed</th><th>Billed amount</th><th>Not billed amount</th><th>PAID (Excel)</th><th>UNPAID (Excel)</th><th>Unknown</th><th></th></tr></thead>
          <tbody>{isBillingSummaryLoading?<tr><td colSpan={10} className="empty">Loading bill status…</td></tr>:visibleBillingSummary.length?visibleBillingSummary.map((item)=>(
            <tr key={item.customer_id} className={item.unbilled_order_count?'unbilled-customer-row':''}><td className={item.unbilled_order_count?'unbilled-customer-name':''}><CustomerLink customerId={item.customer_id}>{item.customer_name} · {item.customer_code}</CustomerLink></td><td>{item.order_count}</td><td>{item.billed_order_count}</td><td className={item.unbilled_order_count?'unbilled-customer-name':''}>{item.unbilled_order_count}</td><td>{money(item.billed_amount)}</td><td>{money(item.unbilled_amount)}</td><td>{item.source_paid_order_count}</td><td>{item.source_unpaid_order_count}</td><td>{item.unknown_source_payment_order_count}</td><td><button className="secondary" type="button" onClick={()=>{setCustomer(item.customer_id);setSelectedOrders([]);setEditingOrder(null);}}>View orders</button></td></tr>
          )):<tr><td colSpan={10} className="empty">{billingSummary.length?'No customers match this search.':'No orders in this date range.'}</td></tr>}</tbody>
        </table>
      </div>
      {customer&&<div className="panel-head"><div><h3><CustomerLink customerId={customer}>{selectedCustomerSummary?.customer_name||'Customer'}</CustomerLink> orders</h3><p>Review &amp; generate preselects this customer’s unbilled entries. You can uncheck any entry before creating the bill. Only NOT BILLED rows can be edited. Imported billed rows without an invoice can create a one-order invoice dated today; Excel payment flags do not create app payment records.</p></div></div>}
      <div className="table-wrap">
        <table><thead><tr><th>Select</th><th>Order date</th><th>Breakfast</th><th>Lunch</th><th>Extra</th><th>Remarks</th><th>Total</th><th>Bill prepared</th><th>PAID (Excel)</th><th>Actions</th></tr></thead>
          <tbody>{isBillingOrdersLoading?<tr><td colSpan={10} className="empty">Loading customer orders…</td></tr>:customerOrders.length?customerOrders.map((order)=>{
            const isEditing=editingOrder?.id===order.id;
            const total=Number(isEditing?editingOrder.breakfast_amount:order.breakfast_amount)+Number(isEditing?editingOrder.lunch_amount:order.lunch_amount)+Number(isEditing?editingOrder.extra_amount:order.extra_amount);
            const isUnbilled=order.billing_status==='NOT_BILLED';
            const isDuplicate=duplicateOrderIds.has(order.id);
            const paidClass=order.source_payment_status==='PAID'?'green-pill':order.source_payment_status==='UNPAID'?'amber-pill':'';
            return <tr key={order.id} className={`${isDuplicate?'duplicate-order-row ':''}${isUnbilled?'unbilled-order-row':''}`}>
              <td>{isUnbilled?<input aria-label={`Select order ${order.id}`} type="checkbox" disabled={isEditing} checked={selectedOrderIds.includes(order.id)} onChange={()=>toggleOrder(order.id)}/>:<span className="muted">Locked</span>}</td>
              <td>{isEditing?<input aria-label="Order date" type="date" value={editingOrder.order_date} onChange={(event)=>setEditingOrder({...editingOrder,order_date:event.target.value})}/>:order.order_date}</td>
              <td>{isEditing?<input aria-label="Breakfast amount" type="number" min="0" step="0.01" value={editingOrder.breakfast_amount} onChange={(event)=>setEditingOrder({...editingOrder,breakfast_amount:event.target.value})}/>:money(order.breakfast_amount)}</td>
              <td>{isEditing?<input aria-label="Lunch amount" type="number" min="0" step="0.01" value={editingOrder.lunch_amount} onChange={(event)=>setEditingOrder({...editingOrder,lunch_amount:event.target.value})}/>:money(order.lunch_amount)}</td>
              <td>{isEditing?<input aria-label="Extra amount" type="number" min="0" step="0.01" value={editingOrder.extra_amount} onChange={(event)=>setEditingOrder({...editingOrder,extra_amount:event.target.value})}/>:money(order.extra_amount)}</td>
              <td>{isEditing?<input aria-label="Remarks" value={editingOrder.remarks} onChange={(event)=>setEditingOrder({...editingOrder,remarks:event.target.value})}/>:order.remarks||'—'}{isDuplicate&&<span className="duplicate-warning">Could be duplicate</span>}</td>
              <td>{money(total)}</td>
              <td>{isUnbilled?<span className="pill unbilled-pill">NOT BILLED</span>:<span className="billed-status"><span className="billed-status-dot" aria-hidden="true"/>Already billed</span>}</td>
              <td><span className={`pill ${paidClass}`}>{order.source_payment_status==='UNKNOWN'?'Not in sheet':order.source_payment_status}</span></td>
              <td>{isEditing?<><button className="table-action" type="button" onClick={()=>void saveOrderChanges()}><Save size={14}/> Save</button><button className="table-action" type="button" onClick={()=>setEditingOrder(null)}><X size={14}/> Cancel</button></>:isUnbilled?<button className="table-action" type="button" onClick={()=>setEditingOrder({id:order.id,order_date:order.order_date,breakfast_amount:order.breakfast_amount,lunch_amount:order.lunch_amount,extra_amount:order.extra_amount,remarks:order.remarks})}><Pencil size={14}/> Edit</button>:order.bill?<InvoicePdfActions billId={order.bill.id} billNumber={order.bill.bill_number} mode="download"/>:order.entry_source==='IMPORT'?<InvoicePdfActions orderId={order.id} mode="create" onInvoiceCreated={()=>{void refreshBillingOrders();void refreshBills();void refreshBillingSummary();}}/>:<span className="muted" title="This billed order has no linked invoice record.">No invoice PDF</span>}</td>
            </tr>;
          }):<tr><td colSpan={10} className="empty">{customer?'No orders for this customer and period.':'Select a customer to review orders.'}</td></tr>}</tbody>
        </table>
      </div>
      <div className="form-footer billing-footer"><strong>{selectedOrderIds.length} unbilled selected · {money(selectedTotal)}</strong><button className="primary" type="button" disabled={isGenerating||Boolean(editingOrder)||!customer||!selectedOrderIds.length||isBillingOrdersLoading} onClick={generateBill}>{isGenerating?'Generating…':'Generate invoice'}</button></div>
    </section>
    <section className="panel" ref={invoiceListRef}><div className="panel-head"><div><h2>Invoices</h2><p>Choose a payment status to view finalized paid, partially paid, or unpaid invoices.</p></div><button className="secondary" onClick={()=>refreshBills()}><RefreshCw size={15}/> Refresh</button></div>
      <div className="invoice-list-filters">
        <label className="invoice-status-filter">Payment status<select value={invoicePaymentStatus} onChange={(event)=>setInvoicePaymentStatus(event.target.value)}><option value="ALL">All invoices</option><option value="PAID">Paid</option><option value="PARTIAL">Partially paid</option><option value="UNPAID">Unpaid</option></select></label>
        <label className="invoice-search-filter">Search invoices<input type="search" value={customerSearch} onChange={(event)=>setCustomerSearch(event.target.value)} placeholder="Customer name or customer ID"/></label>
      </div>
      <Table headers={['Invoice','Customer','Bill date','Billing period','Amount','Invoice status','Payment status','Actions']} rows={bills.map((bill:any)=>[bill.bill_number,<CustomerLink customerId={bill.customer}>{bill.customer_name||bill.customer}</CustomerLink>,bill.bill_date,`${bill.billing_period_start} to ${bill.billing_period_end}`,money(bill.grand_total),bill.status,bill.payment_status,<div className="bill-table-actions" key={bill.id}><InvoicePdfActions billId={bill.id} billNumber={bill.bill_number}/>{bill.payment_status!=='PAID'&&<BillPaymentAction billId={bill.id} billNumber={bill.bill_number} balanceDue={bill.balance_due} onRecorded={()=>{void refreshBills()}}/>}</div>])} empty="No invoices match this payment status."/>
    </section>
  </>;
}
function Payments(){
  const [customer,setCustomer]=useState('');
  const [customerSearch,setCustomerSearch]=useState('');
  const [customerDropdownOpen,setCustomerDropdownOpen]=useState(false);
  const [amount,setAmount]=useState('');
  const [date,setDate]=useState(new Date().toISOString().slice(0,10));
  const [mode,setMode]=useState('UPI');
  const [remarks,setRemarks]=useState('');
  const [message,setMessage]=useState('');
  const customers=useQuery({
    queryKey:['customers','payment-search',customerSearch],
    queryFn:()=>api<PaymentCustomerResponse>(`/customers/?search=${encodeURIComponent(customerSearch)}`),
  });
  const customerRows=customers.data
    ?Array.isArray(customers.data)?customers.data:customers.data.results
    :[];
  const normalizedSearch=customerSearch.trim().toLowerCase();
  const matchingCustomers=customerRows.filter((item)=>{
    const details=`${item.name} ${item.display_name} ${item.customer_code}`.toLowerCase();
    return normalizedSearch.split(/\s+/).filter(Boolean).every((term)=>details.includes(term));
  });
  const {data,refetch}=useQuery({
    queryKey:['payments'],
    queryFn:()=>api<PaymentResponse>('/payments/'),
  });
  const rows=data?(Array.isArray(data)?data:data.results):[];

  async function submit(event:React.FormEvent){
    event.preventDefault();
    if(!customer){
      setMessage('Select a customer from the search results.');
      return;
    }
    try{
      await api('/payments/',{
        method:'POST',
        body:JSON.stringify({customer,payment_date:date,amount,payment_mode:mode,remarks}),
      });
      setMessage('Payment recorded. Allocate it separately to bills or advance credit.');
      setAmount('');
      void refetch();
    }catch(error){
      setMessage((error as Error).message);
    }
  }

  return <>
    <PageTitle title="Payments" subtitle="Record payments independently from bill allocation."/>
    <div className="panel form-panel">
      <h2>Record payment</h2>
      <form onSubmit={submit} className="order-form">
        <label className="wide customer-dropdown-label">
          Customer
          <div className="customer-combobox">
            <input
              type="search"
              role="combobox"
              aria-expanded={customerDropdownOpen}
              aria-controls="payment-customer-options"
              aria-autocomplete="list"
              autoComplete="off"
              required
              value={customerSearch}
              onFocus={()=>setCustomerDropdownOpen(true)}
              onBlur={()=>setCustomerDropdownOpen(false)}
              onChange={(event)=>{
                setCustomerSearch(event.target.value);
                setCustomer('');
                setCustomerDropdownOpen(true);
                setMessage('');
              }}
              placeholder="Choose a customer or search by name / ID"
            />
            {customerDropdownOpen&&<div id="payment-customer-options" className="customer-option-list" role="listbox">
              <button
                type="button"
                role="option"
                aria-selected={!customer}
                onMouseDown={(event)=>event.preventDefault()}
                onClick={()=>{
                  setCustomer('');
                  setCustomerSearch('');
                  setCustomerDropdownOpen(false);
                }}
              >
                Choose a customer
              </button>
              {customers.error&&<div className="customer-option-empty" role="alert">{(customers.error as Error).message}</div>}
              {customers.isFetching&&!customerRows.length&&<div className="customer-option-empty">Searching customers…</div>}
              {matchingCustomers.map((item)=>(
                <button
                  type="button"
                  role="option"
                  aria-selected={customer===item.id}
                  key={item.id}
                  onMouseDown={(event)=>event.preventDefault()}
                  onClick={()=>{
                    setCustomer(item.id);
                    setCustomerSearch(`${item.display_name||item.name} · ${item.customer_code}`);
                    setCustomerDropdownOpen(false);
                    setMessage('');
                  }}
                >
                  {item.display_name||item.name} · {item.customer_code}
                </button>
              ))}
              {!customers.isFetching&&!customers.error&&!matchingCustomers.length&&<div className="customer-option-empty">No matching customers.</div>}
            </div>}
          </div>
        </label>
        <label>Payment date<input type="date" value={date} onChange={(event)=>setDate(event.target.value)}/></label>
        <label>Amount (₹)<input type="number" min="0.01" step="0.01" required value={amount} onChange={(event)=>setAmount(event.target.value)}/></label>
        <label>Mode<select value={mode} onChange={(event)=>setMode(event.target.value)}><option>UPI</option><option>CASH</option><option>BANK_TRANSFER</option><option>OTHER</option><option>UNKNOWN</option></select></label>
        <label className="wide">Remarks<input value={remarks} onChange={(event)=>setRemarks(event.target.value)}/></label>
        <div className="wide form-footer"><button className="primary">Save payment</button>{message&&<span className="success-text">{message}</span>}</div>
      </form>
    </div>
    <div className="panel">
      <h2>Payment history</h2>
      <Table headers={['Payment','Customer','Date','Amount','Mode']} rows={rows.map((payment)=>[payment.payment_number,<CustomerLink customerId={payment.customer}>{payment.customer_name}</CustomerLink>,payment.payment_date,money(payment.amount),payment.payment_mode])} empty="No payments recorded."/>
    </div>
  </>;
}
function Reports(){return <ReportsPage/>}
function SettingsPage(){
  const [isExportingOrders,setIsExportingOrders]=useState(false);
  const [orderExportError,setOrderExportError]=useState('');

  async function exportDatabaseOrders(){
    setIsExportingOrders(true);
    setOrderExportError('');
    try{
      const headers=new Headers();
      const token=getToken();
      if(token)headers.set('Authorization',`Bearer ${token}`);
      const response=await fetch(`${API_BASE_URL}/orders/export-xlsx/`,{headers});
      if(!response.ok)throw new Error(`Order export failed (HTTP ${response.status}).`);
      const file=await response.blob();
      const url=URL.createObjectURL(file);
      const link=document.createElement('a');
      link.href=url;
      link.download=`database-orders-${new Date().toISOString().slice(0,10)}.xlsx`;
      link.click();
      window.setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(error){
      setOrderExportError((error as Error).message);
    }finally{
      setIsExportingOrders(false);
    }
  }

  return <>
    <PageTitle title="Settings & integrations" subtitle="Configure your business and connected services."/>
    <InvoiceSettingsForm/>
    <div className="panel">
      <div className="panel-head">
        <div><h2>Database order export</h2><p>Download one Excel row per order, including imported and manual records.</p></div>
        <button className="table-action" type="button" disabled={isExportingOrders} onClick={()=>void exportDatabaseOrders()}>
          {isExportingOrders?'Preparing…':'Export Excel'}
        </button>
      </div>
      {orderExportError&&<div className="alert" role="alert">{orderExportError}</div>}
    </div>
    <div className="panel">
      <h2>Google Sheets integration</h2>
      <p className="panel-sub">PostgreSQL remains the source of truth. Add server-side Google credentials and spreadsheet ID before enabling synchronization.</p>
      <span className="pill amber-pill">Not configured</span>
      <p className="muted">See docs/GOOGLE_SHEETS_SYNC.md for setup and security notes.</p>
    </div>
  </>;
}
function Login(){const [username,setUsername]=useState('');const [password,setPassword]=useState('');const [error,setError]=useState('');const navigate=useNavigate();const location=useLocation();const registrationComplete=location.state?.registrationComplete;async function submit(e:React.FormEvent){e.preventDefault();setError('');try{const result=await api<any>('/auth/token/',{method:'POST',body:JSON.stringify({username,password})});localStorage.setItem('access_token',result.access);localStorage.setItem('refresh_token',result.refresh);navigate('/')}catch(err){setError((err as Error).message)}}return <div className="login-wrap"><div className="panel login-card"><div className="brand-icon">T</div><h1>Welcome back</h1><p>Sign in to your business workspace.</p>{registrationComplete&&<div className="success-text" role="status">Account created. You can now sign in.</div>}<form onSubmit={submit}><label>Username<input value={username} onChange={e=>setUsername(e.target.value)} required autoComplete="username"/></label><label>Password<input type="password" value={password} onChange={e=>setPassword(e.target.value)} required autoComplete="current-password"/></label>{error&&<div className="alert" role="alert">{error}</div>}<button className="primary full">Sign in</button></form><p className="auth-switch">New here? <NavLink to="/register">Create an account</NavLink></p></div></div>}
function Register(){const [username,setUsername]=useState('');const [email,setEmail]=useState('');const [password,setPassword]=useState('');const [passwordConfirm,setPasswordConfirm]=useState('');const [error,setError]=useState('');const navigate=useNavigate();async function submit(e:React.FormEvent){e.preventDefault();setError('');try{await api('/auth/register/',{method:'POST',body:JSON.stringify({username,email,password,password_confirm:passwordConfirm})});navigate('/login',{state:{registrationComplete:true}})}catch(err){setError((err as Error).message)}}return <div className="login-wrap"><div className="panel login-card"><div className="brand-icon">T</div><h1>Create your account</h1><p>Register to access your business workspace.</p><form onSubmit={submit}><label>Username<input value={username} onChange={e=>setUsername(e.target.value)} required autoComplete="username"/></label><label>Email (optional)<input type="email" value={email} onChange={e=>setEmail(e.target.value)} autoComplete="email"/></label><label>Password<input type="password" value={password} onChange={e=>setPassword(e.target.value)} required autoComplete="new-password"/></label><label>Confirm password<input type="password" value={passwordConfirm} onChange={e=>setPasswordConfirm(e.target.value)} required autoComplete="new-password"/></label>{error&&<div className="alert" role="alert">{error}</div>}<button className="primary full">Create account</button></form><p className="auth-switch">Already registered? <NavLink to="/login">Sign in</NavLink></p></div></div>}
function PageTitle({title,subtitle}:{title:string;subtitle:string}){return <div className="page-heading"><div><h1>{title}</h1><p>{subtitle}</p></div></div>}
function Table({headers,rows,empty}:{headers:string[];rows:any[][];empty:string}){return <div className="table-wrap"><table><thead><tr>{headers.map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{rows.length?rows.map((r,i)=><tr key={i}>{r.map((v,j)=><td key={j}>{v}</td>)}</tr>):<tr><td colSpan={headers.length} className="empty">{empty}</td></tr>}</tbody></table></div>}
function ErrorBox({error}:{error:string}){return <div className="alert">{error}</div>}
function money(v:any){return `₹${Number(v||0).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2})}`}
export default function App(){const location=useLocation();if(!getToken()){if(location.pathname==='/register')return <Register/>;return <Login/>}return <Shell/>}
