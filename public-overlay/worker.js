/**
 * VoxelLive Public Gift Overlay Worker.
 * Deploy with Wrangler. A Durable Object room stores one write-token hash and
 * broadcasts incoming Gift events to OBS Browser Sources over WebSocket.
 */
const json = (value, status = 200) => new Response(JSON.stringify(value), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});
const token = () => {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
};
const safeId = value => /^[A-Za-z0-9_-]{20,100}$/.test(value);

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const parts = url.pathname.split("/").filter(Boolean);

    if (request.method === "GET" && url.pathname === "/health") {
      return json({ ok: true, service: "VoxelLive Public Gift Overlay", version: "1.2.0" });
    }

    if (parts[0] === "api" && parts[1] === "register" && request.method === "POST") {
      const id = parts[2] || "";
      if (!safeId(id)) return json({ ok: false, message: "Overlay ID tidak valid." }, 400);
      let body;
      try { body = await request.json(); } catch { return json({ ok: false, message: "JSON tidak valid." }, 400); }
      const writeToken = String(body?.write_token || "");
      if (writeToken.length < 32 || writeToken.length > 160) return json({ ok: false, message: "Write token tidak valid." }, 400);
      const stub = room(env, id);
      const init = await stub.fetch("https://room.internal/init", {
        method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ write_token: writeToken }),
      });
      if (!init.ok) return new Response(await init.text(), { status: init.status, headers: { "content-type": "application/json" } });
      return json({ ok: true, public_id: id, public_url: `${url.origin}/o/${id}` });
    }

    if (parts[0] === "api" && parts[1] === "preset-share" && parts.length === 4 && ["GET", "POST"].includes(request.method)) {
      const id = parts[2] || "";
      const shareId = parts[3] || "";
      if (!safeId(id) || !/^[A-Fa-f0-9]{48}$/.test(shareId)) {
        return json({ ok: false, message: "Kode lampiran preset tidak valid." }, 400);
      }
      const stub = room(env, id);
      return stub.fetch(new Request(`https://room.internal/preset-share/${shareId}`, request));
    }

    if (parts[0] === "api" && parts[1] === "push" && request.method === "POST") {
      const id = parts[2] || "";
      if (!safeId(id)) return json({ ok: false, message: "Overlay ID tidak valid." }, 400);
      const stub = room(env, id);
      return stub.fetch(new Request("https://room.internal/push", request));
    }

    if (parts[0] === "ws" && request.method === "GET") {
      const id = parts[1] || "";
      if (!safeId(id)) return new Response("Not found", { status: 404 });
      const stub = room(env, id);
      return stub.fetch(new Request("https://room.internal/ws", request));
    }

    if (parts[0] === "o" && request.method === "GET") {
      const id = parts[1] || "";
      if (!safeId(id)) return new Response("Overlay not found", { status: 404 });
      return new Response(overlayHtml(id), {
        headers: {
          "content-type": "text/html; charset=utf-8",
          "cache-control": "no-store",
          "x-content-type-options": "nosniff",
          "referrer-policy": "no-referrer",
          "content-security-policy": "default-src 'none'; img-src https: data:; font-src https://www.minecraft.net data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src wss: https:; base-uri 'none'; frame-ancestors *",
        },
      });
    }

    return new Response("Not found", { status: 404 });
  },
};

function room(env, id) {
  const doId = env.OVERLAY_ROOM.idFromName(id);
  return env.OVERLAY_ROOM.get(doId);
}

export class OverlayRoom {
  constructor(ctx) {
    this.ctx = ctx;
  }

  async fetch(request) {
    const url = new URL(request.url);
    if (url.pathname === "/init" && request.method === "POST") {
      let body;
      try { body = await request.json(); } catch { return json({ ok: false, message: "JSON tidak valid." }, 400); }
      const writeToken = String(body?.write_token || "");
      if (writeToken.length < 32) return json({ ok: false, message: "Write token tidak valid." }, 400);
      const existing = await this.ctx.storage.get("write_token_hash");
      if (existing) return json({ ok: false, message: "Overlay sudah terdaftar." }, 409);
      await this.ctx.storage.put("write_token_hash", await sha256(writeToken));
      return json({ ok: true });
    }

    if (url.pathname === "/push" && request.method === "POST") {
      const expected = await this.ctx.storage.get("write_token_hash");
      const auth = request.headers.get("authorization") || "";
      const supplied = auth.toLowerCase().startsWith("bearer ") ? auth.slice(7).trim() : "";
      if (!expected || !constantTimeEqual(expected, await sha256(supplied))) {
        return json({ ok: false, message: "Unauthorized." }, 401);
      }
      let event;
      try { event = await request.json(); } catch { return json({ ok: false, message: "JSON tidak valid." }, 400); }
      if (!event || event.kind !== "gift") return json({ ok: false, message: "Event tidak valid." }, 400);
      const payload = {
        kind: "gift",
        gift_name: clean(event.gift_name, 80),
        amount: Math.max(1, Math.min(1000000, Number(event.amount) || 1)),
        icon_url: safeImage(event.icon_url),
        custom_text: clean(event.custom_text, 80),
        show_gift_information: Boolean(event.show_gift_information),
        sender: clean(event.sender, 80),
        duration_ms: Math.max(1500, Math.min(12000, Number(event.duration_ms) || 4500)),
        animation: safeAnimation(event.animation),
        timestamp: Date.now(),
      };
      const message = JSON.stringify(payload);
      let delivered = 0;
      for (const socket of this.ctx.getWebSockets()) {
        try { socket.send(message); delivered += 1; } catch { try { socket.close(1011, "send failed"); } catch {} }
      }
      return json({ ok: true, viewers_notified: delivered });
    }

    if (url.pathname.startsWith("/preset-share/")) {
      const shareId = url.pathname.slice("/preset-share/".length);
      if (!/^[A-Fa-f0-9]{48}$/.test(shareId)) {
        return json({ ok: false, message: "Share ID tidak valid." }, 400);
      }
      const storageKey = `preset-share:${shareId}`;

      if (request.method === "POST") {
        const expected = await this.ctx.storage.get("write_token_hash");
        const auth = request.headers.get("authorization") || "";
        const supplied = auth.toLowerCase().startsWith("bearer ") ? auth.slice(7).trim() : "";
        if (!expected || !constantTimeEqual(expected, await sha256(supplied))) {
          return json({ ok: false, message: "Unauthorized." }, 401);
        }
        const raw = await request.text();
        if (new TextEncoder().encode(raw).byteLength > 4 * 1024 * 1024) {
          return json({ ok: false, message: "Paket preset melebihi batas 4 MB." }, 413);
        }
        let body;
        try { body = JSON.parse(raw); } catch { return json({ ok: false, message: "JSON preset tidak valid." }, 400); }
        if (!body || body.version !== 1 || !body.rules || typeof body.rules !== "object" || Array.isArray(body.rules)) {
          return json({ ok: false, message: "Format lampiran preset tidak didukung." }, 400);
        }
        const entries = Object.entries(body.rules).slice(0, 300);
        const rules = {};
        for (const [rawKey, rawRule] of entries) {
          const key = clean(rawKey, 100);
          if (!key || !rawRule || typeof rawRule !== "object" || Array.isArray(rawRule)) continue;
          const senderField = rawRule.sender_field === "display_name" ? "display_name" : "handle";
          const iconCandidate = String(rawRule.icon_url || "").trim();
          const iconUrl = iconCandidate.startsWith("https://") && iconCandidate.length <= 600 ? iconCandidate : "";
          let duration = Number(rawRule.duration_ms);
          if (!Number.isFinite(duration)) duration = 4500;
          rules[key] = {
            gift_id: clean(rawRule.gift_id, 40),
            gift_name: clean(rawRule.gift_name, 80),
            enabled: Boolean(rawRule.enabled),
            custom_text: clean(rawRule.custom_text, 80),
            show_gift_information: rawRule.show_gift_information !== false,
            sender_field: senderField,
            icon_url: iconUrl,
            icon_data: safeImage(rawRule.icon_data),
            animation: safeAnimation(rawRule.animation),
            duration_ms: Math.max(1500, Math.min(12000, Math.trunc(duration))),
          };
        }
        const record = {
          version: 1,
          rules,
          created_at: Date.now(),
          expires_at: Date.now() + 90 * 24 * 60 * 60 * 1000,
        };
        await this.ctx.storage.put(storageKey, record);
        await this._scheduleShareCleanup();
        return json({ ok: true, message: "Gift Icon dan gambar sudah disimpan bersama preset.", rule_count: Object.keys(rules).length, expires_at: record.expires_at });
      }

      if (request.method === "GET") {
        const record = await this.ctx.storage.get(storageKey);
        if (!record) return json({ ok: false, message: "Lampiran Gift Icon tidak ditemukan atau sudah dihapus." }, 404);
        if (Number(record.expires_at || 0) <= Date.now()) {
          await this.ctx.storage.delete(storageKey);
          return json({ ok: false, message: "Lampiran Gift Icon sudah kedaluwarsa." }, 410);
        }
        return json({ ok: true, version: 1, rules: record.rules || {}, created_at: record.created_at, expires_at: record.expires_at });
      }
    }

    if (url.pathname === "/ws" && request.headers.get("Upgrade") === "websocket") {
      if (!(await this.ctx.storage.get("write_token_hash"))) return new Response("Overlay not registered", { status: 404 });
      const pair = new WebSocketPair();
      const [client, server] = Object.values(pair);
      this.ctx.acceptWebSocket(server);
      return new Response(null, { status: 101, webSocket: client });
    }

    return new Response("Not found", { status: 404 });
  }

  async _scheduleShareCleanup() {
    const shares = await this.ctx.storage.list({ prefix: "preset-share:" });
    let earliest = null;
    for (const record of shares.values()) {
      const expiry = Number(record?.expires_at || 0);
      if (expiry > 0 && (earliest === null || expiry < earliest)) earliest = expiry;
    }
    if (earliest !== null) await this.ctx.storage.setAlarm(earliest);
  }

  async alarm() {
    const now = Date.now();
    const shares = await this.ctx.storage.list({ prefix: "preset-share:" });
    let earliest = null;
    for (const [key, record] of shares.entries()) {
      const expiry = Number(record?.expires_at || 0);
      if (!expiry || expiry <= now) {
        await this.ctx.storage.delete(key);
      } else if (earliest === null || expiry < earliest) {
        earliest = expiry;
      }
    }
    if (earliest !== null) await this.ctx.storage.setAlarm(earliest);
  }

  webSocketMessage() {}
  webSocketClose() {}
  webSocketError() {}
}

async function sha256(value) {
  const bytes = new TextEncoder().encode(String(value));
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
}
function constantTimeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
function clean(value, max) {
  return String(value ?? "").replace(/[\x00-\x1f\x7f]/g, " ").replace(/\s+/g, " ").trim().slice(0, max);
}
function safeImage(value) {
  const s = String(value ?? "").trim();
  if (s.startsWith("https://") && s.length <= 600) return s;
  if (s.length <= 100000 && /^data:image\/(?:png|jpeg|webp);base64,[A-Za-z0-9+/]+={0,2}$/.test(s)) return s;
  return "";
}
function safeAnimation(value) {
  const allowed = new Set(["glow_rotate_pulse", "glow", "pulse", "rotate", "none"]);
  const animation = String(value || "glow_rotate_pulse").toLowerCase();
  return allowed.has(animation) ? animation : "glow_rotate_pulse";
}

function overlayHtml(id) {
  const safe = JSON.stringify(id);
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>VoxelLive Gift Overlay</title>
<style>
@font-face{font-family:VoxelMinecraftTen;src:url('https://www.minecraft.net/etc.clientlibs/minecraftnet/clientlibs/clientlib-site/resources/fonts/Minecraft-Tenv2.woff2') format('woff2');font-style:normal;font-weight:100 900;font-display:swap}
@font-face{font-family:VoxelMinecraft;src:url('https://www.minecraft.net/etc.clientlibs/minecraftnet/clientlibs/clientlib-site/resources/fonts/Minecraft-Seven_v2.woff2') format('woff2');font-style:normal;font-weight:100 900;font-display:swap}
*{box-sizing:border-box}
html,body{width:100%;height:100%;margin:0;overflow:hidden;background:transparent;font-family:Arial,Helvetica,sans-serif}
.stage{position:fixed;inset:0;display:grid;place-items:center;padding:8px;pointer-events:none}
.card{position:relative;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:0;width:min(300px,calc(100vw - 24px));min-width:0;max-width:100%;margin:0 auto;padding:5px 12px 10px;opacity:0;transform:translateY(9px) scale(.94);filter:drop-shadow(0 7px 18px #0009)}
.card.show{animation:appear .32s cubic-bezier(.2,.8,.2,1) forwards}
.card.hide{animation:leave .36s ease-in forwards}
.visual{position:relative;isolation:isolate;flex:0 0 auto;width:220px;height:194px;max-width:100%;display:grid;place-items:center}
.rays,.orbit,.aura{position:absolute;border-radius:50%;pointer-events:none}
.rays{inset:-5px;background:repeating-conic-gradient(from 0deg,#fff0 0 8deg,#ffffff88 8.5deg 9deg,#fff0 10deg 18deg);mask:radial-gradient(circle,transparent 48%,#000 61%,transparent 78%);animation:spin 7s linear infinite reverse;filter:blur(1px)}
.orbit{inset:12px;background:conic-gradient(from 0deg,transparent 0 9%,#fff2a2 12%,transparent 17%,#bda0ff 25%,transparent 32%,#fff 37%,transparent 45%,#8deaff 56%,transparent 63%,#f7a8ff 77%,transparent 84%,#fff2a2 91%,transparent 100%);mask:radial-gradient(circle,transparent 57%,#000 59% 65%,transparent 68%);animation:spin 2.8s linear infinite;filter:blur(.4px) drop-shadow(0 0 11px #a78bfa)}
.aura{inset:30px;background:radial-gradient(circle,#fff8 0,#c4b5fd55 35%,#7c3aed24 57%,transparent 72%);animation:pulse 1.5s ease-in-out infinite}
.icon{position:relative;z-index:2;display:block;width:142px;height:142px;max-width:72%;max-height:74%;object-fit:contain;filter:drop-shadow(0 0 13px #fff) drop-shadow(0 0 23px #9b7cff);animation:float 1.8s ease-in-out infinite}
.hidden{display:none!important}
.amount{position:absolute;z-index:3;top:27px;right:8px;min-width:51px;padding:7px 10px;border:1px solid #ffffffa8;border-radius:999px;background:linear-gradient(135deg,#fff5bf,#ffd15e);color:#49300a;text-align:center;font-family:Arial,Helvetica,sans-serif;font-size:17px;font-weight:900;line-height:1;letter-spacing:-.3px;box-shadow:0 3px 12px #5b3b0860,0 0 16px #ffd66b77}
.custom{width:100%;min-height:0;margin:0;padding:0 5px;text-align:center;font-family:VoxelMinecraftTen,Arial,Helvetica,sans-serif;font-size:clamp(19px,5vw,26px);font-weight:900;line-height:1.22;letter-spacing:1px;color:#fff;text-shadow:0 2px 3px #000,0 0 10px #a78bfa,0 0 20px #7c3aed;overflow-wrap:anywhere;word-break:normal}
.sender{max-width:100%;margin-top:5px;padding:0 6px;text-align:center;font-family:VoxelMinecraft,Arial,Helvetica,sans-serif;font-size:clamp(13px,3.6vw,17px);font-weight:700;line-height:1.25;color:#f4eaff;text-shadow:0 2px 5px #000,0 0 9px #9f7aea;overflow-wrap:anywhere}
.custom:empty,.sender:empty{display:none}
.showinfo .amount{display:block}
.hideinfo .amount{display:none}
.showinfo .sender{display:block}
.hideinfo .sender{display:none}
@keyframes spin{to{transform:rotate(360deg)}}
@keyframes appear{to{opacity:1;transform:translateY(0) scale(1)}}
@keyframes leave{to{opacity:0;transform:translateY(-8px) scale(.96);filter:blur(4px)}}
@keyframes pulse{50%{transform:scale(1.08);opacity:.68}}
@keyframes float{50%{transform:translateY(-5px) scale(1.025)}}
.card.anim-none .orbit,.card.anim-none .aura,.card.anim-none .rays,.card.anim-none .icon{animation:none}
.card.anim-glow .orbit,.card.anim-glow .aura,.card.anim-glow .rays,.card.anim-glow .icon{animation:none}
.card.anim-pulse .orbit,.card.anim-pulse .rays{animation:none}
.card.anim-pulse .aura,.card.anim-pulse .icon{animation:pulse 1.5s ease-in-out infinite}
.card.anim-rotate .aura,.card.anim-rotate .icon{animation:none}
@media(max-width:360px){.visual{width:198px;height:178px}.icon{width:128px;height:128px}.amount{top:23px;right:5px;padding:6px 9px;font-size:15px}.card{width:calc(100vw - 16px);padding-inline:6px}}
@media(prefers-reduced-motion:reduce){.rays,.orbit,.aura,.icon{animation:none!important}.card.show,.card.hide{animation:none!important}.card.show{opacity:1;transform:none}.card.hide{opacity:0}}
</style></head><body><div class="stage"><div id="card" class="card"><div class="visual"><div class="rays"></div><div class="orbit"></div><div class="aura"></div><img id="icon" class="icon hidden" alt="Gift"><div id="amount" class="amount"></div></div><div id="custom" class="custom"></div><div id="sender" class="sender"></div></div></div>
<script>
const ROOM=${safe};const card=document.getElementById('card'),icon=document.getElementById('icon'),amount=document.getElementById('amount'),custom=document.getElementById('custom'),sender=document.getElementById('sender');let queue=[],busy=false,ws;
function clean(v){return String(v??'').replace(/[\\x00-\\x1f\\x7f]/g,' ').trim().slice(0,120)}
function play(e){busy=true;const animation=['glow_rotate_pulse','glow','pulse','rotate','none'].includes(e.animation)?e.animation:'glow_rotate_pulse';card.className='card show anim-'+animation+' '+(e.show_gift_information?'showinfo':'hideinfo');custom.textContent=clean(e.custom_text);sender.textContent=e.sender?'By '+clean(e.sender):'';amount.textContent='×'+Math.max(1,Number(e.amount)||1);if(e.icon_url&&(e.icon_url.startsWith('https://')||e.icon_url.startsWith('data:image/'))){icon.src=e.icon_url;icon.classList.remove('hidden')}else{icon.removeAttribute('src');icon.classList.add('hidden')}const duration=Math.max(1500,Math.min(12000,Number(e.duration_ms)||4500));setTimeout(()=>{card.className='card hide';setTimeout(()=>{card.className='card';busy=false;next()},430)},duration)}
function next(){if(busy||!queue.length)return;play(queue.shift())}
function connect(){ws=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/ws/'+ROOM);ws.onmessage=e=>{try{const data=JSON.parse(e.data);if(data.kind==='gift'){queue.push(data);if(queue.length>8)queue.shift();next()}}catch{}};ws.onclose=()=>setTimeout(connect,2000);ws.onerror=()=>{try{ws.close()}catch{}}}connect();
</script></body></html>`;
}
