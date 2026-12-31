import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const require = createRequire(import.meta.url);
const typescript = require("typescript");
const Module = require("node:module");
const proxyPath = fileURLToPath(new URL("./backendProxy.ts", import.meta.url));
const proxySource = readFileSync(proxyPath, "utf8");
const compiledProxy = typescript.transpileModule(proxySource, {
  compilerOptions: {
    module: typescript.ModuleKind.CommonJS,
    target: typescript.ScriptTarget.ES2022,
  },
}).outputText;
// CommonJS resolution supports Next's `next/server` subpath in this isolated test.
const proxyModule = new Module(proxyPath);
proxyModule.filename = proxyPath;
proxyModule.paths = Module._nodeModulePaths(dirname(proxyPath));
proxyModule._compile(compiledProxy, proxyPath);
const { forwardGetToBackend, forwardPostToBackend } = proxyModule.exports;

const sensitiveValues = [
  "sentinel.student@akgec.ac.in",
  "654321",
  "sentinel-session-id",
  "sentinel-access-token",
  "sentinel-api-key",
  "sentinel-database-url",
  "sentinel-provider-response",
];

function captureProxyLogs(t: { after(callback: () => void): void }) {
  const logs: string[] = [];
  const originalInfo = console.info;
  const originalError = console.error;
  console.info = (message?: unknown) => logs.push(String(message));
  console.error = (message?: unknown) => logs.push(String(message));
  t.after(() => {
    console.info = originalInfo;
    console.error = originalError;
  });
  return logs;
}

function createRequest() {
  return new Request("https://nimbus-30.vercel.app/api/email-verifications", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Request-ID": "client-supplied-id",
    },
    body: JSON.stringify({
      email: sensitiveValues[0],
      otp: sensitiveValues[1],
      verification_session_id: sensitiveValues[2],
      token: sensitiveValues[3],
      api_key: sensitiveValues[4],
      database_url: sensitiveValues[5],
      provider_response: sensitiveValues[6],
    }),
  });
}

test("generates and propagates unique request IDs without logging request data", async (t) => {
  const logs = captureProxyLogs(t);
  const originalFetch = globalThis.fetch;
  const forwardedHeaders: Headers[] = [];
  globalThis.fetch = async (_input, init) => {
    forwardedHeaders.push(new Headers(init?.headers));
    return new Response(JSON.stringify({ detail: "accepted" }), {
      status: 202,
      headers: { "Content-Type": "application/json" },
    });
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const firstResponse = await forwardPostToBackend(
    "/api/email-verifications/",
    createRequest()
  );
  const secondResponse = await forwardPostToBackend(
    "/api/email-verifications/",
    createRequest()
  );

  assert.equal(firstResponse.status, 202);
  assert.deepEqual(await firstResponse.json(), { detail: "accepted" });
  assert.equal(secondResponse.status, 202);
  assert.equal(forwardedHeaders.length, 2);

  const requestIds = forwardedHeaders.map((headers) =>
    headers.get("X-Request-ID")
  );
  assert.ok(requestIds[0]);
  assert.match(requestIds[0]!, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  assert.notEqual(requestIds[0], requestIds[1]);
  assert.notEqual(requestIds[0], "client-supplied-id");
  assert.equal(firstResponse.headers.has("X-Request-ID"), false);

  const events = logs.map((entry) => JSON.parse(entry));
  assert.ok(events.some((entry) => entry.event === "proxy.request_received"));
  assert.ok(
    events.some((entry) => entry.event === "proxy.backend_fetch_started")
  );
  assert.ok(
    events.some(
      (entry) =>
        entry.event === "proxy.backend_fetch_completed" &&
        entry.upstream_status === 202 &&
        typeof entry.elapsed_ms === "number"
    )
  );
  assert.ok(
    events.every((entry) => requestIds.includes(entry.request_id))
  );

  const output = logs.join("\n");
  for (const value of sensitiveValues) {
    assert.equal(output.includes(value), false);
  }
});

test("forwards upstream error statuses and logs no error body", async (t) => {
  const logs = captureProxyLogs(t);
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () =>
    new Response(
      JSON.stringify({ detail: sensitiveValues[6] }),
      { status: 502, headers: { "Content-Type": "application/json" } }
    );
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const response = await forwardPostToBackend(
    "/api/email-verifications/",
    createRequest()
  );

  assert.equal(response.status, 502);
  assert.deepEqual(await response.json(), { detail: sensitiveValues[6] });
  assert.equal(logs.some((entry) => entry.includes(sensitiveValues[6])), false);
});

test("logs a safe timeout category and preserves the proxy 503 response", async (t) => {
  const logs = captureProxyLogs(t);
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => {
    throw new DOMException(sensitiveValues[5], "TimeoutError");
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const response = await forwardPostToBackend(
    "/api/email-verifications/",
    createRequest()
  );

  assert.equal(response.status, 503);
  const events = logs.map((entry) => JSON.parse(entry));
  assert.ok(
    events.some(
      (entry) =>
        entry.event === "proxy.backend_fetch_failed" &&
        entry.error_category === "timeout" &&
        typeof entry.elapsed_ms === "number"
    )
  );
  const output = logs.join("\n");
  for (const value of sensitiveValues) {
    assert.equal(output.includes(value), false);
  }
});

test("forwardGetToBackend forwards server token and HttpOnly cookie without logging secrets", async (t) => {
  const logs = captureProxyLogs(t);
  const originalFetch = globalThis.fetch;
  const originalServerToken = process.env.REGISTRATION_ACCESS_SERVER_TOKEN;
  process.env.REGISTRATION_ACCESS_SERVER_TOKEN = "sentinel-server-secret";
  let capturedMethod: string | undefined;
  let capturedHeaders: Headers | null = null;
  globalThis.fetch = async (_input, init) => {
    capturedMethod = init?.method;
    capturedHeaders = new Headers(init?.headers);
    return new Response(
      JSON.stringify({
        registration_id: "11111111-1111-4111-8111-111111111111",
        status: "awaiting_payment",
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
    if (originalServerToken === undefined) {
      delete process.env.REGISTRATION_ACCESS_SERVER_TOKEN;
    } else {
      process.env.REGISTRATION_ACCESS_SERVER_TOKEN = originalServerToken;
    }
  });

  const request = new Request(
    "https://nimbus-30.vercel.app/api/registration-access/status",
    {
      method: "GET",
      headers: {
        cookie: "nimbus_registration_access=sentinel-access-token",
      },
    }
  );
  const response = await forwardGetToBackend(
    "/api/registration-access/status/",
    request,
    { includeServerToken: true, forwardAccessCookie: true }
  );

  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), {
    registration_id: "11111111-1111-4111-8111-111111111111",
    status: "awaiting_payment",
  });
  assert.equal(capturedMethod, "GET");
  assert.equal(
    capturedHeaders!.get("X-Registration-Access-Token"),
    "sentinel-server-secret"
  );
  assert.equal(
    capturedHeaders!.get("Authorization"),
    "Bearer sentinel-access-token"
  );
  const output = logs.join("\n");
  assert.equal(output.includes("sentinel-server-secret"), false);
  assert.equal(output.includes("sentinel-access-token"), false);
});

test("forwardGetToBackend rejects missing access cookie with 401 without fetching", async (t) => {
  const originalFetch = globalThis.fetch;
  const originalServerToken = process.env.REGISTRATION_ACCESS_SERVER_TOKEN;
  process.env.REGISTRATION_ACCESS_SERVER_TOKEN = "sentinel-server-secret";
  let fetched = false;
  globalThis.fetch = async () => {
    fetched = true;
    return new Response("{}", { status: 200 });
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
    if (originalServerToken === undefined) {
      delete process.env.REGISTRATION_ACCESS_SERVER_TOKEN;
    } else {
      process.env.REGISTRATION_ACCESS_SERVER_TOKEN = originalServerToken;
    }
  });

  const response = await forwardGetToBackend(
    "/api/registration-access/status/",
    new Request("https://nimbus-30.vercel.app/api/registration-access/status"),
    { includeServerToken: true, forwardAccessCookie: true }
  );

  assert.equal(response.status, 401);
  assert.equal(fetched, false);
});

test("forwardGetToBackend passes through decoy 401 and fails closed on missing server token", async (t) => {
  const originalFetch = globalThis.fetch;
  const originalServerToken = process.env.REGISTRATION_ACCESS_SERVER_TOKEN;
  delete process.env.REGISTRATION_ACCESS_SERVER_TOKEN;
  t.after(() => {
    globalThis.fetch = originalFetch;
    if (originalServerToken === undefined) {
      delete process.env.REGISTRATION_ACCESS_SERVER_TOKEN;
    } else {
      process.env.REGISTRATION_ACCESS_SERVER_TOKEN = originalServerToken;
    }
  });

  const missingSecretResp = await forwardGetToBackend(
    "/api/registration-access/status/",
    new Request("https://nimbus-30.vercel.app/api/registration-access/status", {
      headers: { cookie: "nimbus_registration_access=sentinel-decoy-token" },
    }),
    { includeServerToken: true, forwardAccessCookie: true }
  );
  assert.equal(missingSecretResp.status, 500);

  process.env.REGISTRATION_ACCESS_SERVER_TOKEN = "sentinel-server-secret";
  globalThis.fetch = async () =>
    new Response(
      JSON.stringify({ detail: "Valid registration access token is required." }),
      { status: 401, headers: { "Content-Type": "application/json" } }
    );
  const decoyResp = await forwardGetToBackend(
    "/api/registration-access/status/",
    new Request("https://nimbus-30.vercel.app/api/registration-access/status", {
      headers: { cookie: "nimbus_registration_access=sentinel-decoy-token" },
    }),
    { includeServerToken: true, forwardAccessCookie: true }
  );
  assert.equal(decoyResp.status, 401);
  assert.deepEqual(await decoyResp.json(), {
    detail: "Valid registration access token is required.",
  });
});

test("forwardPostToBackend strips registration_access_token into an HttpOnly cookie", async (t) => {
  const originalFetch = globalThis.fetch;
  const originalServerToken = process.env.REGISTRATION_ACCESS_SERVER_TOKEN;
  process.env.REGISTRATION_ACCESS_SERVER_TOKEN = "sentinel-server-secret";
  globalThis.fetch = async () =>
    new Response(
      JSON.stringify({
        detail: "Registration access request processed.",
        registration_access_token: "sentinel-raw-grant-token",
        expires_at: "2030-01-01T00:00:00Z",
        scope: "registration_payment",
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  t.after(() => {
    globalThis.fetch = originalFetch;
    if (originalServerToken === undefined) {
      delete process.env.REGISTRATION_ACCESS_SERVER_TOKEN;
    } else {
      process.env.REGISTRATION_ACCESS_SERVER_TOKEN = originalServerToken;
    }
  });

  const response = await forwardPostToBackend(
    "/api/registration-access/",
    new Request("https://nimbus-30.vercel.app/api/registration-access", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ verification_session_id: "sess-1" }),
    }),
    { includeServerToken: true, setAccessCookieFromResponse: true }
  );

  assert.equal(response.status, 200);
  const body = await response.json();
  assert.equal("registration_access_token" in body, false);
  assert.equal(body.scope, "registration_payment");
  const setCookie = response.headers.get("set-cookie") ?? "";
  assert.match(setCookie, /nimbus_registration_access=sentinel-raw-grant-token/);
  assert.match(setCookie, /HttpOnly/i);
  assert.match(setCookie, /Path=\/api/i);
  assert.match(setCookie, /SameSite=lax/i);
});
