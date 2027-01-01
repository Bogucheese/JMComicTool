package com.jmcomic.remote;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Bundle;
import android.view.Menu;
import android.view.MenuItem;
import android.view.View;
import android.webkit.DownloadListener;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.Toast;

public class MainActivity extends Activity {

    private static final String PREFS = "jmremote";
    private static final String KEY_ADDR = "addr";

    private WebView web;
    private ProgressBar bar;
    private SharedPreferences prefs;

    @Override
    @SuppressLint("SetJavaScriptEnabled")
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);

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

        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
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
        web.setDownloadListener(new DownloadListener() {
            public void onDownloadStart(String url, String ua, String cd, String mime, long len) {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                } catch (Exception e) {
                    Toast.makeText(MainActivity.this, "没有可用的浏览器", Toast.LENGTH_SHORT).show();
                }
            }
        });

        String addr = prefs.getString(KEY_ADDR, null);
        if (addr == null || addr.trim().isEmpty()) {
            askAddress(true);
        } else {
            loadServer(addr);
        }
    }

    private void loadServer(String addr) {
        if (!addr.startsWith("http://") && !addr.startsWith("https://")) {
            addr = "http://" + addr;
        }
        prefs.edit().putString(KEY_ADDR, addr.trim()).apply();
        bar.setVisibility(View.VISIBLE);
        web.loadUrl(addr.trim());
    }

    private void askAddress(final boolean firstTime) {
        LinearLayout box = new LinearLayout(this);
        box.setPadding(48, 24, 48, 0);
        box.setOrientation(LinearLayout.VERTICAL);
        final EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setHint("电脑的IP:端口  例如 192.168.1.10:5000");
        String cur = prefs.getString(KEY_ADDR, "");
        if (!cur.isEmpty()) input.setText(cur.replaceFirst("^https?://", ""));
        box.addView(input);
        new AlertDialog.Builder(this)
                .setTitle(firstTime ? "连接到电脑上的 JMComic 工具" : "更改电脑地址")
                .setMessage(firstTime ? "请确认手机和电脑连的是同一个 WiFi，\n在电脑上打开工具页面，浏览器地址栏里的 192.168.x.x:5000 填到下面。"
                        : null)
                .setView(box)
                .setCancelable(!firstTime)
                .setPositiveButton("连接", (d, w) -> {
                    String a = input.getText().toString().trim();
                    if (a.isEmpty()) {
                        Toast.makeText(this, "地址不能为空", Toast.LENGTH_SHORT).show();
                        askAddress(firstTime);
                    } else {
                        loadServer(a);
                    }
                })
                .setNegativeButton(firstTime ? "退出" : "取消", (d, w) -> {
                    if (firstTime) finish();
                })
                .show();
    }

    private void showError() {
        bar.setVisibility(View.GONE);
        String html = "<html><body style='background:#0f1117;color:#e6e6e6;"
                + "font-size:18px;text-align:center;padding-top:120px'>"
                + "<p>连不上电脑 (｡•́︿•̀｡)</p>"
                + "<p style='font-size:14px;color:#8b8f98'>请确认：<br/>1. 电脑上的 JMComic 工具已打开<br/>"
                + "2. 手机和电脑连同一个 WiFi<br/>3. 地址填的是电脑的 IP</p>"
                + "<p><a style='color:#4f7cff' href='javascript:JMR.reload()'>重新连接</a>&nbsp;&nbsp;"
                + "<a style='color:#4f7cff' href='javascript:JMR.change()'>更改地址</a></p>"
                + "</body></html>";
        web.loadData(html, "text/html", "utf-8");
    }

    class JMR {
        @android.webkit.JavascriptInterface
        public void reload() {
            runOnUiThread(() -> web.reload());
        }

        @android.webkit.JavascriptInterface
        public void change() {
            runOnUiThread(() -> askAddress(false));
        }
    }

    @Override
    public boolean onCreateOptionsMenu(Menu menu) {
        menu.add(0, 1, 0, "刷新");
        menu.add(0, 2, 0, "更改电脑地址");
        return true;
    }

    @Override
    public boolean onOptionsItemSelected(MenuItem item) {
        if (item.getItemId() == 1) {
            web.reload();
            return true;
        }
        if (item.getItemId() == 2) {
            askAddress(false);
            return true;
        }
        return super.onOptionsItemSelected(item);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }
}
