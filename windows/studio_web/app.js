const $ = (selector, root=document) => root.querySelector(selector);
const $$ = (selector, root=document) => [...root.querySelectorAll(selector)];
let applications = [];
let activeApplication = null;
let iconDataUrl = '';
let toastTimer = 0;
let catalogImport = [];

function toast(message) {
  const node = $('#toast');
  node.textContent = message;
  node.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.classList.remove('show'), 3400);
}
function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
}
async function api(path, options={}) {
  const response = await fetch(path, {headers:{'Content-Type':'application/json', ...(options.headers||{})}, ...options});
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) throw new Error(data.message || `HTTP ${response.status}`);
  return data;
}
function readFileDataUrl(file) {
  return new Promise((resolve,reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('File tidak dapat dibaca.'));
    reader.onload = () => resolve(String(reader.result||''));
    reader.readAsDataURL(file);
  });
}
function readFileBase64(file) {
  return file.arrayBuffer().then(buffer => {
    const bytes = new Uint8Array(buffer); let binary='';
    for (let i=0;i<bytes.length;i+=0x8000) binary += String.fromCharCode(...bytes.subarray(i, i+0x8000));
    return `data:application/zip;base64,${btoa(binary)}`;
  });
}
function navigate(page) {
  $$('.page').forEach(node => node.classList.toggle('active', node.id === `page-${page}`));
  $$('#studio-nav [data-page]').forEach(node => node.classList.toggle('active', node.dataset.page === page));
  $('#breadcrumb').textContent = ({overview:'Overview', applications:'My Applications', permissions:'Application Permissions', settings:'Settings'})[page] || page;
}
$$('#studio-nav [data-page]').forEach(button => button.addEventListener('click', () => navigate(button.dataset.page)));
$$('[data-goto]').forEach(button => button.addEventListener('click', () => navigate(button.dataset.goto)));

function appIconMarkup(app, className='app-icon') {
  return `<div class="${className}">${app.icon_url ? `<img src="${app.icon_url}?v=${Date.now()}" alt="">` : 'V'}</div>`;
}
async function refreshApplications() {
  const data = await api('/api/apps');
  applications = data.applications || [];
  renderApplications();
}
function renderApplications() {
  const host = $('#app-list');
  if (!applications.length) {
    host.innerHTML = '<div class="empty-state">Belum ada aplikasi. Buat aplikasi pertama dari Overview.</div>';
    return;
  }
  host.innerHTML = applications.map(app => `
    <article class="app-card">
      ${appIconMarkup(app)}
      <div class="app-card-body"><b>${escapeHtml(app.name)}</b><small>${escapeHtml(app.application_id)} · v${escapeHtml(app.version_name)}</small></div>
      <div class="app-card-actions"><button class="button outline" data-open-app="${escapeHtml(app.id)}">Open</button><button class="button ghost" data-download-app="${escapeHtml(app.id)}">ZIP ↓</button></div>
    </article>`).join('');
  $$('[data-open-app]', host).forEach(button => button.addEventListener('click', () => openApplication(button.dataset.openApp)));
  $$('[data-download-app]', host).forEach(button => button.addEventListener('click', () => downloadApplication(button.dataset.downloadApp)));
}

$('#choose-icon').addEventListener('click', () => $('#new-app-icon').click());
$('#new-app-icon').addEventListener('change', async event => {
  const file = event.target.files?.[0];
  if (!file) return;
  if (file.size > 3*1024*1024) { toast('Ukuran icon maksimal 3 MB.'); event.target.value=''; return; }
  try {
    iconDataUrl = await readFileDataUrl(file);
    $('#new-icon-preview').innerHTML = `<img src="${iconDataUrl}" alt="">`;
    $('#new-icon-name').textContent = file.name;
  } catch (error) { toast(error.message); }
});
$('#create-form').addEventListener('submit', async event => {
  event.preventDefault();
  const button = $('#create-button');
  const name = $('#new-app-name').value.trim();
  if (name.length < 2) return toast('Nama aplikasi minimal 2 karakter.');
  if (!iconDataUrl) return toast('Upload Application Icon terlebih dahulu.');
  button.disabled = true; button.textContent = 'Creating…';
  try {
    const data = await api('/api/apps', {method:'POST', body:JSON.stringify({application_name:name, icon_data_url:iconDataUrl})});
    activeApplication = data.application;
    iconDataUrl = '';
    $('#new-app-name').value=''; $('#new-app-icon').value=''; $('#new-icon-name').textContent='Belum ada icon dipilih'; $('#new-icon-preview').textContent='V';
    await refreshApplications();
    openWorkspace(activeApplication);
    toast('Application workspace berhasil dibuat.');
  } catch (error) { toast(error.message); }
  finally { button.disabled=false; button.innerHTML='Create Application <span>→</span>'; }
});

async function openApplication(appId) {
  try {
    const data = await api(`/api/apps/${encodeURIComponent(appId)}`);
    activeApplication = data.application;
    openWorkspace(activeApplication);
  } catch (error) { toast(error.message); }
}
function openWorkspace(app) {
  activeApplication = app;
  $('#page-workspace').classList.add('active');
  $$('.page').forEach(node => { if (node.id !== 'page-workspace') node.classList.remove('active'); });
  $$('#studio-nav [data-page]').forEach(node => node.classList.remove('active'));
  $('#breadcrumb').textContent = app.application_name || 'Application Workspace';
  $('#workspace-name').textContent = app.application_name;
  $('#workspace-id').textContent = app.application_id;
  $('#workspace-icon').innerHTML = app.icon_url ? `<img src="${app.icon_url}?v=${Date.now()}" alt="">` : 'V';
  $('#summary-appid').textContent = app.application_id;
  $('#edit-app-name').value = app.application_name;
  $('#edit-app-id').value = app.application_id;
  $('#edit-version-name').value = app.version_name || '1.0.0';
  $('#edit-version-code').value = app.version_code || 1;
  const events = app.events || {};
  $('#gift-enabled').checked = events.gift?.enabled !== false;
  $('#follow-enabled').checked = events.follow?.enabled !== false;
  $('#like-enabled').checked = events.like?.enabled !== false;
  $('#share-enabled').checked = events.share?.enabled !== false;
  $('#follow-commands').value = events.follow?.commands || '';
  $('#like-target').value = events.like?.target || 100;
  $('#like-commands').value = events.like?.commands || '';
  $('#share-commands').value = events.share?.commands || '';
  renderGiftRules(); renderCatalog(); renderGiftIcons();
  $('#map-file-name').textContent = app.map_attached ? 'Minecraft map terpasang: customer-map.mcworld' : 'Upload Minecraft world';
  showWorkspacePage('dashboard');
}
function showWorkspacePage(page) {
  $$('.workspace-page').forEach(node => node.classList.toggle('active', node.id === `workspace-${page}`));
  $$('#workspace-nav [data-workspace-page]').forEach(node => node.classList.toggle('active', node.dataset.workspacePage === page));
  if (page === 'catalog') renderCatalog();
  if (page === 'icons') renderGiftIcons();
}
$$('#workspace-nav [data-workspace-page]').forEach(button => button.addEventListener('click', () => showWorkspacePage(button.dataset.workspacePage)));
$('#back-to-apps').addEventListener('click', async () => { await refreshApplications(); $('#page-workspace').classList.remove('active'); navigate('applications'); });

function currentEvents() {
  if (!activeApplication) return {};
  return {
    gift: {enabled:$('#gift-enabled').checked, rules:activeApplication.events?.gift?.rules || []},
    follow: {enabled:$('#follow-enabled').checked, commands:$('#follow-commands').value},
    like: {enabled:$('#like-enabled').checked, target:Math.max(1,Number($('#like-target').value)||1), commands:$('#like-commands').value},
    share: {enabled:$('#share-enabled').checked, commands:$('#share-commands').value},
  };
}
function normalizeCommandLines(value) {
  const lines = String(value||'').replace(/\r/g,'').split('\n').map(line=>line.trim()).filter(Boolean);
  if (lines.length > 10) throw new Error('Maksimal 10 command per event.');
  if (lines.some(line=>line.length>500)) throw new Error('Panjang command maksimal 500 karakter.');
  return lines.map(line => line.startsWith('/') ? line : `/${line}`).join('\n');
}
async function persistApplication(extra={}) {
  if (!activeApplication) throw new Error('Pilih aplikasi terlebih dahulu.');
  const current = currentEvents();
  current.follow.commands = normalizeCommandLines(current.follow.commands);
  current.like.commands = normalizeCommandLines(current.like.commands);
  current.share.commands = normalizeCommandLines(current.share.commands);
  current.gift.rules = (current.gift.rules||[]).map(rule => ({...rule, commands:normalizeCommandLines(rule.commands)}));
  const data = await api(`/api/apps/${encodeURIComponent(activeApplication.id)}`, {method:'PUT', body:JSON.stringify({events:current, ...extra})});
  activeApplication = data.application;
  $('#workspace-name').textContent = activeApplication.application_name;
  $('#workspace-id').textContent = activeApplication.application_id;
  renderGiftRules(); renderCatalog(); renderGiftIcons();
  return activeApplication;
}
$('#save-events').addEventListener('click', async () => {
  const button=$('#save-events'); button.disabled=true;
  try { await persistApplication(); toast('Pengaturan Gift, Follow, Like, dan Share disimpan.'); }
  catch(error){toast(error.message)} finally{button.disabled=false}
});
$('#app-details-form').addEventListener('submit', async event => {
  event.preventDefault();
  try {
    const data = await api(`/api/apps/${encodeURIComponent(activeApplication.id)}`, {method:'PUT',body:JSON.stringify({application_name:$('#edit-app-name').value.trim(), application_id:$('#edit-app-id').value.trim(), version_name:$('#edit-version-name').value.trim(), version_code:Number($('#edit-version-code').value)||1})});
    activeApplication=data.application; $('#workspace-name').textContent=activeApplication.application_name; $('#workspace-id').textContent=activeApplication.application_id; $('#summary-appid').textContent=activeApplication.application_id; toast('Identitas aplikasi disimpan.');
  } catch(error){toast(error.message)}
});

function renderGiftRules() {
  const rules = activeApplication?.events?.gift?.rules || [];
  $('#gift-rule-list').innerHTML = rules.map((rule,index)=>`<div class="rule-row"><div><b>${escapeHtml(rule.gift_name||'Gift')} ${rule.gift_id?`· ID ${escapeHtml(rule.gift_id)}`:''}</b><small>${escapeHtml(rule.coins||0)} coins · ${(rule.commands||'').split('\n').filter(Boolean).length} command</small></div><button data-edit-rule="${index}">Edit</button><button data-remove-rule="${index}">Remove</button></div>`).join('') || '<div class="empty-state">Belum ada Gift Rule.</div>';
  $$('[data-remove-rule]').forEach(button => button.addEventListener('click', async()=>{const idx=Number(button.dataset.removeRule);activeApplication.events.gift.rules.splice(idx,1);try{await persistApplication();toast('Gift rule dihapus.')}catch(error){toast(error.message)}}));
  $$('[data-edit-rule]').forEach(button => button.addEventListener('click', async()=>{const idx=Number(button.dataset.editRule);const rule=activeApplication.events.gift.rules[idx];$('#gift-name').value=rule.gift_name||'';$('#gift-id').value=rule.gift_id||'';$('#gift-coins').value=rule.coins||0;$('#gift-commands').value=rule.commands||'';$('#add-gift-rule').dataset.editIndex=String(idx);$('#add-gift-rule').textContent='Save Gift Rule';showWorkspacePage('events')}));
}
$('#add-gift-rule').addEventListener('click', async()=>{
  const name=$('#gift-name').value.trim(), id=$('#gift-id').value.trim();
  if(!name&&!id)return toast('Isi Gift Name atau Gift ID.');
  let commands;try{commands=normalizeCommandLines($('#gift-commands').value)}catch(error){return toast(error.message)}
  const rule={gift_name:name||'Gift',gift_id:id,coins:Math.max(0,Number($('#gift-coins').value)||0),enabled:true,commands};
  activeApplication.events=activeApplication.events||{};activeApplication.events.gift=activeApplication.events.gift||{enabled:true,rules:[]};
  const editIndex=$('#add-gift-rule').dataset.editIndex;
  if(editIndex!==undefined){activeApplication.events.gift.rules[Number(editIndex)]=rule;delete $('#add-gift-rule').dataset.editIndex;$('#add-gift-rule').textContent='＋ Add Gift Rule'}else{activeApplication.events.gift.rules.push(rule)}
  try{await persistApplication();$('#gift-name').value='';$('#gift-id').value='';$('#gift-coins').value='';$('#gift-commands').value='';toast('Gift rule disimpan.')}catch(error){toast(error.message)}
});

function catalogItems() {
  const imported=activeApplication?.gift_catalog || [];
  const fromRules=(activeApplication?.events?.gift?.rules||[]).map(rule=>({gift_id:rule.gift_id,gift_name:rule.gift_name,diamond_count:rule.coins||0}));
  const merged=new Map();
  for(const item of [...imported,...fromRules]){const id=String(item.gift_id??item.id??'');const name=String(item.gift_name??item.name??'');const key=id||name.toLowerCase();if(key)merged.set(key,{gift_id:id,gift_name:name,coins:Number(item.coins??item.diamond_count??item.diamonds??0),icon_url:item.icon_url||item.image_url||''})}
  return [...merged.values()].sort((a,b)=>a.gift_name.localeCompare(b.gift_name));
}
function renderCatalog() {
  if(!activeApplication)return;
  const query=($('#catalog-search').value||'').trim().toLowerCase();
  const items=catalogItems().filter(item=>`${item.gift_name} ${item.gift_id} ${item.coins}`.toLowerCase().includes(query));
  $('#catalog-count').textContent=`${items.length} GIFTS`;
  $('#catalog-list').innerHTML=items.map(item=>`<div class="catalog-item"><div class="catalog-glyph">${item.icon_url?`<img src="${escapeHtml(item.icon_url)}" style="width:100%;height:100%;object-fit:contain">`:'✦'}</div><div class="catalog-meta"><b>${escapeHtml(item.gift_name||'Gift')}</b><small>ID ${escapeHtml(item.gift_id||'—')} · ${escapeHtml(item.coins)} coins</small></div><button class="button outline" data-add-catalog="${escapeHtml(item.gift_id||item.gift_name)}">Add rule</button></div>`).join('') || '<div class="empty-state">Tidak ada gift yang cocok dengan pencarian.</div>';
  $$('[data-add-catalog]').forEach(button=>button.addEventListener('click',()=>{const item=items.find(x=>(x.gift_id||x.gift_name)===button.dataset.addCatalog);if(!item)return;const existing=(activeApplication.events?.gift?.rules||[]).some(r=>(item.gift_id&&r.gift_id===item.gift_id)||r.gift_name?.toLowerCase()===item.gift_name.toLowerCase());if(existing)return toast('Gift ini sudah memiliki rule.');$('#gift-name').value=item.gift_name;$('#gift-id').value=item.gift_id;$('#gift-coins').value=item.coins;$('#gift-commands').value='';showWorkspacePage('events');toast('Gift dimasukkan ke form Event Editor. Tambahkan command lalu Save Gift Rule.')}));
}
$('#catalog-search').addEventListener('input',renderCatalog);
$('#import-catalog').addEventListener('click',()=>$('#catalog-file').click());
$('#catalog-file').addEventListener('change',async event=>{
  const file=event.target.files?.[0];if(!file)return;
  try{const raw=JSON.parse(await file.text());const items=Array.isArray(raw)?raw:(raw.gifts||raw.catalog||[]);if(!Array.isArray(items))throw new Error('JSON harus berisi array gift atau properti gifts.');activeApplication.gift_catalog=items.map(x=>({gift_id:String(x.gift_id??x.id??''),gift_name:String(x.gift_name??x.name??''),coins:Number(x.coins??x.diamond_count??x.diamonds??0),icon_url:String(x.icon_url??x.image_url??'')})).filter(x=>x.gift_name||x.gift_id);await persistApplication({gift_catalog:activeApplication.gift_catalog});renderCatalog();toast(`${activeApplication.gift_catalog.length} item catalog diimpor.`)}catch(error){toast(error.message)}finally{event.target.value=''}
});

function renderGiftIcons(){
  const rules=activeApplication?.events?.gift?.rules||[];const icons=activeApplication?.gift_icons||{};
  $('#icon-rules').innerHTML=rules.map((rule,index)=>{const key=rule.gift_id||rule.gift_name;const icon=icons[key]||{};return `<div class="icon-rule"><div class="preview">${icon.image_data?`<img src="${icon.image_data}" alt="">`:'✦'}</div><div class="icon-rule-info"><b>${escapeHtml(rule.gift_name||'Gift')}</b><small>ID ${escapeHtml(rule.gift_id||'—')} · ${escapeHtml(icon.custom_text||'No custom text')}</small></div><button class="button outline" data-icon-edit="${index}">Upload / Edit</button><input type="file" accept="image/png,image/jpeg,image/webp" data-icon-file="${index}" hidden></div>`}).join('')||'<div class="empty-state">Tambahkan gift mapping terlebih dahulu.</div>';
  $$('[data-icon-edit]').forEach(button=>button.addEventListener('click',()=>{const idx=button.dataset.iconEdit; $(`[data-icon-file="${idx}"]`).click()}));
  $$('[data-icon-file]').forEach(input=>input.addEventListener('change',async event=>{const file=event.target.files?.[0];if(!file)return;if(file.size>2*1024*1024)return toast('Ukuran gift icon maksimal 2 MB.');try{const data=await readFileDataUrl(file);const rule=rules[Number(input.dataset.iconFile)];const key=rule.gift_id||rule.gift_name;const custom=prompt('Custom Text untuk gift ini:',activeApplication.gift_icons?.[key]?.custom_text||rule.gift_name)||'';activeApplication.gift_icons=activeApplication.gift_icons||{};activeApplication.gift_icons[key]={image_data:data,custom_text:custom,animation:'glow_rotate_pulse',duration_ms:4500};await persistApplication({gift_icons:activeApplication.gift_icons});toast('Gift icon disimpan ke konfigurasi pabrik.')}catch(error){toast(error.message)}finally{input.value=''}}));
}

$('#choose-map').addEventListener('click',()=>$('#map-file').click());
$('#map-file').addEventListener('change',async event=>{const file=event.target.files?.[0];if(!file)return;if(!file.name.toLowerCase().endsWith('.mcworld'))return toast('Pilih file .mcworld.');if(file.size>100*1024*1024)return toast('Ukuran map maksimal 100 MB.');try{const map_data_url=await readFileBase64(file);await persistApplication({map_data_url});$('#map-file-name').textContent=`Map terpasang: ${file.name}`;toast('Minecraft map dimasukkan ke paket source.')}catch(error){toast(error.message)}finally{event.target.value=''}});
$('#remove-map').addEventListener('click',async()=>{try{await persistApplication({remove_map:true});$('#map-file-name').textContent='Upload Minecraft world';toast('Map dilepas dari aplikasi.')}catch(error){toast(error.message)}});

function downloadApplication(appId){const anchor=document.createElement('a');anchor.href=`/api/apps/${encodeURIComponent(appId)}/download`;anchor.download='';document.body.appendChild(anchor);anchor.click();anchor.remove()}
$('#build-project').addEventListener('click',()=>{if(activeApplication)downloadApplication(activeApplication.id)});
$('#download-project').addEventListener('click',async()=>{if(!activeApplication)return;const button=$('#download-project');button.disabled=true;button.textContent='Preparing package…';$('#build-status').textContent='Menyimpan konfigurasi dan mengemas Android project…';try{await persistApplication();downloadApplication(activeApplication.id);$('#build-status').textContent='Customer source ZIP berhasil dibuat. Build APK lewat GitHub Actions.';toast('Customer source ZIP berhasil disiapkan.')}catch(error){$('#build-status').textContent=error.message;toast(error.message)}finally{button.disabled=false;button.innerHTML='Create Customer Package <span>↓</span>'}});

async function loadSettings(){try{const data=await api('/api/settings');$('#control-url').value=data.settings.plugin_control_url||'';$('#admin-key').placeholder=data.settings.admin_key_configured?'Admin key sudah tersimpan. Isi hanya jika ingin menggantinya.':'Masukkan secret admin worker';}catch(error){toast(error.message)}}
$('#settings-form').addEventListener('submit',async event=>{event.preventDefault();try{const data=await api('/api/settings',{method:'POST',body:JSON.stringify({plugin_control_url:$('#control-url').value.trim(),admin_api_key:$('#admin-key').value})});$('#admin-key').value='';$('#admin-key').placeholder=data.settings.admin_key_configured?'Admin key tersimpan secara lokal.':'Masukkan secret admin worker';toast('Plugin Control Settings disimpan.')}catch(error){toast(error.message)}});

async function refreshPermissions(){
  const host=$('#permission-list');host.innerHTML='<div class="empty-state">Memuat permintaan pelanggan…</div>';
  try{
    const data=await api('/api/permissions');const items=data.requests||data.items||[];
    const counts={pending:0,approved:0,blocked:0};items.forEach(item=>{const status=String(item.status||'pending').toLowerCase();if(counts[status]!==undefined)counts[status]++});
    $('#count-pending').textContent=counts.pending;$('#count-approved').textContent=counts.approved;$('#count-blocked').textContent=counts.blocked;
    $('#pending-badge').hidden=!counts.pending;$('#pending-badge').textContent=counts.pending;
    if(!items.length){host.innerHTML='<div class="empty-state">Belum ada permintaan akses pelanggan.</div>';return}
    host.innerHTML=`<table class="permission-table"><thead><tr><th>ACCOUNT</th><th>APPLICATION</th><th>STATUS</th><th>OVERLAY URL</th><th>ACTION</th></tr></thead><tbody>${items.map(item=>`<tr><td><b>${escapeHtml(item.username||item.account_id||'VoxelLive account')}</b><br><small>${escapeHtml(item.account_id||'')}</small></td><td>${escapeHtml(item.application_name||item.application_id||'Customer APK')}</td><td><span class="state ${escapeHtml(item.status||'pending')}">${escapeHtml(item.status||'pending')}</span></td><td>${item.overlay_url?`<a href="${escapeHtml(item.overlay_url)}" target="_blank" rel="noopener noreferrer">Open account overlay ↗</a>`:'Not assigned'}</td><td>${item.status==='approved'?`<button class="button ghost" data-permission-action="block" data-account="${escapeHtml(item.account_id)}">Block</button>`:item.status==='blocked'?`<button class="button outline" data-permission-action="approve" data-account="${escapeHtml(item.account_id)}">Approve again</button>`:`<button class="button primary" data-permission-action="approve" data-account="${escapeHtml(item.account_id)}">Approve</button><button class="button ghost" data-permission-action="block" data-account="${escapeHtml(item.account_id)}">Block</button>`}</td></tr>`).join('')}</tbody></table>`;
    $$('[data-permission-action]',host).forEach(button=>button.addEventListener('click',async()=>{button.disabled=true;try{await api(`/api/permissions/${encodeURIComponent(button.dataset.account)}/${button.dataset.permissionAction}`,{method:'POST',body:'{}'});toast(button.dataset.permissionAction==='approve'?'Akun disetujui. Overlay unik dialokasikan atau dipertahankan.':'Akun diblokir. Event overlay dinonaktifkan.');await refreshPermissions()}catch(error){toast(error.message);button.disabled=false}}));
  }catch(error){$('#count-pending').textContent='—';$('#count-approved').textContent='—';$('#count-blocked').textContent='—';host.innerHTML=`<div class="empty-state">${escapeHtml(error.message)}<br><br>Periksa Worker URL, D1 binding, dan Admin API Key pada Settings.</div>`}
}
$('#refresh-permissions').addEventListener('click',refreshPermissions);

async function initialize(){
  try{await refreshApplications()}catch(error){toast(`Studio API: ${error.message}`)}
  try{await loadSettings()}catch(error){console.warn(error)}
}
initialize();
