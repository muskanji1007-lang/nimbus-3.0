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
const { forwardPostToBackend } = proxyModule.exports;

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
