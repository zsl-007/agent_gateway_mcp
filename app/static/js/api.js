(() => {
  async function api(path, options = {}) {
    const headers = new Headers(options.headers || {});
    let body = options.body;
    if (body !== undefined && body !== null && typeof body !== "string") {
      headers.set("Content-Type", "application/json");
      body = JSON.stringify(body);
    }
    const response = await fetch(path.startsWith("/api/") ? path : `/api/v1${path}`, {
      ...options,
      body,
      headers,
      credentials: "same-origin"
    });
    const raw = await response.text();
    let data = null;
    if (raw) {
      try { data = JSON.parse(raw); } catch { data = raw; }
    }
    if (!response.ok) {
      const detail = data && typeof data === "object" ? (data.detail || data.error?.message) : data;
      throw new Error(detail || `HTTP ${response.status}`);
    }
    return data;
  }
  window.gatewayApi = api;
})();