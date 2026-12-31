import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const require = createRequire(import.meta.url);
const typescript = require("typescript");
const Module = require("node:module");

const routePath = fileURLToPath(new URL("./route.ts", import.meta.url));
const routeDir = dirname(routePath);
const proxyPath = resolve(routeDir, "../../../../lib/server/backendProxy.ts");

function compileTsModule(filePath: string, customRequire?: (id: string) => unknown) {
  const source = readFileSync(filePath, "utf8");
  const compiled = typescript.transpileModule(source, {
    compilerOptions: {
      module: typescript.ModuleKind.CommonJS,
      target: typescript.ScriptTarget.ES2022,
    },
  }).outputText;
  const mod = new Module(filePath);
  mod.filename = filePath;
  mod.paths = Module._nodeModulePaths(dirname(filePath));
  if (customRequire) {
    const origLoad = Module._load;
    Module._load = function (request: string, parent: unknown, isMain: boolean) {
      if (parent === mod && request === "@/lib/server/backendProxy") {
        return customRequire(request);
      }
      return origLoad.call(this, request, parent, isMain);
    };
    try {
      mod._compile(compiled, filePath);
    } finally {
      Module._load = origLoad;
    }
  } else {
    mod._compile(compiled, filePath);
  }
  return mod.exports;
}

const proxyExports = compileTsModule(proxyPath);
const routeExports = compileTsModule(routePath, () => proxyExports);
const { POST, maxDuration } = routeExports;

const TEST_CRON_SECRET = "sentinel-scheduler-cron-secret-value";
const TEST_BACKEND_TOKEN = "sentinel-backend-cron-token-value";
const TEST_BACKEND_URL = "https://backend-test.example.vercel.app";

function withEnv(
  vars: Record<string, string | undefined>,
  t: { after(cb: () => void): void }
) {
  const saved: Record<string, string | undefined> = {};
  for (const [key, value] of Object.entries(vars)) {
    saved[key] = process.env[key];
    if (value === undefined) {
      delete process.env[key];
    } else {
      process.env[key] = value;
    }
  }
  t.after(() => {
    for (const [key, value] of Object.entries(saved)) {
      if (value === undefined) {
        delete process.env[key];
      } else {
        process.env[key] = value;
      }
    }
  });
}

function captureLogs(t: { after(cb: () => void): void }) {
  const logs: string[] = [];
  const originalInfo = console.info;
  const originalError = console.error;
  console.info = (msg?: unknown) => logs.push(String(msg));
  console.error = (msg?: unknown) => logs.push(String(msg));
  t.after(() => {
    console.info = originalInfo;
    console.error = originalError;
  });
  return logs;
}

function makeRequest(authHeader?: string) {
  const headers: Record<string, string> = {};
  if (authHeader !== undefined) {
    headers["Authorization"] = authHeader;
  }
  return new Request(
    "https://nimbus-30.vercel.app/api/internal/process-confirmation-emails",
    {
      method: "POST",
      headers,
    }
  );
}

test("exports maxDuration of 60 seconds", () => {
  assert.equal(maxDuration, 60);
});

test("fails closed with 503 when CRON_SECRET is missing", async (t) => {
  withEnv(
    {
      CRON_SECRET: undefined,
      CONFIRMATION_EMAIL_CRON_TOKEN: TEST_BACKEND_TOKEN,
      BACKEND_API_URL: TEST_BACKEND_URL,
    },
    t
  );
  let called = false;
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => {
    called = true;
    throw new Error("should not call fetch");
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const response = await POST(makeRequest(`Bearer ${TEST_CRON_SECRET}`));
  assert.equal(response.status, 503);
  assert.equal(called, false);
});

test("fails closed with 503 when CONFIRMATION_EMAIL_CRON_TOKEN is missing", async (t) => {
  withEnv(
    {
      CRON_SECRET: TEST_CRON_SECRET,
      CONFIRMATION_EMAIL_CRON_TOKEN: "",
      BACKEND_API_URL: TEST_BACKEND_URL,
    },
    t
  );
  let called = false;
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => {
    called = true;
    throw new Error("should not call fetch");
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const response = await POST(makeRequest(`Bearer ${TEST_CRON_SECRET}`));
  assert.equal(response.status, 503);
  assert.equal(called, false);
});

test("rejects missing, malformed, wrong, and backend-token bearer values with 401", async (t) => {
  withEnv(
    {
      CRON_SECRET: TEST_CRON_SECRET,
      CONFIRMATION_EMAIL_CRON_TOKEN: TEST_BACKEND_TOKEN,
      BACKEND_API_URL: TEST_BACKEND_URL,
    },
    t
  );
  let called = false;
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => {
    called = true;
    throw new Error("should not call fetch");
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const badHeaders = [
    undefined,
    "",
    TEST_CRON_SECRET,
    `Basic ${TEST_CRON_SECRET}`,
    "Bearer ",
    "Bearer wrong-secret-value",
    `Bearer ${TEST_BACKEND_TOKEN}`,
  ];
  for (const header of badHeaders) {
    const response = await POST(makeRequest(header));
    assert.equal(response.status, 401);
    assert.equal(response.headers.get("WWW-Authenticate"), "Bearer");
  }
  assert.equal(called, false);
});

test("forwards POST with separate backend header, limit=2, no-store, and returns counts without logging secrets", async (t) => {
  const logs = captureLogs(t);
  withEnv(
    {
      CRON_SECRET: TEST_CRON_SECRET,
      CONFIRMATION_EMAIL_CRON_TOKEN: TEST_BACKEND_TOKEN,
      BACKEND_API_URL: `${TEST_BACKEND_URL}/`,
    },
    t
  );

  let capturedUrl = "";
  let capturedInit: RequestInit | undefined;
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (input, init) => {
    capturedUrl = String(input);
    capturedInit = init;
    return new Response(
      JSON.stringify({
        processed: 2,
        sent: 2,
        retried: 0,
        failed: 0,
        fenced: 0,
        unexpected_field: "must-not-leak",
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const response = await POST(makeRequest(`Bearer ${TEST_CRON_SECRET}`));
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), {
    processed: 2,
    sent: 2,
    retried: 0,
    failed: 0,
    fenced: 0,
  });

  assert.equal(
    capturedUrl,
    `${TEST_BACKEND_URL}/api/internal/confirmation-emails/process/`
  );
  assert.equal(capturedInit?.method, "POST");
  assert.equal(capturedInit?.cache, "no-store");
  assert.deepEqual(JSON.parse(String(capturedInit?.body)), { limit: 2 });

  const sentHeaders = new Headers(capturedInit?.headers);
  assert.equal(
    sentHeaders.get("X-Confirmation-Email-Cron-Token"),
    TEST_BACKEND_TOKEN
  );
  assert.equal(sentHeaders.get("Authorization"), null);
  assert.equal(sentHeaders.get("X-Registration-Access-Token"), null);
  assert.match(
    sentHeaders.get("X-Request-ID") ?? "",
    /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
  );

  const logOutput = logs.join("\n");
  assert.equal(logOutput.includes(TEST_CRON_SECRET), false);
  assert.equal(logOutput.includes(TEST_BACKEND_TOKEN), false);
  assert.equal(logOutput.includes("must-not-leak"), false);
});

test("returns sanitized generic error when upstream returns non-2xx", async (t) => {
  withEnv(
    {
      CRON_SECRET: TEST_CRON_SECRET,
      CONFIRMATION_EMAIL_CRON_TOKEN: TEST_BACKEND_TOKEN,
      BACKEND_API_URL: TEST_BACKEND_URL,
    },
    t
  );
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () =>
    new Response("<html>internal secret stacktrace</html>", { status: 500 });
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const response = await POST(makeRequest(`Bearer ${TEST_CRON_SECRET}`));
  assert.equal(response.status, 500);
  const body = await response.json();
  assert.equal(JSON.stringify(body).includes("stacktrace"), false);
  assert.equal(
    body.detail,
    "Confirmation email worker is temporarily unavailable."
  );
});

test("returns 502 if upstream 200 payload is missing valid integer counts", async (t) => {
  withEnv(
    {
      CRON_SECRET: TEST_CRON_SECRET,
      CONFIRMATION_EMAIL_CRON_TOKEN: TEST_BACKEND_TOKEN,
      BACKEND_API_URL: TEST_BACKEND_URL,
    },
    t
  );
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ processed: "two" }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const response = await POST(makeRequest(`Bearer ${TEST_CRON_SECRET}`));
  assert.equal(response.status, 502);
});

test("maps upstream timeout to 503 with safe timeout log category", async (t) => {
  const logs = captureLogs(t);
  withEnv(
    {
      CRON_SECRET: TEST_CRON_SECRET,
      CONFIRMATION_EMAIL_CRON_TOKEN: TEST_BACKEND_TOKEN,
      BACKEND_API_URL: TEST_BACKEND_URL,
    },
    t
  );
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => {
    throw new DOMException(TEST_BACKEND_TOKEN, "TimeoutError");
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const response = await POST(makeRequest(`Bearer ${TEST_CRON_SECRET}`));
  assert.equal(response.status, 503);
  const events = logs.map((line) => JSON.parse(line));
  assert.ok(
    events.some(
      (event) =>
        event.event === "cron.backend_fetch_failed" &&
        event.error_category === "timeout" &&
        typeof event.elapsed_ms === "number"
    )
  );
  const logOutput = logs.join("\n");
  assert.equal(logOutput.includes(TEST_CRON_SECRET), false);
  assert.equal(logOutput.includes(TEST_BACKEND_TOKEN), false);
});

test("fails closed with 503 for whitespace-only secrets without calling fetch", async (t) => {
  let called = false;
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => {
    called = true;
    throw new Error("should not call fetch");
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const cases = [
    { CRON_SECRET: "   ", CONFIRMATION_EMAIL_CRON_TOKEN: TEST_BACKEND_TOKEN },
    { CRON_SECRET: TEST_CRON_SECRET, CONFIRMATION_EMAIL_CRON_TOKEN: "   \t  " },
  ];
  for (const envCase of cases) {
    withEnv({ ...envCase, BACKEND_API_URL: TEST_BACKEND_URL }, t);
    const response = await POST(makeRequest(`Bearer ${TEST_CRON_SECRET}`));
    assert.equal(response.status, 503);
  }
  assert.equal(called, false);
});

test("fails closed with 503 when CRON_SECRET equals CONFIRMATION_EMAIL_CRON_TOKEN", async (t) => {
  const logs = captureLogs(t);
  withEnv(
    {
      CRON_SECRET: TEST_CRON_SECRET,
      CONFIRMATION_EMAIL_CRON_TOKEN: TEST_CRON_SECRET,
      BACKEND_API_URL: TEST_BACKEND_URL,
    },
    t
  );
  let called = false;
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => {
    called = true;
    throw new Error("should not call fetch");
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const response = await POST(makeRequest(`Bearer ${TEST_CRON_SECRET}`));
  assert.equal(response.status, 503);
  assert.equal(called, false);
  assert.equal(logs.join("\n").includes(TEST_CRON_SECRET), false);
});

test("maps unexpected upstream 401 to 502 distinct from scheduler 401", async (t) => {
  const logs = captureLogs(t);
  withEnv(
    {
      CRON_SECRET: TEST_CRON_SECRET,
      CONFIRMATION_EMAIL_CRON_TOKEN: TEST_BACKEND_TOKEN,
      BACKEND_API_URL: TEST_BACKEND_URL,
    },
    t
  );
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () =>
    new Response("<html>Vercel Authentication Required</html>", {
      status: 401,
    });
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const response = await POST(makeRequest(`Bearer ${TEST_CRON_SECRET}`));
  assert.equal(response.status, 502);
  const body = await response.json();
  assert.equal(
    body.detail,
    "Confirmation email worker rejected upstream authentication."
  );
  assert.equal(JSON.stringify(body).includes("Vercel Authentication"), false);
  const events = logs.map((line) => JSON.parse(line));
  assert.ok(
    events.some(
      (event) =>
        event.event === "cron.backend_fetch_completed" &&
        event.upstream_status === 401
    )
  );
});

test("sanitizes upstream 400, 403, and 429 responses", async (t) => {
  withEnv(
    {
      CRON_SECRET: TEST_CRON_SECRET,
      CONFIRMATION_EMAIL_CRON_TOKEN: TEST_BACKEND_TOKEN,
      BACKEND_API_URL: TEST_BACKEND_URL,
    },
    t
  );
  const originalFetch = globalThis.fetch;
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const cases = [
    { status: 400, expected: "Confirmation email worker rejected the request." },
    { status: 403, expected: "Confirmation email worker authentication failed." },
    { status: 429, expected: "Confirmation email worker rate limit exceeded." },
  ];
  for (const { status, expected } of cases) {
    globalThis.fetch = async () =>
      new Response(JSON.stringify({ detail: "secret upstream message" }), {
        status,
        headers: { "Content-Type": "application/json" },
      });
    const response = await POST(makeRequest(`Bearer ${TEST_CRON_SECRET}`));
    assert.equal(response.status, status);
    const body = await response.json();
    assert.equal(body.detail, expected);
    assert.equal(JSON.stringify(body).includes("secret upstream"), false);
  }
});

test("maps non-timeout fetch failure to 503 with fetch_error log category", async (t) => {
  const logs = captureLogs(t);
  withEnv(
    {
      CRON_SECRET: TEST_CRON_SECRET,
      CONFIRMATION_EMAIL_CRON_TOKEN: TEST_BACKEND_TOKEN,
      BACKEND_API_URL: TEST_BACKEND_URL,
    },
    t
  );
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => {
    throw new TypeError(`fetch failed: ${TEST_BACKEND_TOKEN}`);
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const response = await POST(makeRequest(`Bearer ${TEST_CRON_SECRET}`));
  assert.equal(response.status, 503);
  const body = await response.json();
  assert.equal(
    body.detail,
    "Unable to connect to the confirmation email worker."
  );
  const events = logs.map((line) => JSON.parse(line));
  assert.ok(
    events.some(
      (event) =>
        event.event === "cron.backend_fetch_failed" &&
        event.error_category === "fetch_error" &&
        typeof event.elapsed_ms === "number"
    )
  );
  const logOutput = logs.join("\n");
  assert.equal(logOutput.includes(TEST_CRON_SECRET), false);
  assert.equal(logOutput.includes(TEST_BACKEND_TOKEN), false);
});

test("returns 502 for non-JSON 200 or invalid count values (negative, float, missing)", async (t) => {
  withEnv(
    {
      CRON_SECRET: TEST_CRON_SECRET,
      CONFIRMATION_EMAIL_CRON_TOKEN: TEST_BACKEND_TOKEN,
      BACKEND_API_URL: TEST_BACKEND_URL,
    },
    t
  );
  const originalFetch = globalThis.fetch;
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const badResponses = [
    () =>
      new Response("<html>not json</html>", {
        status: 200,
        headers: { "Content-Type": "text/html" },
      }),
    () =>
      new Response(
        JSON.stringify({ processed: -1, sent: 0, retried: 0, failed: 0, fenced: 0 }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      ),
    () =>
      new Response(
        JSON.stringify({ processed: 1.5, sent: 1, retried: 0, failed: 0, fenced: 0 }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      ),
    () =>
      new Response(
        JSON.stringify({ processed: 1, sent: 1, retried: 0, failed: 0 }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      ),
  ];

  for (const responder of badResponses) {
    globalThis.fetch = async () => responder();
    const response = await POST(makeRequest(`Bearer ${TEST_CRON_SECRET}`));
    assert.equal(response.status, 502);
  }
});

test("attaches AbortSignal to upstream fetch request", async (t) => {
  withEnv(
    {
      CRON_SECRET: TEST_CRON_SECRET,
      CONFIRMATION_EMAIL_CRON_TOKEN: TEST_BACKEND_TOKEN,
      BACKEND_API_URL: TEST_BACKEND_URL,
    },
    t
  );
  let capturedSignal: AbortSignal | null | undefined;
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (_input, init) => {
    capturedSignal = init?.signal;
    return new Response(
      JSON.stringify({ processed: 0, sent: 0, retried: 0, failed: 0, fenced: 0 }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const response = await POST(makeRequest(`Bearer ${TEST_CRON_SECRET}`));
  assert.equal(response.status, 200);
  assert.ok(capturedSignal instanceof AbortSignal);
});
