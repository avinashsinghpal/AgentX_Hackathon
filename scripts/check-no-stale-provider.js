#!/usr/bin/env node
/**
 * Enforcement script: check-no-stale-provider.js
 *
 * Ensures SellerResolve has standardized on Google Gemini (or FakeLLMClient)
 * and contains no stale Anthropic/Claude SDK, env vars, or model references
 * across active application code, config, or documentation.
 */

const fs = require("fs");
const path = require("path");

const repoRoot = path.resolve(__dirname, "..");

const SCAN_TARGETS = [
  "apps/api",
  "apps/web",
  "docs",
  "scripts",
  ".env.example",
  "README.md",
];

const IGNORED_DIRS = new Set([
  ".git",
  ".venv",
  "node_modules",
  ".next",
  ".pytest_cache",
  ".mypy_cache",
  ".ruff_cache",
  "__pycache__",
  "uploads",
]);

const IGNORED_FILES = new Set([
  path.normalize("scripts/check-no-stale-provider.js"),
  path.normalize("apps/api/tests/test_llm_provider.py"),
  path.normalize("apps/web/tsconfig.tsbuildinfo"),
]);

const STALE_PATTERNS = [
  { regex: /ANTHROPIC_API_KEY/i, label: "ANTHROPIC_API_KEY" },
  { regex: /anthropic/i, label: "Anthropic reference" },
  { regex: /claude-3/i, label: "Claude model reference" },
];

let violations = 0;

function scanFile(filePath) {
  const relPath = path.normalize(path.relative(repoRoot, filePath));
  if (IGNORED_FILES.has(relPath)) return;

  const content = fs.readFileSync(filePath, "utf-8");
  const lines = content.split(/\r?\n/);

  lines.forEach((line, idx) => {
    for (const { regex, label } of STALE_PATTERNS) {
      if (regex.test(line)) {
        console.error(`Violation in ${relPath}:${idx + 1} (${label}): ${line.trim()}`);
        violations++;
      }
    }
  });
}

function walk(targetPath) {
  if (!fs.existsSync(targetPath)) return;
  const stat = fs.statSync(targetPath);
  if (stat.isFile()) {
    scanFile(targetPath);
    return;
  }
  if (stat.isDirectory()) {
    const entries = fs.readdirSync(targetPath, { withFileTypes: true });
    for (const entry of entries) {
      if (entry.isDirectory()) {
        if (!IGNORED_DIRS.has(entry.name)) {
          walk(path.join(targetPath, entry.name));
        }
      } else if (entry.isFile()) {
        scanFile(path.join(targetPath, entry.name));
      }
    }
  }
}

console.log("Checking active codebase and docs for stale LLM provider references...");
for (const target of SCAN_TARGETS) {
  walk(path.join(repoRoot, target));
}

if (violations > 0) {
  console.error(`\nFailed: Found ${violations} stale provider reference(s).`);
  process.exit(1);
} else {
  console.log("Passed: Zero stale LLM provider references found.");
  process.exit(0);
}
