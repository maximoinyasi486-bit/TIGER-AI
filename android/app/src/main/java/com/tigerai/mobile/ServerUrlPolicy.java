package com.tigerai.mobile;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;

final class ServerUrlPolicy {
    private ServerUrlPolicy() {}

    static String normalize(String raw) {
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
            String host = uri.getHost().toLowerCase(Locale.ROOT);
            return "https://" + host + (port == -1 || port == 443 ? "" : ":" + port);
        } catch (URISyntaxException e) {
            return null;
        }
    }
}
