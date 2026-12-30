const json = (value, status=200) => new Response(JSON.stringify(value), {
  status,
  headers: {"content-type":"application/json; charset=utf-8", "cache-control":"no-store", ...corsHeaders()},
});
function corsHeaders(){return {"access-control-allow-origin":"*","access-control-allow-methods":"GET,POST,OPTIONS","access-control-allow-headers":"Authorization,Content-Type,X-Admin-Key"};}
const enc = value => new TextEncoder().encode(String(value));
const b64url = bytes => btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/g,"");
const fromB64url = value => Uint8Array.from(atob(value.replace(/-/g,"+").replace(/_/g,"/")+"=".repeat((4-value.length%4)%4)),c=>c.charCodeAt(0));
const clean = (value, max=120) => String(value??"").replace(/[\x00-\x1f\x7f]/g," ").replace(/\s+/g," ").trim().slice(0,max);
const constantTimeEqual = (a,b) => {if(typeof a!=="string"||typeof b!=="string"||a.length!==b.length)return false;let d=0;for(let i=0;i<a.length;i++)d|=a.charCodeAt(i)^b.charCodeAt(i);return d===0;};
const token = () => {const bytes=crypto.getRandomValues(new Uint8Array(48));return Array.from(bytes,b=>b.toString(16).padStart(2,"0")).join("");};
const overlayId = () => `${crypto.randomUUID()}-${b64url(crypto.getRandomValues(new Uint8Array(12)))}`;

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") return new Response(null,{status:204,headers:corsHeaders()});
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/health") return json({ok:true,service:"VoxelLive Plugin Control",version:"1.0.0",database:"d1"});

    if (url.pathname === "/v1/access/request" && request.method === "POST") {
      const auth = await authenticateCustomer(request, env); if (!auth.ok) return json(auth.body, auth.status);
      const body = await readJson(request); if (!body.ok) return json(body, 400);
      const now=Date.now(); const appId=clean(body.value.application_id,120);
      const existing=await env.DB.prepare("SELECT * FROM customer_access WHERE account_id=?").bind(auth.user.id).first();
      if (existing && existing.status === "approved") return json({ok:true,status:"approved",message:"Akun sudah disetujui."});
      await env.DB.prepare(`INSERT INTO customer_access(account_id,username,application_id,status,requested_at,updated_at)
        VALUES(?,?,?,'pending',?,?) ON CONFLICT(account_id) DO UPDATE SET username=excluded.username,
        application_id=CASE WHEN excluded.application_id<>'' THEN excluded.application_id ELSE customer_access.application_id END,
        status='pending',requested_at=excluded.requested_at,blocked_at=NULL,updated_at=excluded.updated_at`)
        .bind(auth.user.id,auth.user.username,appId,now,now).run();
      return json({ok:true,status:"pending",message:"Permintaan akses terkirim. Menunggu persetujuan admin."});
    }

    if (url.pathname === "/v1/access/status" && request.method === "GET") {
      const auth=await authenticateCustomer(request,env);if(!auth.ok)return json(auth.body,auth.status);
      const row=await env.DB.prepare("SELECT status,overlay_url,application_id,approved_at FROM customer_access WHERE account_id=?").bind(auth.user.id).first();
      if(!row)return json({ok:true,status:"not_requested",message:"Akun belum meminta akses."});
      return json({ok:true,status:row.status,overlay_url:row.status==="approved"?row.overlay_url:null,application_id:row.application_id,approved_at:row.approved_at});
    }

    if (url.pathname === "/v1/overlay/info" && request.method === "GET") {
      const auth=await authenticateCustomer(request,env);if(!auth.ok)return json(auth.body,auth.status);
      const row=await env.DB.prepare("SELECT status,overlay_id,overlay_url FROM customer_access WHERE account_id=?").bind(auth.user.id).first();
      if(!row || row.status!=="approved" || !row.overlay_id)return json({ok:false,message:"Akun belum disetujui admin."},403);
      return json({ok:true,overlay_url:row.overlay_url,overlay_id:row.overlay_id,scope:"voxellive_account"});
    }

    if (url.pathname === "/v1/overlay/push" && request.method === "POST") {
      const auth=await authenticateCustomer(request,env);if(!auth.ok)return json(auth.body,auth.status);
      const row=await env.DB.prepare("SELECT status,overlay_id,overlay_write_token_enc FROM customer_access WHERE account_id=?").bind(auth.user.id).first();
      if(!row || row.status!=="approved" || !row.overlay_id || !row.overlay_write_token_enc)return json({ok:false,message:"Akun tidak memiliki izin overlay aktif."},403);
      const body=await readJson(request);if(!body.ok)return json(body,400);
      if(body.value.kind!=="gift")return json({ok:false,message:"Hanya event Gift yang diterima oleh Public Overlay."},400);
      let writeToken;try{writeToken=await decryptSecret(row.overlay_write_token_enc,env.OVERLAY_ENCRYPTION_KEY);}catch{return json({ok:false,message:"Kredensial overlay tidak dapat dibuka."},500);}
      const overlayBase=String(env.PUBLIC_OVERLAY_URL||"").replace(/\/+$/g,"");
      if(!overlayBase.startsWith("https://"))return json({ok:false,message:"PUBLIC_OVERLAY_URL belum dikonfigurasi."},500);
      const push=await fetch(`${overlayBase}/api/push/${row.overlay_id}`,{method:"POST",headers:{"content-type":"application/json","authorization":`Bearer ${writeToken}`},body:JSON.stringify(body.value)});
      const result=await push.json().catch(()=>({ok:false,message:"Respons overlay tidak valid."}));
      return json(result,push.status);
    }

    if (url.pathname === "/v1/admin/requests" && request.method === "GET") {
      if(!adminAuthorized(request,env))return json({ok:false,message:"Admin API Key tidak valid."},401);
      const result=await env.DB.prepare(`SELECT account_id,username,application_id,status,overlay_url,requested_at,approved_at,blocked_at
        FROM customer_access ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, requested_at DESC`).all();
      return json({ok:true,requests:result.results||[]});
    }

    const adminMatch=url.pathname.match(/^\/v1\/admin\/requests\/([^/]+)\/(approve|block)$/);
    if(adminMatch && request.method==="POST"){
      if(!adminAuthorized(request,env))return json({ok:false,message:"Admin API Key tidak valid."},401);
      const accountId=decodeURIComponent(adminMatch[1]);const action=adminMatch[2];const now=Date.now();
      const row=await env.DB.prepare("SELECT * FROM customer_access WHERE account_id=?").bind(accountId).first();
      if(!row)return json({ok:false,message:"Permintaan akun tidak ditemukan."},404);
      if(action==="block"){
        await env.DB.prepare("UPDATE customer_access SET status='blocked',blocked_at=?,updated_at=? WHERE account_id=?").bind(now,now,accountId).run();
        return json({ok:true,status:"blocked",message:"Akun diblokir. Event overlay tidak lagi dapat dikirim."});
      }
      let id=row.overlay_id;let encrypted=row.overlay_write_token_enc;let publicUrl=row.overlay_url;
      if(!id || !encrypted || !publicUrl){
        id=overlayId();const writeToken=token();const overlayBase=String(env.PUBLIC_OVERLAY_URL||"").replace(/\/+$/g,"");
        if(!overlayBase.startsWith("https://"))return json({ok:false,message:"PUBLIC_OVERLAY_URL belum dikonfigurasi."},500);
        const registration=await fetch(`${overlayBase}/api/register/${id}`,{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({write_token:writeToken})});
        const registrationBody=await registration.json().catch(()=>({ok:false,message:"Respons overlay tidak valid."}));
        if(!registration.ok || !registrationBody.ok)return json({ok:false,message:registrationBody.message||"Gagal membuat URL overlay."},502);
        encrypted=await encryptSecret(writeToken,env.OVERLAY_ENCRYPTION_KEY);
        publicUrl=registrationBody.public_url||`${overlayBase}/o/${id}`;
      }
      await env.DB.prepare(`UPDATE customer_access SET status='approved',overlay_id=?,overlay_write_token_enc=?,overlay_url=?,approved_at=?,blocked_at=NULL,updated_at=? WHERE account_id=?`)
        .bind(id,encrypted,publicUrl,now,now,accountId).run();
      return json({ok:true,status:"approved",overlay_url:publicUrl,message:"Akun disetujui. URL overlay unik akun ini dibuat atau dipertahankan."});
    }

    return json({ok:false,message:"Endpoint tidak ditemukan."},404);
  }
};

async function readJson(request){try{const length=Number(request.headers.get("content-length")||0);if(length>200000)return {ok:false,message:"Payload terlalu besar."};const value=await request.json();if(!value||typeof value!=="object"||Array.isArray(value))return {ok:false,message:"JSON harus berupa object."};return {ok:true,value};}catch{return {ok:false,message:"JSON tidak valid."};}}
async function authenticateCustomer(request,env){
  const authorization=request.headers.get("authorization")||"";if(!authorization.toLowerCase().startsWith("bearer "))return {ok:false,status:401,body:{ok:false,message:"Login VoxelLive diperlukan."}};
  const base=String(env.VOXELCLOUD_URL||"").replace(/\/+$/g,"");if(!base.startsWith("https://"))return {ok:false,status:500,body:{ok:false,message:"VOXELCLOUD_URL belum dikonfigurasi."}};
  try{
    let response=null, data={};
    for (const endpoint of ["/api/auth/me", "/api/auth/validate"]) {
      response=await fetch(`${base}${endpoint}`,{headers:{authorization,accept:"application/json"}});
      data=await response.json().catch(()=>({}));
      if(response.ok && data && data.ok !== false) break;
    }
    const user=data.user||data.account||data.data?.user||data.data?.account||{};
    const id=clean(user.id||user.user_id||user.account_id||data.user_id||data.account_id||data.data?.user_id||data.data?.account_id,160);
    const username=clean(user.username||user.name||data.username||data.data?.username,80);
    if(!response?.ok||data.ok===false||!id)return {ok:false,status:401,body:{ok:false,message:data.message||"Sesi VoxelLive tidak valid atau ID akun tidak ditemukan."}};
    return {ok:true,user:{id,username}};
  }catch{return {ok:false,status:502,body:{ok:false,message:"Tidak dapat memvalidasi akun ke VoxelCloud."}};}
}
function adminAuthorized(request,env){const expected=String(env.PLUGIN_STUDIO_ADMIN_KEY||"");const supplied=String(request.headers.get("x-admin-key")||"");return expected.length>=24&&constantTimeEqual(expected,supplied);}
async function encryptionKey(secret){if(!secret||String(secret).length<32)throw new Error("OVERLAY_ENCRYPTION_KEY harus minimal 32 karakter.");const digest=await crypto.subtle.digest("SHA-256",enc(secret));return crypto.subtle.importKey("raw",digest,{name:"AES-GCM"},false,["encrypt","decrypt"]);}
async function encryptSecret(value,secret){const key=await encryptionKey(secret);const iv=crypto.getRandomValues(new Uint8Array(12));const data=await crypto.subtle.encrypt({name:"AES-GCM",iv},key,enc(value));return b64url(new Uint8Array([...iv,...new Uint8Array(data)]));}
async function decryptSecret(value,secret){const key=await encryptionKey(secret);const raw=fromB64url(value);const iv=raw.slice(0,12);const data=raw.slice(12);const plain=await crypto.subtle.decrypt({name:"AES-GCM",iv},key,data);return new TextDecoder().decode(plain);}
