package ai.loom.workbench

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Bundle
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast

class MainActivity : Activity() {

    private lateinit var web: WebView
    private lateinit var setupView: LinearLayout
    private lateinit var progress: ProgressBar
    private var fileCallback: ValueCallback<Array<Uri>>? = null
    private val fileRequestCode = 1001

    private val prefs by lazy { getSharedPreferences("loom", MODE_PRIVATE) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = FrameLayout(this)
        root.setBackgroundColor(Color.parseColor("#F5F4F0"))

        web = WebView(this).apply {
            layoutParams = FrameLayout.LayoutParams(-1, -1)
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.databaseEnabled = true
            settings.cacheMode = WebSettings.LOAD_DEFAULT
            settings.mediaPlaybackRequiresUserGesture = false
            settings.allowFileAccess = true
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                    val url = request?.url?.toString() ?: return false
                    if (url.startsWith("http://") || url.startsWith("https://")) {
                        if (!url.startsWith(serverUrl())) {
                            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                            return true
                        }
                    }
                    return false
                }
            }
            webChromeClient = object : WebChromeClient() {
                override fun onProgressChanged(view: WebView?, newProgress: Int) {
                    val bar = this@MainActivity.progress
                    bar.progress = newProgress
                    bar.visibility = if (newProgress >= 100) View.GONE else View.VISIBLE
                }

                override fun onShowFileChooser(
                    webView: WebView?,
                    callback: ValueCallback<Array<Uri>>?,
                    params: FileChooserParams?
                ): Boolean {
                    fileCallback?.onReceiveValue(null)
                    fileCallback = callback
                    return try {
                        val intent = Intent(Intent.ACTION_GET_CONTENT).apply {
                            addCategory(Intent.CATEGORY_OPENABLE)
                            type = "*/*"
                            putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
                        }
                        startActivityForResult(Intent.createChooser(intent, "选择要上传的文档"), fileRequestCode)
                        true
                    } catch (e: Exception) {
                        fileCallback = null
                        false
                    }
                }
            }
        }

        progress = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            layoutParams = FrameLayout.LayoutParams(-1, 6).apply { gravity = Gravity.TOP }
            isIndeterminate = false
            visibility = View.GONE
        }

        setupView = buildSetup()
        root.addView(web)
        root.addView(progress)
        root.addView(setupView)
        setContentView(root)

        val saved = prefs.getString("server", "") ?: ""
        if (saved.isNotBlank()) open(saved) else showSetup()
    }

    private fun serverUrl(): String = prefs.getString("server", "") ?: ""

    private fun normalize(input: String): String {
        var s = input.trim()
        if (!s.startsWith("http://") && !s.startsWith("https://")) s = "http://$s"
        return s.trimEnd('/')
    }

    private fun open(url: String) {
        prefs.edit().putString("server", url).apply()
        setupView.visibility = View.GONE
        web.visibility = View.VISIBLE
        progress.visibility = View.VISIBLE
        web.loadUrl(url)
    }

    private fun showSetup() {
        web.visibility = View.GONE
        setupView.visibility = View.VISIBLE
    }

    private fun buildSetup(): LinearLayout {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(56, 56, 56, 56)
            layoutParams = FrameLayout.LayoutParams(-1, -1)
            setBackgroundColor(Color.parseColor("#F5F4F0"))
        }
        val title = TextView(this).apply {
            text = "Loom 工作台"
            textSize = 26f
            setTextColor(Color.parseColor("#191815"))
            gravity = Gravity.CENTER
        }
        val desc = TextView(this).apply {
            text = "请填写后端地址\n在电脑或服务器上运行 run.sh，手机与它连同一个网络\n例如 http://192.168.1.10:8123"
            textSize = 13f
            setTextColor(Color.parseColor("#8A8478"))
            gravity = Gravity.CENTER
            setPadding(0, 16, 0, 28)
        }
        val input = EditText(this).apply {
            hint = "http://192.168.1.10:8123"
            inputType = InputType.TYPE_TEXT_VARIATION_URI
            setSingleLine(true)
            setText(prefs.getString("server", "") ?: "")
            setTextColor(Color.parseColor("#191815"))
            setHintTextColor(Color.parseColor("#B4AEA2"))
            setPadding(28, 26, 28, 26)
            background = GradientDrawable().apply {
                cornerRadius = 26f
                setColor(Color.WHITE)
                setStroke(2, Color.parseColor("#E7E3DA"))
            }
        }
        val btn = Button(this).apply {
            text = "连接"
            textSize = 15f
            setTextColor(Color.WHITE)
            background = GradientDrawable().apply {
                cornerRadius = 26f
                setColor(Color.parseColor("#4A44D6"))
            }
            setOnClickListener {
                val url = normalize(input.text.toString())
                if (url.length < 10) {
                    Toast.makeText(this@MainActivity, "请填写完整地址", Toast.LENGTH_SHORT).show()
                } else {
                    open(url)
                }
            }
        }
        val switchText = TextView(this).apply {
            text = "连接后，长按标题可在菜单里切换服务器"
            textSize = 11.5f
            setTextColor(Color.parseColor("#8A8478"))
            gravity = Gravity.CENTER
            setPadding(0, 22, 0, 0)
        }
        box.addView(title)
        box.addView(desc)
        box.addView(input, LinearLayout.LayoutParams(-1, -2))
        box.addView(btn, LinearLayout.LayoutParams(-1, 132).apply { topMargin = 28 })
        box.addView(switchText)
        return box
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode == fileRequestCode) {
            if (resultCode == RESULT_OK && data != null) {
                val clip = data.clipData
                val uris: Array<Uri>? = if (clip != null) {
                    Array(clip.itemCount) { clip.getItemAt(it).uri }
                } else {
                    data.data?.let { arrayOf(it) }
                }
                fileCallback?.onReceiveValue(uris)
            } else {
                fileCallback?.onReceiveValue(null)
            }
            fileCallback = null
            return
        }
        super.onActivityResult(requestCode, resultCode, data)
    }

    override fun onBackPressed() {
        if (web.visibility == View.VISIBLE && web.canGoBack()) web.goBack() else showServerMenu()
    }

    private fun showServerMenu() {
        AlertDialog.Builder(this)
            .setTitle("Loom 工作台")
            .setItems(arrayOf("切换服务器", "重新加载", "退出")) { _, which ->
                when (which) {
                    0 -> showSetup()
                    1 -> web.reload()
                    2 -> finish()
                }
            }
            .show()
    }
}
