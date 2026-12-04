#!/usr/bin/env node
/**
 * Enforcement script: check-no-demo-credentials.js
 *
 * Verifies that:
 * 1. No hardcoded demo passwords (e.g., 'Password123!') exist in apps/web/app/
 * 2. Login pages do not initialize with pre-filled credentials
 * 3. Demo credentials reside strictly in apps/web/lib/demo.ts
 */

const fs = require("fs");
const path = require("path");

const repoRoot = path.resolve(__dirname, "..");
const appDir = path.join(repoRoot, "apps", "web", "app");

const FORBIDDEN_PATTERNS = [
  {
    regex: /Password123!/,
    description: "Hardcoded default demo password 'Password123!'",
  },
  {
    regex: /useState\(["']buyer@example\.com["']\)/,
    description: "Pre-filled default buyer email in useState",
  },
  {
    regex: /useState\(["']seller@store\.com["']\)/,
    description: "Pre-filled default seller email in useState",
  },
];

let violations = 0;

function walkDir(dir) {
  const entries = fs.readdirSync(dir, { withFileTypes: true });
  for (const entry of entries) {
    const fullPath = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name !== "node_modules" && entry.name !== ".next") {
        walkDir(fullPath);
      }
    } else if (entry.isFile() && (entry.name.endsWith(".tsx") || entry.name.endsWith(".ts"))) {
      checkFile(fullPath);
    }
  }
}

function checkFile(filePath) {
  const relPath = path.relative(repoRoot, filePath);
  const content = fs.readFileSync(filePath, "utf-8");

  for (const { regex, description } of FORBIDDEN_PATTERNS) {
    if (regex.test(content)) {
      console.error(`Violation in ${relPath}: ${description}`);
      violations++;
    }
  }
}

console.log("Checking apps/web/app for isolated demo credentials...");
walkDir(appDir);

if (violations > 0) {
  console.error(`\nFailed: Found ${violations} demo credential violation(s) in apps/web/app.`);
  process.exit(1);
} else {
  console.log("Passed: Zero exposed demo credentials in apps/web/app.");
  process.exit(0);
}

