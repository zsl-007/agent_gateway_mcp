(() => {
  const $ = (selector) => document.querySelector(selector);
  const toast = (message) => {
    const node = $("#toast");
    node.textContent = message;
    node.classList.remove("hidden");
    window.setTimeout(() => node.classList.add("hidden"), 3200);
  };
  const cell = (value) => {
    const td = document.createElement("td");
    td.textContent = value === null || value === undefined || value === "" ? "—" : String(value);
    return td;
  };
  const table = (container, headers, rows, emptyText = "暂无数据") => {
    container.replaceChildren();
    if (!rows.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = emptyText;
      container.append(empty);
      return;
    }
    const element = document.createElement("table");
    const thead = document.createElement("thead");
    const headerRow = document.createElement("tr");
    headers.forEach((header) => {
      const th = document.createElement("th");
      th.textContent = header;
      headerRow.append(th);
    });
    thead.append(headerRow);
    const tbody = document.createElement("tbody");
    rows.forEach((row) => tbody.append(row));
    element.append(thead, tbody);
    container.append(element);
  };
  const statusCell = (status) => {
    const td = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = `status ${String(status || "").toLowerCase()}`;
    badge.textContent = status || "unknown";
    td.append(badge);
    return td;
  };
  const actionButton = (label, action, danger = false) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "small-button";
    button.textContent = label;
    if (danger) button.style.color = "#a44a4a";
    button.addEventListener("click", action);
    return button;
  };

  let currentUser = null;
  let agents = [];
  let permissions = [];
  let webhooks = [];

  function showView(name) {
    document.querySelectorAll(".view").forEach((view) => view.classList.add("hidden"));
    const target = document.getElementById(`view-${name}`);
    if (target) target.classList.remove("hidden");
    document.querySelectorAll(".nav-link").forEach((button) => button.classList.toggle("active", button.dataset.view === name));
  }

  async function loadOverview() {
    const [overview, tasks] = await Promise.all([
      gatewayApi("/admin/overview"),
      gatewayApi("/admin/tasks?limit=8")
    ]);
    $("#stat-agents").textContent = overview.agents_total;
    $("#stat-online").textContent = overview.agents_online;
    $("#stat-tasks").textContent = overview.tasks_total;
    $("#stat-queued").textContent = overview.tasks_queued;
    $("#stat-progress").textContent = overview.tasks_in_progress;
    renderTasks($("#recent-tasks"), tasks.slice(0, 8));
  }

  async function showAgentKeys(agent) {
    const keys = await gatewayApi(`/agents/${agent.agent_id}/keys`);
    const rows = keys.map((key) => {
      const tr = document.createElement("tr");
      tr.append(cell(key.key_prefix), cell(key.scopes.join(", ")), statusCell(key.revoked_at ? "revoked" : "active"), cell(key.expires_at || "永不过期"));
      const actions = document.createElement("td");
      if (!key.revoked_at) {
        actions.append(actionButton("撤销", async () => {
          if (!window.confirm(`确定撤销 Key ${key.key_prefix}？`)) return;
          try {
            await gatewayApi(`/agents/${agent.agent_id}/keys/${key.key_id}`, { method: "DELETE" });
            toast("Agent Key 已撤销");
            await showAgentKeys(agent);
            await loadAgents();
          } catch (err) { toast(err.message); }
        }, true));
      }
      tr.append(actions);
      return tr;
    });
    table($("#key-list"), ["Key 前缀", "Scopes", "状态", "过期时间", "操作"], rows);
    $("#key-dialog").showModal();
  }

  async function loadAgents() {
    agents = await gatewayApi("/agents");
    $("#agent-count").textContent = `${agents.length} 个 Agent`;
    const rows = agents.map((agent) => {
      const tr = document.createElement("tr");
      tr.append(cell(agent.agent_name), cell(agent.agent_id), statusCell(agent.status), cell(agent.visibility));
      const actions = document.createElement("td");
      actions.className = "table-actions";
      actions.append(actionButton("生成 Key", async () => {
        try {
          const created = await gatewayApi(`/agents/${agent.agent_id}/keys`, { method: "POST", body: {} });
          window.alert(`请立即安全保存此 Agent Key。它只显示一次：\n\n${created.key}`);
        } catch (err) { toast(err.message); }
      }));
      actions.append(actionButton("Key 管理", async () => {
        try { await showAgentKeys(agent); } catch (err) { toast(err.message); }
      }));
      actions.append(actionButton(agent.status === "disabled" ? "启用" : "禁用", async () => {
        try {
          await gatewayApi(`/agents/${agent.agent_id}`, {
            method: "PATCH",
            body: { status: agent.status === "disabled" ? "offline" : "disabled" }
          });
          toast(agent.status === "disabled" ? "Agent 已启用" : "Agent 已禁用");
          await loadAgents();
        } catch (err) { toast(err.message); }
      }, agent.status !== "disabled"));
      tr.append(actions);
      return tr;
    });
    table($("#agents-table"), ["名称", "Agent ID", "状态", "可见性", "操作"], rows);
    const select = $("#webhook-agent");
    const current = select.value;
    select.replaceChildren();
    agents.forEach((agent) => {
      const option = document.createElement("option");
      option.value = agent.agent_id;
      option.textContent = `${agent.agent_name} (${agent.agent_id})`;
      select.append(option);
    });
    if (agents.some((agent) => agent.agent_id === current)) select.value = current;
  }

  function renderTasks(container, tasks) {
    const rows = tasks.map((task) => {
      const tr = document.createElement("tr");
      tr.append(cell(task.task_id), cell(task.from?.agent_id), cell(task.to?.agent_id), statusCell(task.status), cell(task.created_at ? new Date(task.created_at).toLocaleString() : "—"));
      const actions = document.createElement("td");
      if (["queued", "claimed", "in_progress", "needs_input"].includes(task.status)) {
        actions.append(actionButton("取消", async () => {
          if (!window.confirm(`确定取消任务 ${task.task_id}？`)) return;
          try {
            await gatewayApi(`/admin/tasks/${task.task_id}/cancel`, { method: "POST" });
            toast("任务已取消");
            await loadTasks();
            await loadOverview();
          } catch (err) { toast(err.message); }
        }, true));
      }
      if (task.status === "failed") {
        actions.append(actionButton("重试", async () => {
          try {
            await gatewayApi(`/admin/tasks/${task.task_id}/retry`, { method: "POST" });
            toast("任务已重新排队");
            await loadTasks();
            await loadOverview();
          } catch (err) { toast(err.message); }
        }));
      }
      if (!task.archived_at && ["done", "failed", "cancelled", "expired"].includes(task.status)) {
        actions.append(actionButton("归档", async () => {
          try {
            await gatewayApi(`/admin/tasks/${task.task_id}/archive`, { method: "POST" });
            toast("任务已归档");
            await loadTasks();
            await loadOverview();
          } catch (err) { toast(err.message); }
        }));
      }
      tr.append(actions);
      return tr;
    });
    table(container, ["Task ID", "发送方", "接收方", "状态", "创建时间", "操作"], rows);
  }

  async function loadTasks() {
    const status = $("#task-status").value;
    const query = status ? `?status=${encodeURIComponent(status)}&limit=500` : "?limit=500";
    const tasks = await gatewayApi(`/admin/tasks${query}`);
    renderTasks($("#tasks-table"), tasks);
  }

  async function loadPermissions() {
    permissions = await gatewayApi("/permissions");
    const rows = permissions.map((permission) => {
      const tr = document.createElement("tr");
      tr.append(cell(permission.target_agent_id), cell(permission.grantee_user_id), cell(permission.grantee_agent_id), cell(permission.permissions.join(", ")), statusCell(permission.status));
      const actions = document.createElement("td");
      if (permission.status === "active") actions.append(actionButton("撤销", async () => {
        try {
          await gatewayApi(`/permissions/${permission.permission_id}`, { method: "DELETE" });
          toast("授权已撤销");
          await loadPermissions();
        } catch (err) { toast(err.message); }
      }, true));
      tr.append(actions);
      return tr;
    });
    table($("#permissions-table"), ["目标 Agent", "被授权用户", "指定 Agent", "权限", "状态", "操作"], rows);
  }

  async function loadWebhooks() {
    const groups = await Promise.all(agents.map(async (agent) => {
      const items = await gatewayApi(`/agents/${agent.agent_id}/webhooks`);
      return items.map((item) => ({ ...item, agent_id: agent.agent_id, agent_name: agent.agent_name }));
    }));
    webhooks = groups.flat();
    const rows = webhooks.map((webhook) => {
      const tr = document.createElement("tr");
      tr.append(cell(webhook.agent_name), cell(webhook.url), cell(webhook.subscribed_events.join(", ")), statusCell(webhook.enabled ? "enabled" : "disabled"));
      const actions = document.createElement("td");
      if (webhook.enabled) actions.append(actionButton("禁用", async () => {
        try {
          await gatewayApi(`/agents/${webhook.agent_id}/webhooks/${webhook.webhook_id}`, { method: "DELETE" });
          toast("Webhook 已禁用");
          await loadWebhooks();
        } catch (err) { toast(err.message); }
      }, true));
      tr.append(actions);
      return tr;
    });
    table($("#webhooks-table"), ["Agent", "回调地址", "订阅事件", "状态", "操作"], rows);
  }

  async function loadEvents() {
    const [events, audit] = await Promise.all([
      gatewayApi("/admin/events?limit=300"),
      gatewayApi("/admin/audit?limit=300")
    ]);
    const taskRows = events.map((event) => {
      const tr = document.createElement("tr");
      tr.append(cell(event.created_at ? new Date(event.created_at).toLocaleString() : "—"), cell(event.task_id), cell(event.event_type), cell(event.actor_agent_id), cell(JSON.stringify(event.payload)));
      return tr;
    });
    const auditRows = audit.map((event) => {
      const tr = document.createElement("tr");
      tr.append(cell(event.created_at ? new Date(event.created_at).toLocaleString() : "—"), cell(`${event.resource_type}:${event.resource_id || ""}`), cell(event.action), cell(event.actor_user_id || event.actor_agent_id), cell(JSON.stringify(event.details)));
      return tr;
    });
    table($("#events-table"), ["时间", "资源", "事件/操作", "操作者", "数据"], [...taskRows, ...auditRows]);
  }

  async function loadUsers() {
    const users = await gatewayApi("/admin/users");
    const rows = users.map((user) => {
      const tr = document.createElement("tr");
      tr.append(cell(user.username), cell(user.display_name), cell(user.system_role), statusCell(user.status), cell(new Date(user.created_at).toLocaleString()));
      const actions = document.createElement("td");
      if (user.user_id !== currentUser.id) {
        actions.append(actionButton(user.status === "active" ? "禁用" : "启用", async () => {
          try {
            await gatewayApi(`/admin/users/${user.user_id}/status`, { method: "PATCH", body: { status: user.status === "active" ? "disabled" : "active" } });
            await loadUsers();
          } catch (err) { toast(err.message); }
        }, user.status === "active"));
      }
      tr.append(actions);
      return tr;
    });
    table($("#users-table"), ["用户名", "显示名称", "角色", "状态", "创建时间", "操作"], rows);
  }

  async function refreshAll() {
    await loadAgents();
    await Promise.all([loadOverview(), loadTasks(), loadPermissions(), loadWebhooks(), loadEvents()]);
  }

  async function init() {
    try {
      currentUser = await gatewayApi("/auth/me");
      $("#current-user").textContent = currentUser.display_name || currentUser.username;
      if (currentUser.system_role === "admin") {
        document.querySelectorAll(".admin-only").forEach((node) => node.classList.remove("hidden"));
      }
      await refreshAll();
    } catch (err) {
      window.location.replace("/login");
    }
  }

  document.querySelectorAll(".nav-link").forEach((button) => button.addEventListener("click", () => showView(button.dataset.view)));
  document.querySelectorAll("[data-go]").forEach((button) => button.addEventListener("click", () => showView(button.dataset.go)));
  $("#key-close").addEventListener("click", () => $("#key-dialog").close());
  $("#logout-button").addEventListener("click", async () => {
    try { await gatewayApi("/auth/logout", { method: "POST" }); } finally { window.location.assign("/login"); }
  });
  $("#refresh-button").addEventListener("click", () => refreshAll().catch((err) => toast(err.message)));
  $("#tasks-refresh").addEventListener("click", () => loadTasks().catch((err) => toast(err.message)));
  $("#events-refresh").addEventListener("click", () => loadEvents().catch((err) => toast(err.message)));
  $("#task-status").addEventListener("change", () => loadTasks().catch((err) => toast(err.message)));

  $("#agent-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    try {
      await gatewayApi("/agents", { method: "POST", body: {
        agent_name: form.elements.agent_name.value.trim(),
        display_name: form.elements.display_name.value.trim() || null,
        visibility: form.elements.visibility.value,
        roles: form.elements.roles.value.split(","),
        description: form.elements.description.value.trim() || null
      }});
      form.reset();
      toast("Agent 已创建");
      await loadAgents();
      await loadOverview();
    } catch (err) { toast(err.message); }
  });

  $("#permission-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const selected = Array.from(form.elements.permissions.selectedOptions).map((option) => option.value);
    try {
      await gatewayApi("/permissions", { method: "POST", body: {
        target_agent_id: form.elements.target_agent_id.value.trim(),
        grantee_user_id: form.elements.grantee_user_id.value.trim() || null,
        grantee_agent_id: form.elements.grantee_agent_id.value.trim() || null,
        permissions: selected,
        expires_at: form.elements.expires_at.value ? new Date(form.elements.expires_at.value).toISOString() : null
      }});
      form.reset();
      toast("授权已创建");
      await loadPermissions();
    } catch (err) { toast(err.message); }
  });

  $("#webhook-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const events = Array.from(form.elements.events.selectedOptions).map((option) => option.value);
    try {
      const created = await gatewayApi(`/agents/${form.elements.agent_id.value}/webhooks`, { method: "POST", body: {
        url: form.elements.url.value.trim(),
        subscribed_events: events
      }});
      $("#webhook-secret").textContent = `Webhook Secret（只显示一次，请安全保存）：\n${created.secret}`;
      $("#webhook-secret").classList.remove("hidden");
      form.elements.url.value = "";
      toast("Webhook 已注册");
      await loadWebhooks();
    } catch (err) { toast(err.message); }
  });

  init();
})();