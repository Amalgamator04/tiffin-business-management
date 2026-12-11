export const API_BASE_URL=import.meta.env.VITE_API_BASE_URL||'http://localhost:8000/api';
export function getToken(){return localStorage.getItem('access_token')}
let refreshPromise:Promise<string|null>|null=null;
class ApiError extends Error{
  constructor(message:string,public status:number){super(message)}
}
function errorMessage(data:unknown):string{if(data&&typeof data==='object'){const fields=data as Record<string,unknown>;if(typeof fields.detail==='string')return fields.detail;return Object.entries(fields).map(([field,value])=>`${field}: ${Array.isArray(value)?value.join(' '):typeof value==='string'?value:JSON.stringify(value)}`).join(' ')}return typeof data==='string'?data:'Unexpected server response'}
async function refreshAccessToken():Promise<string|null>{
  if(refreshPromise)return refreshPromise;
  refreshPromise=(async()=>{
    const refreshToken=localStorage.getItem('refresh_token');
    if(!refreshToken)return null;
    const response=await fetch(`${API_BASE_URL}/auth/token/refresh/`,{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({refresh:refreshToken}),
    });
    if(!response.ok)return null;
    const data=await response.json() as {access?:string;refresh?:string};
    if(!data.access)return null;
    localStorage.setItem('access_token',data.access);
    if(data.refresh)localStorage.setItem('refresh_token',data.refresh);
    return data.access;
  })().finally(()=>{refreshPromise=null});
  return refreshPromise;
}
async function request<T>(path:string,options:RequestInit={},token?:string|null):Promise<T>{
  const headers=new Headers(options.headers);
  if(options.body instanceof FormData)headers.delete('Content-Type');else headers.set('Content-Type','application/json');
  if(token)headers.set('Authorization',`Bearer ${token}`);
  const response=await fetch(`${API_BASE_URL}${path}`,{...options,headers});
  const body=await response.text();
  let data:unknown=null;
  try{data=body?JSON.parse(body):null}catch{if(!response.ok)throw new Error(`Server error (${response.status}). Check the backend log for details.`);throw new Error(`Unexpected server response (HTTP ${response.status}); expected JSON.`)}
  if(!response.ok)throw new ApiError(errorMessage(data),response.status);
  if(data===null)throw new Error(`Unexpected empty server response (HTTP ${response.status}).`);
  return data as T;
}
export async function api<T>(path:string,options:RequestInit={}):Promise<T>{
  const token=getToken();
  try{return await request<T>(path,options,token)}
  catch(error){
    if(!(error instanceof ApiError)||error.status!==401)return Promise.reject(error);
    const shouldRefresh=path!=='/auth/token/'&&path!=='/auth/token/refresh/';
    if(!shouldRefresh)throw error;
    let refreshedToken:string|null;
    try{refreshedToken=await refreshAccessToken()}
    catch(refreshError){
      localStorage.removeItem('access_token');
      localStorage.removeItem('refresh_token');
      throw refreshError;
    }
    if(!refreshedToken){
      localStorage.removeItem('access_token');
      localStorage.removeItem('refresh_token');
      throw error;
    }
    try{return await request<T>(path,options,refreshedToken)}
    catch(retryError){
      localStorage.removeItem('access_token');
      localStorage.removeItem('refresh_token');
      throw retryError;
    }
  }
}
export type Customer={id:string;customer_code:string;name:string;display_name:string;distinguishing_label:string;phone_number:string;is_active:boolean};
export type Order={id:string;order_number:string;customer:string;customer_name:string;order_date:string;breakfast_amount:string;lunch_amount:string;extra_amount:string;remarks:string;billing_status:string;total:string};
