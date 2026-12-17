// frontend/js/api.js
// Thin fetch wrapper. The player token lives in memory only (never in the URL, never logged).
(function () {
  "use strict";

  var token = null;

  // Random id kept on this phone. It is only used so that one phone can be referred once; it is not personal data.
  var memId = null;
  function deviceId() {
    try {
      var v = localStorage.getItem("ga_device");
      if (v && /^[A-Za-z0-9_-]{16,64}$/.test(v)) { return v; }
      var a = new Uint8Array(24); crypto.getRandomValues(a);
      v = Array.prototype.map.call(a, function (b) { return ("0" + b.toString(16)).slice(-2); }).join("");
      localStorage.setItem("ga_device", v);
      return v;
    } catch (e) {
      if (!memId) { memId = "m" + Math.random().toString(16).slice(2) + Date.now().toString(16) + "0000000000"; memId = memId.slice(0, 40); }
      return memId;
    }
  }
  var onUnauthorized = null;

  function ApiError(status, code, detail) {
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
    this.message = code;
  }
  ApiError.prototype = Object.create(Error.prototype);

  function parseError(status, body) {
    var d = body && body.detail;
    if (typeof d === "string") { return new ApiError(status, d, d); }
    if (d && typeof d === "object" && !Array.isArray(d)) { return new ApiError(status, d.code || "error", d); }
    if (Array.isArray(d)) { return new ApiError(status, "validation_error", d); }   // FastAPI 422
    return new ApiError(status, status === 429 ? "rate_limited" : "error", null);
  }

  async function request(method, path, body, opts) {
    opts = opts || {};
    var headers = { "Accept": "application/json" };
    if (token) { headers["Authorization"] = "Bearer " + token; }
    var init = { method: method, headers: headers, cache: "no-store" };
    if (body !== undefined && body !== null) {
      if (body instanceof FormData) { init.body = body; }
      else { headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }
    }
    var res;
    try {
      res = await fetch(path, init);
    } catch (e) {
      throw new ApiError(0, "network", null);
    }
    if (res.status === 401 && !opts.noRetry && onUnauthorized && token) {
      var ok = false;
      try { ok = await onUnauthorized(); } catch (e) { ok = false; }
      if (ok) { return request(method, path, body, { noRetry: true }); }
    }
    var data = null;
    var text = await res.text();
    if (text) { try { data = JSON.parse(text); } catch (e) { data = null; } }
    if (!res.ok) { throw parseError(res.status, data); }
    return data;
  }

  window.API = {
    ApiError: ApiError,
    setToken: function (t) { token = t; },
    hasToken: function () { return !!token; },
    onUnauthorized: function (fn) { onUnauthorized = fn; },
    get: function (p) { return request("GET", p); },
    post: function (p, b) { return request("POST", p, b === undefined ? {} : b); },
    put: function (p, b) { return request("PUT", p, b); },
    login: function (initData) { return request("POST", "/api/v1/auth/telegram", { init_data: initData, device_id: deviceId() }, { noRetry: true }); },
    getToken: function () { return token; }
  };
})();
