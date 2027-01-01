// Require a self-contained GLB. Never fetch external references.
const { readFileSync } = require("node:fs");
const validator = require("./validator");

async function main() {
  const bytes = readFileSync(process.argv[2]);
  const report = await validator.validateBytes(bytes, {
    format: "glb",
    externalResourceFunction: async () => { throw new Error("External URI in GLB"); },
  });
  const { numErrors, numWarnings, messages } = report.issues;
  console.log(`Khronos: errors=${numErrors} warnings=${numWarnings}`);
  for (const msg of messages.slice(0, 10)) console.log(msg.code, msg.message);
  if (numErrors || !report.info || report.info.resources?.some(r => r.storage === "external")) {
    throw new Error("Invalid or non-embedded GLB");
  }
}
main().catch(error => { console.error(String(error)); process.exitCode = 1; });
