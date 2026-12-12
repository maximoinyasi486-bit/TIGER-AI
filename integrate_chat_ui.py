from pathlib import Path
from datetime import datetime
import shutil

p = Path("backend/app/static/dashboard.html")
s = p.read_text()

if "TIGER_CONVERSATION_UI_V1" in s:
    raise SystemExit("STOP: Chat UI integration already exists; no changes made.")

checks = [
    '<section class="panel task-form" id="new-task-panel">',
    'function addText(parent, tag, className, value)',
    '// Sidebar navigation: use existing workspace panels and APIs.',
    'renderArtifacts(artifacts);',
    '// Mobile ChatGPT-style slide-out navigation.',
    '</style>',
]
for item in checks:
    if item not in s:
        raise SystemExit("STOP: Required source anchor missing: " + item)

backup = p.with_name("dashboard.html.before-chat-ui-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".bak")
shutil.copy2(p, backup)

css = """
/* TIGER_CONVERSATION_UI_V1 */
.app-main .panel {display:none}
.app-main .panel.panel-active {display:block}
.chat-messages {display:grid;gap:12px;min-height:180px;max-height:58vh;overflow-y:auto;padding:12px 2px}
.chat-message {max-width:92%;padding:12px 14px;border:1px solid #30445f;border-radius:15px;background:#1a2a40;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.5}
.chat-message.user {justify-self:end;background:#203b68;border-color:#4268a0}
.chat-message.assistant {justify-self:start}
.chat-message .chat-role {font-size:.72rem;color:#9fb5d4;font-weight:750;text-transform:uppercase;margin-bottom:5px}
.chat-compose {display:grid;gap:10px}
.chat-compose textarea {min-height:76px;max-height:180px;resize:vertical}
.chat-history-item {width:100%;text-align:left;background:#1a2a40;border:1px solid #30445f;margin:4px 0}
.chat-history-item.active {border-color:#75a5ff;background:#203b68}
@media(max-width:760px) {
  .chat-messages {max-height:55vh}
  .chat-message {max-width:98%}
}
/* END TIGER_CONVERSATION_UI_V1 */
"""

s = s.replace("</style>", css + "\n</style>", 1)

old_nav = '''<button type="button" data-target="new-task-panel">＋ New Chat</button>
            <div class="sidebar-caption">Workspace</div>
            <button type="button" data-target="task-history-panel">▤ Chat History / Tasks</button>'''
new_nav = '''<button type="button" data-target="chat-panel" data-action="new-chat">＋ New Chat</button>
            <div class="sidebar-caption">Workspace</div>
            <button type="button" data-target="chat-history-panel">▤ Chat History</button>
            <button type="button" data-target="new-task-panel">⚡ New Task</button>
            <button type="button" data-target="task-history-panel">▤ Tasks</button>'''
if old_nav not in s:
    raise SystemExit("STOP: Sidebar navigation anchor did not match.")
s = s.replace(old_nav, new_nav, 1)

chat_html = """
          <!-- TIGER_CONVERSATION_UI_V1 -->
          <section class="panel panel-active" id="chat-panel">
            <div class="section-title">
              <h2>TIGER AI Chat</h2>
              <span class="muted">Private workspace conversation</span>
            </div>
            <div id="chat-messages" class="chat-messages" aria-live="polite">
              <div class="empty">Start a new conversation. Your messages are saved to your workspace.</div>
            </div>
            <form id="chat-form" class="chat-compose">
              <label for="chat-input">Message TIGER AI</label>
              <textarea id="chat-input" maxlength="20000" required placeholder="Ask a question or describe what you need..."></textarea>
              <div class="actions"><button type="submit" id="chat-send-btn">Send message</button></div>
            </form>
            <div class="error" id="chat-error" role="alert"></div>
          </section>
          <section class="panel" id="chat-history-panel">
            <div class="section-title">
              <h2>Chat History</h2>
              <button type="button" class="secondary" id="chat-history-refresh">Refresh</button>
            </div>
            <div id="conversation-list" class="task-list">
              <div class="empty">Your saved conversations will appear here.</div>
            </div>
          </section>
          <!-- END TIGER_CONVERSATION_UI_V1 -->
"""
anchor = '          <section class="panel task-form" id="new-task-panel">'
s = s.replace(anchor, chat_html + "\n" + anchor, 1)

js = r"""
    // TIGER_CONVERSATION_UI_V1
    let selectedConversationId = null;
    let conversationBusy = false;

    function showPanel(targetId) {
      const target = $(targetId);
      if (!target || !target.classList.contains("panel")) return;
      document.querySelectorAll(".app-main .panel").forEach(panel => {
        panel.classList.toggle("panel-active", panel === target);
      });
      target.scrollIntoView({behavior:"smooth",block:"start"});
    }

    function renderConversationMessages(messages) {
      const list = $("chat-messages");
      list.replaceChildren();
      if (!messages || !messages.length) {
        addText(list,"div","empty","No messages yet. Write the first message below.");
        return;
      }
      for (const message of messages) {
        const bubble = document.createElement("article");
        bubble.className = "chat-message " + (message.role === "user" ? "user" : "assistant");
        addText(bubble,"div","chat-role",message.role === "user" ? "You" : "TIGER AI");
        addText(bubble,"div","",message.content || "");
        list.appendChild(bubble);
      }
      list.scrollTop = list.scrollHeight;
    }

    async function loadConversations() {
      if (!token) return;
      const result = await api("/conversations?limit=100");
      const items = Array.isArray(result) ? result : (result.items || result.conversations || []);
      const list = $("conversation-list");
      if (!list) return;
      list.replaceChildren();
      if (!items.length) {
        addText(list,"div","empty","No saved conversations yet. Select New Chat to begin.");
        return;
      }
      for (const conversation of items) {
        const id = conversation.conversation_id;
        if (!id) continue;
        const button = document.createElement("button");
        button.type = "button";
        button.className = "chat-history-item" + (id === selectedConversationId ? " active" : "");
        button.textContent = conversation.title || "New chat";
        button.addEventListener("click", async () => {
          try {
            await openConversation(id);
            showPanel("chat-panel");
            document.querySelectorAll(".app-nav button").forEach(item => item.classList.toggle("active", item.dataset.target === "chat-panel"));
            closeSidebar();
          } catch (error) {
            setError("chat-error",error.message);
          }
        });
        list.appendChild(button);
      }
    }

    async function openConversation(id) {
      const conversation = await api("/conversations/" + encodeURIComponent(id));
      selectedConversationId = conversation.conversation_id || id;
      renderConversationMessages(conversation.messages || []);
      setError("chat-error");
      await loadConversations();
      return conversation;
    }

    async function createConversation() {
      const conversation = await api("/conversations", {
        method:"POST",
        body:JSON.stringify({title:"New chat"})
      });
      selectedConversationId = conversation.conversation_id;
      renderConversationMessages([]);
      setError("chat-error");
      await loadConversations();
      showPanel("chat-panel");
      $("chat-input").focus({preventScroll:true});
    }

    $("chat-form").addEventListener("submit", async event => {
      event.preventDefault();
      if (conversationBusy) return;
      const input = $("chat-input");
      const content = input.value.trim();
      if (!content) return;
      const button = $("chat-send-btn");
      conversationBusy = true;
      button.disabled = true;
      setError("chat-error");
      try {
        if (!selectedConversationId) await createConversation();
        const conversationId = selectedConversationId;
        input.value = "";
        const optimistic = [...$("chat-messages").querySelectorAll(".chat-message")];
        const bubble = document.createElement("article");
        bubble.className = "chat-message user";
        addText(bubble,"div","chat-role","You");
        addText(bubble,"div","",content);
        $("chat-messages").appendChild(bubble);
        $("chat-messages").scrollTop = $("chat-messages").scrollHeight;
        try {
          await api("/conversations/" + encodeURIComponent(conversationId) + "/messages", {
            method:"POST",
            body:JSON.stringify({content})
          });
          await openConversation(conversationId);
        } catch (sendError) {
          // The API persists the user message before attempting model inference.
          try { await openConversation(conversationId); } catch (_) {}
          throw sendError;
        }
      } catch (error) {
        setError("chat-error",error.message);
      } finally {
        conversationBusy = false;
        button.disabled = false;
        input.focus({preventScroll:true});
      }
    });

    $("chat-history-refresh").addEventListener("click", async () => {
      try { await loadConversations(); setError("chat-error"); }
      catch (error) { setError("chat-error",error.message); }
    });
    // END TIGER_CONVERSATION_UI_V1
"""

anchor = "    function renderTasks(tasks) {"
s = s.replace(anchor, js + "\n" + anchor, 1)

s = s.replace(
    '        renderArtifacts(artifacts);\n',
    '        renderArtifacts(artifacts);\n        await loadConversations();\n',
    1
)

nav_start = s.index('    // Sidebar navigation: use existing workspace panels and APIs.')
nav_end = s.index('    // Mobile ChatGPT-style slide-out navigation.', nav_start)
new_handler = """
    // Sidebar navigation: show one workspace panel at a time.
    document.querySelectorAll(".app-nav [data-target]").forEach(button => {
      button.addEventListener("click", async () => {
        const targetId = button.dataset.target;
        try {
          if (button.dataset.action === "new-chat") {
            await createConversation();
          } else {
            showPanel(targetId);
            if (targetId === "chat-history-panel") await loadConversations();
            if (targetId === "chat-panel" && selectedConversationId) await openConversation(selectedConversationId);
          }
          document.querySelectorAll(".app-nav button").forEach(item => item.classList.toggle("active", item === button));
          closeSidebar();
          if (targetId === "new-task-panel") $("goal").focus({preventScroll:true});
          if (targetId === "chat-panel") $("chat-input").focus({preventScroll:true});
        } catch (error) {
          setError("chat-error",error.message);
        }
      });
    });

"""
s = s[:nav_start] + new_handler + s[nav_end:]

p.write_text(s)
print("SUCCESS: Chat UI integrated.")
print("Backup:", backup)
print("Next: run the full test suite and dashboard checks.")
