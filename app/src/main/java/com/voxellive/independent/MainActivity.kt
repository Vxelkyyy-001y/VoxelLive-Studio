package com.voxellive.independent

import android.Manifest
import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import java.net.HttpURLConnection
import java.net.URL
import org.json.JSONObject
import kotlin.concurrent.thread

class MainActivity : Activity() {
    companion object {
        private const val DASHBOARD_URL = "http://127.0.0.1:8766/"
        private const val STATUS_BRIDGE_URL = "http://127.0.0.1:8767/status"
        private const val REQUEST_NOTIFICATIONS = 3101
        private const val MAX_STARTUP_ATTEMPTS = 100
    }

    private val handler = Handler(Looper.getMainLooper())
    private lateinit var root: FrameLayout
    private lateinit var webView: WebView
    private lateinit var progress: ProgressBar
    private lateinit var statusText: TextView
    private lateinit var retryButton: Button
    private lateinit var startupOverlay: LinearLayout
    private var attempts = 0
    @Volatile private var probeRunning = false
    private var pageLoaded = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = Color.rgb(12, 16, 32)
        window.navigationBarColor = Color.rgb(12, 16, 32)
        buildScreen()
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestNotificationPermissionIfNeeded()
        } else {
            startVoxelLiveService()
            waitForDashboard()
        }
    }

    private fun buildScreen() {
        root = FrameLayout(this).apply { setBackgroundColor(Color.rgb(12, 16, 32)) }
        webView = WebView(this).apply {
            setBackgroundColor(Color.rgb(12, 16, 32))
            settings.javaScriptEnabled = true
            addJavascriptInterface(DashboardBridge(), "VoxelLiveNative")
            settings.domStorageEnabled = true
            settings.databaseEnabled = true
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.loadsImagesAutomatically = true
            settings.javaScriptCanOpenWindowsAutomatically = false
            settings.setSupportZoom(false)
            webChromeClient = WebChromeClient()
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                    val uri = request?.url ?: return false
                    val host = uri.host.orEmpty()
                    if (host == "127.0.0.1" || host == "localhost" || host == "fonts.googleapis.com" || host == "fonts.gstatic.com") {
                        return false
                    }
                    if (uri.scheme == "https") {
                        try { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(uri.toString()))) }
                        catch (_: Exception) { Toast.makeText(this@MainActivity, "Tidak dapat membuka tautan", Toast.LENGTH_SHORT).show() }
                        return true
                    }
                    return true
                }

                override fun onPageFinished(view: WebView?, url: String?) {
                    pageLoaded = true
                    this@MainActivity.progress.setVisibility(View.GONE)
                    statusText.visibility = View.GONE
                    retryButton.visibility = View.GONE
                    webView.visibility = View.VISIBLE
                    startupOverlay.visibility = View.GONE
                    installWebSocketDashboardCard()
                }
            }
        }

        progress = ProgressBar(this).apply { isIndeterminate = true }
        statusText = TextView(this).apply {
            text = "Menyiapkan VoxelLive dan server lokal…"
            setTextColor(Color.WHITE)
            textSize = 15f
            gravity = Gravity.CENTER
        }
        retryButton = Button(this).apply {
            text = "COBA LAGI"
            visibility = View.GONE
            setOnClickListener {
                attempts = 0
                statusText.text = "Menghubungkan ke dashboard lokal…"
                progress.visibility = View.VISIBLE
                retryButton.visibility = View.GONE
                startVoxelLiveService()
                waitForDashboard()
            }
        }

        root.addView(webView, FrameLayout.LayoutParams(-1, -1))
        startupOverlay = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(40, 32, 40, 32)
        }
        startupOverlay.addView(progress, LinearLayout.LayoutParams(56, 56).apply { gravity = Gravity.CENTER })
        startupOverlay.addView(statusText, LinearLayout.LayoutParams(-1, -2).apply { topMargin = 22 })
        startupOverlay.addView(retryButton, LinearLayout.LayoutParams(-2, -2).apply { topMargin = 18; gravity = Gravity.CENTER })
        root.addView(startupOverlay, FrameLayout.LayoutParams(-1, -1))
        setContentView(root)
        webView.visibility = View.GONE
    }

    private inner class DashboardBridge {
        @JavascriptInterface
        fun getWebSocketInfo(): String {
            var connection: HttpURLConnection? = null
            return try {
                connection = (URL(STATUS_BRIDGE_URL).openConnection() as HttpURLConnection).apply {
                    connectTimeout = 700
                    readTimeout = 700
                    requestMethod = "GET"
                    useCaches = false
                }
                if (connection.responseCode !in 200..299) {
                    throw IllegalStateException("Status bridge is not ready")
                }
                connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            } catch (_: Exception) {
                JSONObject()
                    .put("ok", false)
                    .put("websocket_ready", false)
                    .put("websocket_host", "")
                    .put("websocket_port", 6464)
                    .toString()
            } finally {
                connection?.disconnect()
            }
        }

        @JavascriptInterface
        fun copyText(value: String) {
            val text = value.trim()
            if (!text.startsWith("ws://") && !text.startsWith("/connect ws://")) return
            handler.post {
                try {
                    val clipboard = getSystemService(CLIPBOARD_SERVICE) as ClipboardManager
                    clipboard.setPrimaryClip(ClipData.newPlainText("VoxelLive WebSocket", text))
                    Toast.makeText(this@MainActivity, "WebSocket berhasil disalin", Toast.LENGTH_SHORT).show()
                } catch (_: Exception) {
                    Toast.makeText(this@MainActivity, "Gagal menyalin WebSocket", Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun installWebSocketDashboardCard() {
        val script = """
            (function () {
              if (!document.body || !window.VoxelLiveNative) return;
              var card = document.getElementById('voxellive-ws-card');
              if (!card) {
                var style = document.createElement('style');
                style.textContent =
                  '#voxellive-ws-card{box-sizing:border-box;margin:12px;padding:14px 15px;border-radius:16px;border:1px solid rgba(150,155,255,.25);background:linear-gradient(135deg,#10172d,#20244a);color:#f8fafc;font-family:Arial,sans-serif;position:relative;z-index:20;}' +
                  '#voxellive-ws-card *{box-sizing:border-box;}' +
                  '#voxellive-ws-card .vxl-ws-head{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:12px;}' +
                  '#voxellive-ws-card .vxl-ws-title{font-size:13px;font-weight:800;letter-spacing:.5px;}' +
                  '#voxellive-ws-card .vxl-ws-sub{display:block;margin-top:4px;font-size:11px;color:#b8c1dc;}' +
                  '#voxellive-ws-card .vxl-ws-status{white-space:nowrap;border-radius:20px;padding:5px 9px;background:#493a20;color:#ffd58a;font-size:10px;font-weight:800;}' +
                  '#voxellive-ws-card .vxl-ws-status[data-state=ready]{background:#123d32;color:#8af0c4;}' +
                  '#voxellive-ws-card .vxl-ws-field{margin-top:10px;}' +
                  '#voxellive-ws-card .vxl-ws-label{display:block;margin-bottom:6px;color:#bac5e3;font-size:10px;font-weight:700;letter-spacing:.7px;}' +
                  '#voxellive-ws-card code{display:block;overflow-wrap:anywhere;padding:10px;border-radius:9px;background:rgba(4,8,20,.55);color:#fff;font-size:12px;}' +
                  '#voxellive-ws-card .vxl-ws-actions{display:flex;gap:8px;margin-top:8px;flex-wrap:wrap;}' +
                  '#voxellive-ws-card button{border:0;border-radius:9px;padding:9px 12px;background:#7565ff;color:white;font-size:10px;font-weight:800;letter-spacing:.3px;}' +
                  '#voxellive-ws-card button.secondary{background:#343b5b;}' +
                  '#voxellive-ws-card button:disabled{opacity:.45;}';
                document.head.appendChild(style);
                card = document.createElement('section');
                card.id = 'voxellive-ws-card';
                card.innerHTML =
                  '<div class="vxl-ws-head"><div><div class="vxl-ws-title">MINECRAFT WEBSOCKET</div><small class="vxl-ws-sub">Server lokal otomatis berjalan di perangkat ini</small></div><span id="vxl-ws-status" class="vxl-ws-status">STARTING</span></div>' +
                  '<div class="vxl-ws-field"><span class="vxl-ws-label">WEBSOCKET LINK</span><code id="vxl-ws-link">Mendeteksi alamat LAN…</code><div class="vxl-ws-actions"><button id="vxl-ws-copy-link" type="button">SALIN LINK</button></div></div>' +
                  '<div class="vxl-ws-field"><span class="vxl-ws-label">MINECRAFT COMMAND</span><code id="vxl-ws-command">Menunggu alamat LAN…</code><div class="vxl-ws-actions"><button id="vxl-ws-copy-command" class="secondary" type="button">SALIN COMMAND</button></div></div>';
                document.body.insertBefore(card, document.body.firstChild);
              }

              function refreshWebSocketInfo() {
                try {
                  var data = JSON.parse(window.VoxelLiveNative.getWebSocketInfo());
                  var host = String(data.websocket_host || '');
                  var port = Number(data.websocket_port || 6464);
                  var ready = data.websocket_ready === true;
                  var link = host ? ('ws://' + host + ':' + port) : '';
                  var command = link ? ('/connect ' + link) : '';
                  var status = document.getElementById('vxl-ws-status');
                  var linkNode = document.getElementById('vxl-ws-link');
                  var commandNode = document.getElementById('vxl-ws-command');
                  var copyLink = document.getElementById('vxl-ws-copy-link');
                  var copyCommand = document.getElementById('vxl-ws-copy-command');
                  if (!status || !linkNode || !commandNode || !copyLink || !copyCommand) return;
                  linkNode.textContent = link || 'Hubungkan HP ke Wi-Fi yang sama dengan Minecraft';
                  commandNode.textContent = command || 'Menunggu alamat jaringan lokal…';
                  status.textContent = ready ? 'WEBSOCKET READY' : (host ? 'STARTING…' : 'WAITING FOR WI-FI');
                  status.setAttribute('data-state', ready ? 'ready' : 'waiting');
                  copyLink.disabled = !link;
                  copyCommand.disabled = !command;
                  window.__voxelliveWsLink = link;
                  window.__voxelliveWsCommand = command;
                  copyLink.onclick = function () {
                    if (window.__voxelliveWsLink) window.VoxelLiveNative.copyText(window.__voxelliveWsLink);
                  };
                  copyCommand.onclick = function () {
                    if (window.__voxelliveWsCommand) window.VoxelLiveNative.copyText(window.__voxelliveWsCommand);
                  };
                } catch (error) {
                  var statusNode = document.getElementById('vxl-ws-status');
                  if (statusNode) {
                    statusNode.textContent = 'STARTING…';
                    statusNode.setAttribute('data-state', 'waiting');
                  }
                }
              }

              if (window.__voxelliveWsTimer) window.clearInterval(window.__voxelliveWsTimer);
              refreshWebSocketInfo();
              window.__voxelliveWsTimer = window.setInterval(refreshWebSocketInfo, 2500);
            })();
        """.trimIndent()
        webView.evaluateJavascript(script, null)
    }

    private fun requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQUEST_NOTIFICATIONS)
        }
    }

    @Deprecated("Deprecated in Android, retained for permission-result compatibility")
    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQUEST_NOTIFICATIONS) {
            if (grantResults.isEmpty() || grantResults[0] != PackageManager.PERMISSION_GRANTED) {
                Toast.makeText(
                    this,
                    "Izin notifikasi ditolak. Status koneksi tidak akan terlihat di panel notifikasi.",
                    Toast.LENGTH_LONG
                ).show()
            }
            // The runtime still starts so the dashboard remains usable. Android may
            // hide the foreground notification from the drawer until permission is granted.
            startVoxelLiveService()
            waitForDashboard()
        }
    }

    private fun startVoxelLiveService() {
        try {
            val intent = Intent(this, VoxelLiveService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) startForegroundService(intent) else startService(intent)
        } catch (error: Exception) {
            statusText.text = "Tidak dapat menjalankan layanan VoxelLive: ${error.message ?: "error"}"
            retryButton.visibility = View.VISIBLE
        }
    }

    private fun waitForDashboard() {
        if (probeRunning || pageLoaded) return
        probeRunning = true
        thread(name = "VoxelLive-Dashboard-Probe") {
            var responseCode = -1
            try {
                val connection = (URL(DASHBOARD_URL).openConnection() as HttpURLConnection).apply {
                    connectTimeout = 900
                    readTimeout = 900
                    requestMethod = "GET"
                    useCaches = false
                }
                responseCode = connection.responseCode
                connection.disconnect()
            } catch (_: Exception) {
                // The embedded server may still be starting.
            }
            runOnUiThread {
                probeRunning = false
                if (responseCode in 200..299) {
                    statusText.text = "Dashboard siap. Membuka VoxelLive…"
                    webView.loadUrl(DASHBOARD_URL)
                } else {
                    attempts++
                    if (attempts >= MAX_STARTUP_ATTEMPTS) {
                        progress.visibility = View.GONE
                        statusText.text = "Server lokal belum merespons. Tekan COBA LAGI untuk memulai ulang layanan."
                        retryButton.visibility = View.VISIBLE
                    } else {
                        statusText.text = "Menyiapkan VoxelLive… ($attempts/$MAX_STARTUP_ATTEMPTS)"
                        handler.postDelayed({ waitForDashboard() }, 500)
                    }
                }
            }
        }
    }

    @Deprecated("Deprecated in Android, retained for back-navigation compatibility")
    override fun onBackPressed() {
        if (::webView.isInitialized && webView.canGoBack()) webView.goBack() else super.onBackPressed()
    }

    override fun onResume() {
        super.onResume()
        if (::webView.isInitialized) webView.onResume()
    }

    override fun onPause() {
        if (::webView.isInitialized) webView.onPause()
        super.onPause()
    }

    override fun onDestroy() {
        handler.removeCallbacksAndMessages(null)
        if (::webView.isInitialized) {
            webView.stopLoading()
            webView.destroy()
        }
        // The foreground service intentionally stays alive after the dashboard Activity closes.
        super.onDestroy()
    }
}
