package com.tigerai.mobile;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

import org.junit.Test;

public final class ServerUrlPolicyTest {
    @Test
    public void normalizesHttpsOrigin() {
        assertEquals("https://ai.example.com", ServerUrlPolicy.normalize(" HTTPS://AI.EXAMPLE.COM/ "));
        assertEquals("https://ai.example.com:8443", ServerUrlPolicy.normalize("https://AI.EXAMPLE.COM:8443"));
    }

    @Test
    public void rejectsNonHttpsAndEmbeddedCredentials() {
        assertNull(ServerUrlPolicy.normalize("http://ai.example.com"));
        assertNull(ServerUrlPolicy.normalize("https://user:pass@ai.example.com"));
    }

    @Test
    public void rejectsPathsQueriesAndFragments() {
        assertNull(ServerUrlPolicy.normalize("https://ai.example.com/api"));
        assertNull(ServerUrlPolicy.normalize("https://ai.example.com/?token=x"));
        assertNull(ServerUrlPolicy.normalize("https://ai.example.com/#dashboard"));
    }

    @Test
    public void rejectsInvalidAndOversizedInput() {
        assertNull(ServerUrlPolicy.normalize(null));
        assertNull(ServerUrlPolicy.normalize("   "));
        assertNull(ServerUrlPolicy.normalize("https://"));
        assertNull(ServerUrlPolicy.normalize("https://ai.example.com:99999"));
        assertNull(ServerUrlPolicy.normalize("x".repeat(2049)));
    }
}
