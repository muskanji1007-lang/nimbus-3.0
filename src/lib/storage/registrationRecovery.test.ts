import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const require = createRequire(import.meta.url);
const typescript = require("typescript");
const Module = require("node:module");
const sessionPath = fileURLToPath(
  new URL("./registrationSession.ts", import.meta.url)
);
const sessionSource = readFileSync(sessionPath, "utf8");
const compiled = typescript.transpileModule(sessionSource, {
  compilerOptions: {
    module: typescript.ModuleKind.CommonJS,
    target: typescript.ScriptTarget.ES2022,
  },
}).outputText;
const sessionModule = new Module(sessionPath);
sessionModule.filename = sessionPath;
sessionModule.paths = Module._nodeModulePaths(dirname(sessionPath));
sessionModule._compile(compiled, sessionPath);
const { buildResumedRegistrationRecord } = sessionModule.exports;

const sampleForm = {
  fullName: "  Asha Verma  ",
  studentNumber: "  2401001  ",
  email: "  Asha.Verma@AKGEC.AC.IN  ",
  phone: "  9876543210  ",
  branch: "CSE",
  section: "A",
  year: "1st Year",
  gender: "Female",
  residence: "hosteller",
  verificationSessionId: "sess-1",
};

test("buildResumedRegistrationRecord reuses form fields only when normalized email matches verified email", () => {
  const resumed = buildResumedRegistrationRecord(
    sampleForm,
    "11111111-1111-4111-8111-111111111111",
    "awaiting_payment",
    "asha.verma@akgec.ac.in"
  );

  assert.equal(resumed.registrationId, "11111111-1111-4111-8111-111111111111");
  assert.equal(resumed.status, "awaiting_payment");
  assert.equal(resumed.email, "asha.verma@akgec.ac.in");
  assert.equal(resumed.fullName, "Asha Verma");
  assert.equal(resumed.studentNumber, "2401001");
  assert.equal(resumed.phone, "9876543210");
  assert.equal(resumed.branch, "CSE");
  assert.equal(resumed.section, "A");
  assert.equal(resumed.gender, "Female");
  assert.equal(resumed.residence, "hosteller");
});

test("buildResumedRegistrationRecord omits stale/other-student form fields when recovery email differs", () => {
  const resumed = buildResumedRegistrationRecord(
    sampleForm,
    "22222222-2222-4222-8222-222222222222",
    "awaiting_payment",
    "  OTHER.STUDENT@AKGEC.AC.IN "
  );

  assert.equal(resumed.registrationId, "22222222-2222-4222-8222-222222222222");
  assert.equal(resumed.status, "awaiting_payment");
  assert.equal(resumed.email, "other.student@akgec.ac.in");
  assert.equal(resumed.fullName, "");
  assert.equal(resumed.studentNumber, "");
  assert.equal(resumed.phone, "");
  assert.equal(resumed.branch, "");
  assert.equal(resumed.section, "");
  assert.equal(resumed.gender, "");
  assert.equal(resumed.residence, "day_scholar");
});
