from pathlib import Path
from datetime import datetime
import shutil

p = Path("backend/app/static/dashboard.html")
s = p.read_text()

marker = "TIGER_CONNECTORS_UI_V1"
if marker in s:
    raise SystemExit("STOP: Connectors UI already integrated; no changes made.")

nav_anchor = '<button type="button" data-target="files-panel">▧ Library & Files</button>'
panel_anchor = '          <section class="panel" id="files-panel">'
js_anchor = '    $("provider-check-btn").addEventListener("click", async () => {'

for name, anchor in (
    ("navigation", nav_anchor),
    ("panel", panel_anchor),
    ("JavaScript", js_anchor),
):
    if s.count(anchor) != 1:
        raise SystemExit(f"STOP: Expected exactly one {name} insertion point; found {s.count(anchor)}.")

nav = '''
            <button type="button" data-target="connectors-panel">🔌 Connectors</button>'''

panel = '''
          <!-- TIGER_CONNECTORS_UI_V1 -->
          <section class="panel" id="connectors-panel">
            <div class="section-title">
              <h2>Connectors</h2>
              <button type="button" class="secondary" id="connectors-refresh-btn">Refresh</button>
            </div>
            <p class="muted">Connect external services to your TIGER AI workspace. Credentials are encrypted and never displayed after saving.</p>
            <div class="approval-card">
              <h3>Add GitHub connection</h3>
              <p class="muted">Currently supports a GitHub Personal Access Token. Use a token with only the permissions you need. OAuth is not implemented yet.</p>
              <form id="connector-form">
                <label for="connector-display-name">Connection name</label>
                <input id="connector-display-name" maxlength="120" required placeholder="My GitHub account">
                <label for="connector-provider">Provider</label>
                <select id="connector-provider" required>
                  <option value="github">GitHub</option>
                </select>
                <label for="connector-credential">GitHub Personal Access Token</label>
                <input id="connector-credential" type="password" maxlength="65536" autocomplete="new-password" required placeholder="Paste token here">
                <label for="connector-scopes">Scopes (optional, comma separated)</label>
                <input id="connector-scopes" maxlength="1000" placeholder="repo, read:user">
                <div class="actions"><button type="submit" id="connector-save-btn">Save encrypted connection</button></div>
              </form>
              <div class="error" id="connector-error" role="alert"></div>
            </div>
            <h3>Saved connections</h3>
            <div id="connector-list" class="approval-list" aria-live="polite"><div class="empty">Loading connections…</div></div>
            <h3>Recent connector activity</h3>
            <div id="connector-audit-list" class="approval-list"><div class="empty">No activity loaded.</div></div>
          </section>
          <!-- END TIGER_CONNECTORS_UI_V1 -->
'''

js = r'''
    // TIGER_CONNECTORS_UI_V1
    function renderConnectors(items) {
      const list = $("connector-list");
      list.replaceChildren();
      if (!Array.isArray(items) || !items.length) {
        addText(list, "div", "empty", "No connectors saved yet.");
        return;
      }
      for (const item of items) {
        const card = document.createElement("article");
        card.className = "approval-card";
        addText(card, "h3", "", item.display_name || item.provider || "Connector");
        addText(card, "div", "muted", "Provider: " + item.provider);
        addText(card, "div", "muted", "Status: " + item.status);
        addText(card, "div", "muted", "Scopes: " + ((item.scopes || []).join(", ") || "not specified"));
        if (item.last_checked_at) addText(card, "div", "muted", "Last checked: " + item.last_checked_at);
        const actions = document.createElement("div");
        actions.className = "actions";
        if (item.provider === "github" && item.status !== "disconnected") {
          const check = document.createElement("button");
          check.type = "button";
          check.textContent = "Check connection";
          check.addEventListener("click", async () => {
            check.disabled = true;
            setError("connector-error");
            try {
              const result = await api("/connectors/" + encodeURIComponent(item.connector_id) + "/check", {method:"POST"});
              setError("connector-error", result.message || (result.connected ? "GitHub connected." : "GitHub check failed."));
              await loadConnectors();
            } catch (error) {
              setError("connector-error", error.message);
              await loadConnectors();
            } finally {
              check.disabled = false;
            }
          });
          actions.appendChild(check);
        }
        if (item.status !== "disconnected") {
          const disconnect = document.createElement("button");
          disconnect.type = "button";
          disconnect.className = "danger";
          disconnect.textContent = "Disconnect";
          disconnect.addEventListener("click", async () => {
            if (!window.confirm("Disconnect this connector and erase its stored credential?")) return;
            disconnect.disabled = true;
            try {
              await api("/connectors/" + encodeURIComponent(item.connector_id), {method:"DELETE"});
              setError("connector-error", "Connector disconnected and stored credential erased.");
              await loadConnectors();
            } catch (error) {
              setError("connector-error", error.message);
            } finally {
              disconnect.disabled = false;
            }
          });
          actions.appendChild(disconnect);
        }
        card.appendChild(actions);
        list.appendChild(card);
      }
    }

    async function loadConnectors() {
      const list = $("connector-list");
      list.textContent = "Loading connectors…";
      try {
        const items = await api("/connectors?limit=100");
        renderConnectors(items);
        const logs = await api("/connectors/audit?limit=20");
        const audit = $("connector-audit-list");
        audit.replaceChildren();
        if (!Array.isArray(logs) || !logs.length) {
          addText(audit, "div", "empty", "No connector activity yet.");
        } else {
          for (const entry of logs) {
            const card = document.createElement("article");
            card.className = "approval-card";
            addText(card, "div", "", entry.action);
            addText(card, "div", "muted", "Connector: " + entry.connector_id);
            addText(card, "div", "muted", entry.created_at);
            audit.appendChild(card);
          }
        }
      } catch (error) {
        list.replaceChildren();
        addText(list, "div", "error", "Could not load connectors: " + error.message);
      }
    }

    $("connector-form").addEventListener("submit", async event => {
      event.preventDefault();
      const button = $("connector-save-btn");
      const credentialInput = $("connector-credential");
      button.disabled = true;
      setError("connector-error");
      try {
        const scopes = $("connector-scopes").value.split(",").map(x => x.trim()).filter(Boolean);
        await api("/connectors", {
          method: "POST",
          body: JSON.stringify({
            provider: $("connector-provider").value,
            display_name: $("connector-display-name").value.trim(),
            credential: credentialInput.value,
            scopes
          })
        });
        credentialInput.value = "";
        $("connector-scopes").value = "";
        $("connector-display-name").value = "";
        setError("connector-error", "Connection saved with encrypted credential. Run Check connection to verify it.");
        await loadConnectors();
      } catch (error) {
        setError("connector-error", error.message);
      } finally {
        button.disabled = false;
      }
    });

    $("connectors-refresh-btn").addEventListener("click", loadConnectors);
    // END TIGER_CONNECTORS_UI_V1

'''

backup = p.with_name(p.name + ".connectors-ui-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".bak")
shutil.copy2(p, backup)

s = s.replace(nav_anchor, nav_anchor + nav, 1)
s = s.replace(panel_anchor, panel + panel_anchor, 1)
s = s.replace(js_anchor, js + js_anchor, 1)
p.write_text(s)

print("Connectors UI integrated.")
print("Backup:", backup)
print("Updated:", p)
