package com.jmcomic.tool;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Intent;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.webkit.DownloadListener;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.LinearLayout;
import android.widget.ProgressBar;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

public class MainActivity extends Activity {

    private WebView web;
    private ProgressBar bar;
    private boolean pythonStarted = false;

    @Override
    @SuppressLint("SetJavaScriptEnabled")
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        bar = new ProgressBar(this);
        bar.setLayoutParams(new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 12));
        web = new WebView(this);
        web.setLayoutParams(new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.MATCH_PARENT));
        root.addView(bar);
        root.addView(web);
        setContentView(root);

        getWindow().setStatusBarColor(android.graphics.Color.parseColor("#0f1117"));
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.addJavascriptInterface(new JMR(), "JMR");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageStarted(WebView v, String url, Bitmap favicon) {
                bar.setVisibility(View.VISIBLE);
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                bar.setVisibility(View.GONE);
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame()) showError();
            }
        });
        web.setWebChromeClient(new WebChromeClient());
        web.setDownloadListener(new DownloadListener() {
            public void onDownloadStart(String url, String ua, String cd, String mime, long len) {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                } catch (Exception ignored) {
                }
            }
        });

        startPythonAndLoad();
    }

    private void startPythonAndLoad() {
        new Thread(() -> {
            try {
                if (!Python.isStarted()) {
                    Python.start(new AndroidPlatform(getApplicationContext()));
                }
                String dataDir = getExternalFilesDir(null).getAbsolutePath() + "/data";
                Python.getInstance().getModule("bootstrap")
                        .callAttr("start", dataDir);
                pythonStarted = true;
            } catch (Exception e) {
                runOnUiThread(() -> showError());
                return;
            }
            runOnUiThread(() -> web.loadUrl("http://127.0.0.1:5000/"));
        }).start();
    }

    private void showError() {
        bar.setVisibility(View.GONE);
        // 引擎启动需要几秒，页面会自动重试
        String html = "<html><head><meta http-equiv='refresh' content='2'></head>"
                + "<body style='background:#0f1117;color:#e6e6e6;font-size:18px;"
                + "text-align:center;padding-top:120px'>"
                + "<p>正在启动下载引擎…</p>"
                + "<p style='font-size:14px;color:#8b8f98'>首次启动需要十几秒，请保持本页打开</p>"
                + "</body></html>";
        web.loadData(html, "text/html", "utf-8");
    }

    class JMR {
        @android.webkit.JavascriptInterface
        public void reload() {
            runOnUiThread(() -> web.reload());
        }
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }
}
