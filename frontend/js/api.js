/**
 * Thin fetch wrapper for the product advisor API.
 * Uses same-origin relative paths when served from FastAPI /ui.
 */
(function (global) {
  const API_BASE = "";

  class ApiError extends Error {
    constructor(message, status, detail) {
      super(message);
      this.name = "ApiError";
      this.status = status;
      this.detail = detail;
    }
  }

  async function parseBody(res) {
    const text = await res.text();
    if (!text) return null;
    try {
      return JSON.parse(text);
    } catch {
      return text;
    }
  }

  function formatDetail(detail) {
    if (detail == null) return "";
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((item) => (typeof item === "object" ? item.msg || JSON.stringify(item) : String(item)))
        .join("; ");
    }
    if (typeof detail === "object") {
      if (detail.detail) return formatDetail(detail.detail);
      return JSON.stringify(detail);
    }
    return String(detail);
  }

  async function request(path, options = {}) {
    const url = `${API_BASE}${path}`;
    let res;
    try {
      res = await fetch(url, options);
    } catch (err) {
      throw new ApiError(err.message || "网络请求失败", 0, null);
    }

    const body = await parseBody(res);
    if (!res.ok) {
      const detail = body && typeof body === "object" ? body.detail ?? body : body;
      const message =
        res.status === 409
          ? "请求冲突：相同 request_id 仍在处理中"
          : formatDetail(detail) || `请求失败 (${res.status})`;
      throw new ApiError(message, res.status, detail);
    }
    return body;
  }

  const api = {
    ApiError,

    health() {
      return request("/health");
    },

    chat({ user_id, session_id, message, request_id }) {
      const payload = { user_id, message };
      if (session_id) payload.session_id = session_id;
      if (request_id) payload.request_id = request_id;
      return request("/api/v1/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    },

    history(sessionId, userId, limit = 50) {
      const q = new URLSearchParams({
        user_id: userId,
        limit: String(limit),
      });
      return request(`/api/v1/chat/${encodeURIComponent(sessionId)}/history?${q}`);
    },

    products({ keyword = "", limit = 50 } = {}) {
      const q = new URLSearchParams({ limit: String(limit) });
      if (keyword) q.set("keyword", keyword);
      return request(`/api/v1/products?${q}`);
    },

    async ingest(file) {
      const form = new FormData();
      form.append("file", file);
      return request("/api/v1/admin/knowledge/ingest", {
        method: "POST",
        body: form,
      });
    },
  };

  global.AdvisorAPI = api;
})(window);
