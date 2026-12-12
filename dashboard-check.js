    const $ = (id) => document.getElementById(id);
    let token = sessionStorage.getItem("tiger_ai_access_token") || "";
    let selectedTaskId = null;
    let refreshHandle = null;
    let eventStreamController = null;
    let eventStreamTaskId = null;

    async function api(path, options = {}) {
      const headers = new Headers(options.headers || {});
      if (token) headers.set("Authorization", "Bearer " + token);
      if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
      const response = await fetch(path, {...options, headers});
      const body = response.status === 204 ? null : await response.json().catch(() => null);
      if (!response.ok) {
        const message = body && body.detail ? body.detail : "Request failed (" + response.status + ")";
        throw new Error(message);
      }
      return body;
    }

    function setError(id, message = "") { $(id).textContent = message; }
    function stopTaskEventStream() {
      if (eventStreamController) eventStreamController.abort();
      eventStreamController = null;
      eventStreamTaskId = null;
    }

    function appendTaskEvent(event) {
      const list = $("event-list");
      if ([...list.children].some(item => item.dataset.eventId === String(event.event_id))) return;
      const li = document.createElement("li");
      li.dataset.eventId = String(event.event_id);
      addText(li,"div","event-type",event.event_type);
      addText(li,"div","muted",new Date(event.created_at).toLocaleString());
      list.appendChild(li);
      while (list.children.length > 100) list.firstElementChild.remove();
    }

    async function startTaskEventStream(id, afterEventId) {
      if (eventStreamTaskId === id && eventStreamController) return;
      stopTaskEventStream();
      const controller = new AbortController();
      eventStreamController = controller;
      eventStreamTaskId = id;
      let cursor = Number(afterEventId || 0);
      const wait = ms => new Promise(resolve => setTimeout(resolve,ms));
      while (!controller.signal.aborted && token && selectedTaskId === id) {
        try {
          const response = await fetch("/tasks/" + encodeURIComponent(id) + "/events/stream?after_event_id=" + cursor, {
            headers: {Authorization:"Bearer " + token}, signal:controller.signal
          });
          if (response.status === 401) {
            token = ""; sessionStorage.removeItem("tiger_ai_access_token"); showAuth(); break;
          }
          if (response.status === 404) { stopTaskEventStream(); break; }
          if (!response.ok || !response.body) throw new Error("Live progress stream unavailable (" + response.status + ")");
          const reader = response.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";
          while (!controller.signal.aborted) {
            const chunk = await reader.read();
            if (chunk.done) break;
            buffer += decoder.decode(chunk.value,{stream:true});
            let boundary;
            while ((boundary = buffer.indexOf("\n\n")) >= 0) {
              const block = buffer.slice(0,boundary);
              buffer = buffer.slice(boundary+2);
              let type = "message", data = "", idLine = null;
              for (const line of block.split("\n")) {
                if (line.startsWith("event:")) type = line.slice(6).trim();
                else if (line.startsWith("data:")) data += line.slice(5).trim();
                else if (line.startsWith("id:")) idLine = line.slice(3).trim();
              }
              if (idLine && /^\d+$/.test(idLine)) cursor = Number(idLine);
              if (type === "task_event" && data) appendTaskEvent(JSON.parse(data));
              if (type === "task_state" && data) {
                const state = JSON.parse(data);
                $("detail-status").textContent = state.status.replaceAll("_"," ");
                stopTaskEventStream();
                await loadTaskDetail(id,false);
                return;
              }
            }
          }
          if (!controller.signal.aborted) await wait(1200);
        } catch (error) {
          if (controller.signal.aborted) break;
          setError("workspace-error",error.message);
          await wait(2500);
        }
      }
      if (eventStreamController === controller) {
        eventStreamController = null;
        eventStreamTaskId = null;
      }
    }

    function showWorkspace() {
      $("auth-panel").classList.add("hidden");
      $("workspace").classList.remove("hidden");
      $("app-actions").classList.remove("hidden");
      loadDashboard();
      if (refreshHandle) clearInterval(refreshHandle);
      refreshHandle = setInterval(loadDashboard, 15000);
    }
    function showAuth() {
      stopTaskEventStream();
      $("workspace").classList.add("hidden");
      $("app-actions").classList.add("hidden");
      $("auth-panel").classList.remove("hidden");
      if (refreshHandle) clearInterval(refreshHandle);
    }

    $("auth-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      const mode = event.submitter?.dataset.mode || "login";
      setError("auth-error");
      const button = event.submitter;
      button.disabled = true;
      try {
        const result = await api(mode === "register" ? "/auth/register" : "/auth/login", {
          method: "POST",
          body: JSON.stringify({email: $("email").value.trim(), password: $("password").value})
        });
        token = result.access_token;
        sessionStorage.setItem("tiger_ai_access_token", token);
        $("password").value = "";
        showWorkspace();
      } catch (error) {
        setError("auth-error", error.message);
      } finally { button.disabled = false; }
    });

    $("task-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      setError("task-error");
      const button = $("create-task-btn");
      button.disabled = true;
      try {
        const task = await api("/tasks", {method:"POST", body:JSON.stringify({goal:$("goal").value.trim()})});
        $("goal").value = "";
        selectedTaskId = task.task_id;
        await loadDashboard();
        await loadTaskDetail(task.task_id);
      } catch (error) {
        setError("task-error", error.message);
      } finally { button.disabled = false; }
    });

    function addText(parent, tag, className, value) {
      const node = document.createElement(tag);
      if (className) node.className = className;
      node.textContent = value ?? "";
      parent.appendChild(node);
      return node;
    }

    function renderTasks(tasks) {
      const list = $("task-list");
      list.replaceChildren();
      $("task-count").textContent = tasks.length + (tasks.length === 1 ? " task" : " tasks");
      if (!tasks.length) { addText(list,"div","empty","No tasks yet. Create your first task above."); return; }
      for (const task of tasks) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "task-card" + (task.task_id === selectedTaskId ? " selected" : "");
        button.addEventListener("click", () => { selectedTaskId = task.task_id; loadTaskDetail(task.task_id); renderTasks(tasks); });
        addText(button,"div","task-goal",task.goal);
        const meta = document.createElement("div"); meta.className = "meta";
        addText(meta,"span","status " + task.status,task.status.replaceAll("_"," "));
        addText(meta,"span","",new Date(task.updated_at).toLocaleString());
        button.appendChild(meta); list.appendChild(button);
      }
    }

    function renderApprovals(approvals) {
      const list = $("approval-list");
      list.replaceChildren();
      $("approval-count").textContent = approvals.length + " pending";
      if (!approvals.length) { addText(list,"div","empty","No approval requests waiting."); return; }
      for (const item of approvals) {
        const card = document.createElement("article"); card.className = "approval-card";
        addText(card,"h3","",item.title);
        addText(card,"div","muted",item.tool_name + " · step " + String(item.step_id).slice(0,8));
        addText(card,"p","",JSON.stringify(item.arguments));
        const actions = document.createElement("div"); actions.className = "approval-actions";
        const approve = document.createElement("button"); approve.textContent = "Approve";
        approve.addEventListener("click", () => decideApproval(item.approval_id,true,approve));
        const reject = document.createElement("button"); reject.className = "danger"; reject.textContent = "Reject";
        reject.addEventListener("click", () => decideApproval(item.approval_id,false,reject));
        actions.append(approve,reject); card.appendChild(actions); list.appendChild(card);
      }
    }

    function renderFailures(items) {
      const list = $("failure-list");
      list.replaceChildren();
      $("failure-count").textContent = items.length + (items.length === 1 ? " failure" : " failures");

      if (!items.length) {
        addText(list, "div", "empty", "No recorded failures.");
        return;
      }

      for (const failure of items) {
        const card = document.createElement("article");
        card.className = "approval-card";
        addText(card, "h3", "", failure.stage + " · " + failure.error_type);
        addText(card, "div", "muted", new Date(failure.created_at).toLocaleString());
        addText(card, "p", "", failure.error_message);
        addText(card, "div", "status " + failure.status, failure.status);

        if (failure.task_id) {
          addText(card, "div", "muted", "Task: " + failure.task_id);
        }

        const actions = document.createElement("div");
        actions.className = "approval-actions";
        const select = document.createElement("select");
        for (const status of ["open", "investigating", "resolved", "ignored"]) {
          const option = document.createElement("option");
          option.value = status;
          option.textContent = status;
          option.selected = status === failure.status;
          select.appendChild(option);
        }

        const update = document.createElement("button");
        update.type = "button";
        update.textContent = "Update status";
        update.addEventListener("click", async () => {
          update.disabled = true;
          setError("failure-error");
          try {
            await api("/failures/" + encodeURIComponent(failure.failure_id) + "/status", {
              method: "PATCH",
              body: JSON.stringify({status: select.value})
            });
            await loadFailures();
          } catch (error) {
            setError("failure-error", error.message);
          } finally {
            update.disabled = false;
          }
        });

        actions.append(select, update);
        card.appendChild(actions);
        list.appendChild(card);
      }
    }

    async function loadFailures() {
      if (!token) return;
      const button = $("failure-refresh-btn");
      if (button) button.disabled = true;
      setError("failure-error");
      try {
        const items = await api("/failures?limit=100");
        renderFailures(items);
      } catch (error) {
        setError("failure-error", error.message);
      } finally {
        if (button) button.disabled = false;
      }
    }

    function renderMemory(items) {
      const list = $("memory-list");
      list.replaceChildren();
      $("memory-count").textContent = items.length + (items.length === 1 ? " saved" : " saved");
      if (!items.length) { addText(list,"div","empty","No saved project memory."); return; }
      for (const item of items) {
        const card = document.createElement("article"); card.className = "approval-card";
        addText(card,"h3","",item.key);
        addText(card,"div","muted",item.category + " · expires " + new Date(item.expires_at).toLocaleDateString());
        addText(card,"p","",item.value);
        const remove = document.createElement("button");
        remove.type = "button"; remove.className = "danger secondary"; remove.textContent = "Delete";
        remove.addEventListener("click", async () => {
          remove.disabled = true;
          try { await api("/memory/" + encodeURIComponent(item.memory_id), {method:"DELETE"}); await loadMemory(); }
          catch (error) { setError("memory-error",error.message); }
          finally { remove.disabled = false; }
        });
        card.appendChild(remove); list.appendChild(card);
      }
    }


    function renderArtifacts(items) {
      const list = $("artifact-list");
      list.replaceChildren();
      $("artifact-count").textContent = items.length + (items.length === 1 ? " file" : " files");
      if (!items.length) { addText(list,"div","empty","No uploaded files yet."); return; }
      for (const item of items) {
        const card = document.createElement("article"); card.className = "approval-card";
        addText(card,"h3","",item.filename);
        addText(card,"div","muted",Math.ceil(item.bytes / 1024) + " KiB · " + new Date(item.created_at).toLocaleString());
        const download = document.createElement("button");
        download.type = "button"; download.textContent = "Download";
        download.addEventListener("click", async () => {
          download.disabled = true; setError("artifact-error");
          try {
            const response = await fetch(item.download_url,{headers:{Authorization:"Bearer " + token}});
            if (!response.ok) throw new Error("Download failed (" + response.status + ")");
            const blob = await response.blob();
            const url = URL.createObjectURL(blob);
            const anchor = document.createElement("a");
            anchor.href = url; anchor.download = item.filename;
            document.body.appendChild(anchor); anchor.click(); anchor.remove();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
          } catch (error) { setError("artifact-error",error.message); }
          finally { download.disabled = false; }
        });
        card.appendChild(download); list.appendChild(card);
      }
    }

    async function loadArtifacts() {
      const items = await api("/artifacts?limit=100");
      renderArtifacts(items);
    }

    $("artifact-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      const file = $("artifact-file").files[0];
      if (!file) return;
      const button = $("upload-artifact-btn"); button.disabled = true; setError("artifact-error");
      try {
        await api("/artifacts?filename=" + encodeURIComponent(file.name), {
          method:"POST", headers:{"Content-Type":"application/octet-stream"}, body:file
        });
        $("artifact-file").value = "";
        await loadArtifacts();
      } catch (error) { setError("artifact-error",error.message); }
      finally { button.disabled = false; }
    });

    async function loadMemory() {
      const items = await api("/memory?limit=100");
      renderMemory(items);
    }

    $("memory-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = $("save-memory-btn"); button.disabled = true; setError("memory-error");
      try {
        await api("/memory", {method:"POST", body:JSON.stringify({
          key:$("memory-key").value.trim(),
          value:$("memory-value").value.trim(),
          category:$("memory-category").value,
          retention_days:Number($("memory-retention").value)
        })});
        $("memory-value").value = "";
        await loadMemory();
      } catch (error) { setError("memory-error",error.message); }
      finally { button.disabled = false; }
    });

    $("clear-memory-btn").addEventListener("click", async () => {
      if (!window.confirm("Delete all saved project memory? This cannot be undone.")) return;
      const button = $("clear-memory-btn"); button.disabled = true; setError("memory-error");
      try { await api("/memory", {method:"DELETE"}); await loadMemory(); }
      catch (error) { setError("memory-error",error.message); }
      finally { button.disabled = false; }
    });

    async function decideApproval(id, approved, button) {
      button.disabled = true;
      setError("workspace-error");
      try {
        await api("/approvals/" + encodeURIComponent(id) + "/decision", {
          method:"POST", body:JSON.stringify({approved})
        });
        await loadDashboard();
      } catch (error) {
        setError("workspace-error",error.message);
      } finally { button.disabled = false; }
    }

    async function loadTaskDetail(id, connectStream = true) {
      try {
        const [task, page] = await Promise.all([
          api("/tasks/" + encodeURIComponent(id)),
          api("/tasks/" + encodeURIComponent(id) + "/events?limit=50")
        ]);
        $("detail-status").textContent = task.status.replaceAll("_"," ");
        const detail = $("task-detail"); detail.replaceChildren();
        addText(detail,"div","task-goal",task.goal);
        addText(detail,"div","muted","Task ID: " + task.task_id);
        const actions = $("task-actions"); actions.replaceChildren();
        if (task.status === "queued") {
          const planButton = document.createElement("button");
          planButton.textContent = "Generate plan";
          planButton.addEventListener("click", async () => {
            planButton.disabled = true;
            try { await api("/tasks/" + encodeURIComponent(id) + "/plan", {method:"POST"}); await loadTaskDetail(id); }
            catch (error) { setError("workspace-error",error.message); }
            finally { planButton.disabled = false; }
          });
          actions.appendChild(planButton);
        }
        if (!["succeeded","failed","cancelled"].includes(task.status)) {
          const cancelButton = document.createElement("button");
          cancelButton.className = "danger"; cancelButton.textContent = "Cancel task";
          cancelButton.addEventListener("click", async () => {
            cancelButton.disabled = true;
            try { await api("/tasks/" + encodeURIComponent(id) + "/cancel", {method:"POST"}); await loadDashboard(); }
            catch (error) { setError("workspace-error",error.message); }
            finally { cancelButton.disabled = false; }
          });
          actions.appendChild(cancelButton);
        }
        if (task.status === "failed") {
          const resumeButton = document.createElement("button");
          resumeButton.textContent = "Resume from checkpoint";
          resumeButton.addEventListener("click", async () => {
            resumeButton.disabled = true;
            try { await api("/tasks/" + encodeURIComponent(id) + "/resume", {method:"POST"}); await loadDashboard(); }
            catch (error) { setError("workspace-error",error.message); }
            finally { resumeButton.disabled = false; }
          });
          actions.appendChild(resumeButton);
        }
        const planBox = $("plan-detail"); planBox.replaceChildren();
        try {
          const plan = await api("/tasks/" + encodeURIComponent(id) + "/plan");
          addText(planBox,"h3","", "Plan: " + plan.summary);
          for (const step of plan.steps) {
            const item = document.createElement("div"); item.className = "approval-card";
            addText(item,"div","task-goal",step.title);
            addText(item,"div","muted",step.tool_name || "No tool assigned");
            addText(item,"p","",step.objective);
            planBox.appendChild(item);
          }
        } catch (error) {
          if (task.status === "queued" && !String(error.message).includes("not found")) {
            setError("workspace-error",error.message);
          }
        }
        const events = $("event-list"); events.replaceChildren();
        for (const event of page.events) appendTaskEvent(event);
        if (connectStream) startTaskEventStream(id,page.next_cursor || 0);
      } catch (error) { setError("workspace-error",error.message); }
    }

    async function loadDashboard() {
      if (!token) return;
      try {
        const [tasks, approvals, memories, artifacts] = await Promise.all([
          api("/tasks?limit=100"),
          api("/approvals?pending_only=true&limit=100"),
          api("/memory?limit=100"),
          api("/artifacts?limit=100")
        ]);
        renderTasks(tasks);
        renderApprovals(approvals);
        renderMemory(memories);
        renderArtifacts(artifacts);
        await loadFailures();
        if (selectedTaskId && tasks.some(task => task.task_id === selectedTaskId)) {
          await loadTaskDetail(selectedTaskId);
        } else if (tasks.length) {
          selectedTaskId = tasks[0].task_id;
          renderTasks(tasks);
          await loadTaskDetail(selectedTaskId);
        } else {
          $("detail-status").textContent = "No task selected";
          $("task-detail").textContent = "Create a task to see its progress here.";
          $("event-list").replaceChildren();
        }
        setError("workspace-error");
      } catch (error) {
        setError("workspace-error",error.message);
        if (error.message.includes("revoked") || error.message.includes("Invalid") || error.message.includes("Unauthorized")) {
          token = ""; sessionStorage.removeItem("tiger_ai_access_token"); showAuth();
        }
      }
    }

    $("provider-check-btn").addEventListener("click", async () => {
      const button = $("provider-check-btn");
      const output = $("provider-status");
      button.disabled = true;
      output.textContent = "Checking provider…";
      try {
        const result = await api("/system/providers/status");
        const model = result.model_provider || {};
        const lines = [
          "Provider: " + (model.provider_id || "not configured"),
          "Configured model: " + (model.model_id || "none"),
          "Connectivity: " + (model.connectivity || "not checked"),
          "Configured model listed: " + String(Boolean(model.configured_model_listed)),
          "Available model IDs: " + ((model.available_models || []).join(", ") || "none returned"),
          "Worker enabled: " + String(Boolean(result.worker && result.worker.enabled)),
          "Secrets exposed: " + String(Boolean(result.secrets_exposed))
        ];
        output.textContent = lines.join("\n");
        output.style.whiteSpace = "pre-wrap";
      } catch (error) {
        output.textContent = "Provider check failed: " + error.message;
      } finally { button.disabled = false; }
    });

    $("failure-refresh-btn").addEventListener("click", loadFailures);
    $("refresh-btn").addEventListener("click",loadDashboard);
    $("logout-btn").addEventListener("click",async () => {
      try { if (token) await api("/auth/logout",{method:"POST"}); } catch (_) {}
      stopTaskEventStream(); token = ""; sessionStorage.removeItem("tiger_ai_access_token"); selectedTaskId = null; showAuth();
    });

    if (token) showWorkspace(); else showAuth();
