package com.tigerai.mobile;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Build;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.net.URI;
import java.net.URISyntaxException;

public final class MainActivity extends Activity {
    private static final int FILE_PICKER_REQUEST = 4107;
    private static final String PREFS = "tiger_ai_mobile";
    private static final String SERVER_KEY = "server_url";

    private LinearLayout root;
    private LinearLayout setupPanel;
    private EditText serverInput;
    private TextView status;
    private WebView webView;
    private ValueCallback<Uri[]> fileChooserCallback;
    private String serverOrigin;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        buildScreen();
        String saved = getPreferences(MODE_PRIVATE).getString(SERVER_KEY, "");
        if (!saved.isEmpty()) {
            serverInput.setText(saved);
            connectToServer(saved);
        }
    }

    private void buildScreen() {
        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(11, 18, 32));
        root.setPadding(dp(12), dp(12), dp(12), dp(8));

        TextView brand = new TextView(this);
        brand.setText("TIGER AI");
        brand.setTextColor(Color.WHITE);
        brand.setTextSize(21);
        brand.setPadding(dp(4), dp(6), dp(4), dp(10));
        root.addView(brand, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        setupPanel = new LinearLayout(this);
        setupPanel.setOrientation(LinearLayout.VERTICAL);
        setupPanel.setPadding(dp(12), dp(12), dp(12), dp(12));
        setupPanel.setBackgroundColor(Color.rgb(18, 30, 48));

        TextView instructions = new TextView(this);
        instructions.setText("Unganisha TIGER AI backend yako. Tumia anwani salama ya HTTPS.");
        instructions.setTextColor(Color.LTGRAY);
        instructions.setTextSize(14);
        setupPanel.addView(instructions);

        serverInput = new EditText(this);
        serverInput.setSingleLine(true);
        serverInput.setTextColor(Color.WHITE);
        serverInput.setHintTextColor(Color.GRAY);
        serverInput.setHint("https://your-tiger-ai-server.example");
        serverInput.setInputType( android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        setupPanel.addView(serverInput, spacedParams());

        Button connect = new Button(this);
        connect.setText("Unganisha");
        connect.setOnClickListener(v -> connectToServer(serverInput.getText().toString()));
        setupPanel.addView(connect, spacedParams());
        root.addView(setupPanel, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        status = new TextView(this);
        status.setTextColor(Color.rgb(174, 194, 220));
        status.setTextSize(12);
        status.setPadding(dp(4), dp(8), dp(4), dp(8));
        root.addView(status);

        webView = new WebView(this);
        webView.setBackgroundColor(Color.rgb(11, 18, 32));
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(true);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setSupportZoom(false);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            settings.setSafeBrowsingEnabled(true);
        }
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri target = request.getUrl();
                return !isSameOrigin(target);
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                status.setText("TIGER AI dashboard imefunguliwa.");
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) {
                    status.setText("Imeshindikana kufungua server. Hakiki URL na muunganisho wa intaneti.");
                }
            }
        });
        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                             FileChooserParams params) {
                if (fileChooserCallback != null) fileChooserCallback.onReceiveValue(null);
                fileChooserCallback = callback;
                Intent picker = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                picker.addCategory(Intent.CATEGORY_OPENABLE);
                picker.setType("*/*");
                try {
                    startActivityForResult(picker, FILE_PICKER_REQUEST);
                    return true;
                } catch (Exception e) {
                    fileChooserCallback = null;
                    callback.onReceiveValue(null);
                    status.setText("Kifungua faili hakipatikani kwenye kifaa hiki.");
                    return false;
                }
            }
        });
        root.addView(webView, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        webView.setVisibility(View.GONE);
        setContentView(root);
    }

    private void connectToServer(String rawUrl) {
        String normalized = validateServerUrl(rawUrl);
        if (normalized == null) {
            status.setText("Weka URL halali ya HTTPS ya backend (mfano https://ai.example.com).");
            return;
        }
        serverOrigin = normalized;
        getPreferences(MODE_PRIVATE).edit().putString(SERVER_KEY, normalized).apply();
        serverInput.setText(normalized);
        setupPanel.setVisibility(View.GONE);
        webView.setVisibility(View.VISIBLE);
        status.setText("Inaunganisha kwenye TIGER AI...");
        webView.loadUrl(normalized);
    }

    private String validateServerUrl(String raw) {
        if (raw == null) return null;
        String candidate = raw.trim();
        if (candidate.isEmpty() || candidate.length() > 2048) return null;
        try {
            URI uri = new URI(candidate);
            if (!"https".equalsIgnoreCase(uri.getScheme())
                    || uri.getHost() == null
                    || uri.getUserInfo() != null
                    || uri.getQuery() != null
                    || uri.getFragment() != null
                    || (uri.getPath() != null && !uri.getPath().isEmpty() && !"/".equals(uri.getPath()))) {
                return null;
            }
            int port = uri.getPort();
            if (port != -1 && (port < 1 || port > 65535)) return null;
            String host = uri.getHost().toLowerCase();
            return "https://" + host + (port == -1 || port == 443 ? "" : ":" + port);
        } catch (URISyntaxException e) {
            return null;
        }
    }

    private boolean isSameOrigin(Uri target) {
        if (target == null || serverOrigin == null) return false;
        try {
            URI base = new URI(serverOrigin);
            String scheme = target.getScheme();
            String host = target.getHost();
            int port = target.getPort() == -1 ? 443 : target.getPort();
            int basePort = base.getPort() == -1 ? 443 : base.getPort();
            return "https".equalsIgnoreCase(scheme)
                    && base.getHost().equalsIgnoreCase(host)
                    && basePort == port;
        } catch (URISyntaxException e) {
            return false;
        }
    }

    private LinearLayout.LayoutParams spacedParams() {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        params.topMargin = dp(8);
        return params;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.getVisibility() == View.VISIBLE && webView.canGoBack()) {
            webView.goBack();
        } else if (webView != null && webView.getVisibility() == View.VISIBLE) {
            webView.setVisibility(View.GONE);
            setupPanel.setVisibility(View.VISIBLE);
            status.setText("Weka server URL ili kuunganisha tena.");
        } else {
            super.onBackPressed();
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == FILE_PICKER_REQUEST && fileChooserCallback != null) {
            Uri[] result = resultCode == RESULT_OK && data != null && data.getData() != null
                    ? new Uri[]{data.getData()} : null;
            fileChooserCallback.onReceiveValue(result);
            fileChooserCallback = null;
        }
    }

    @Override
    protected void onDestroy() {
        if (fileChooserCallback != null) {
            fileChooserCallback.onReceiveValue(null);
            fileChooserCallback = null;
        }
        if (webView != null) {
            webView.stopLoading();
            webView.destroy();
        }
        super.onDestroy();
    }
}
