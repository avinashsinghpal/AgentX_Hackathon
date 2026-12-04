#!/usr/bin/env node
/**
 * Static check to verify that no raw `fetch` with a mutating method (POST, PUT, PATCH, DELETE)
 * exists outside `apps/web/lib/api-client.ts`.
 *
 * All mutating browser requests must route through `apiFetch` in `apps/web/lib/api-client.ts`
 * to ensure automatic session-bound CSRF token inclusion and refresh retry.
 */

const fs = require('fs');
const path = require('path');

const ROOT_DIR = path.resolve(__dirname, '..', 'apps', 'web');
const EXEMPT_FILES = [
  path.normalize(path.resolve(__dirname, '..', 'apps', 'web', 'lib', 'api-client.ts')),
];

let violations = 0;

function checkFile(filePath) {
  const normalized = path.normalize(filePath);
  if (EXEMPT_FILES.includes(normalized)) {
    return;
  }

  const content = fs.readFileSync(filePath, 'utf8');

  // Match fetch(..., { ... method: "POST"|"PUT"|"PATCH"|"DELETE" ... })
  // Regex looks for fetch followed within reasonable distance by a mutating method
  const fetchRegex = /fetch\s*\(([\s\S]*?)\)/g;
  let match;

  while ((match = fetchRegex.exec(content)) !== null) {
    const fetchBody = match[1];
    const mutatingMatch = fetchBody.match(/method\s*:\s*["'](POST|PUT|PATCH|DELETE)["']/i);
    if (mutatingMatch) {
      const lineNum = content.slice(0, match.index).split('\n').length;
      console.error(
        `[CSRF VIOLATION] Raw mutating fetch (${mutatingMatch[1]}) found in ${path.relative(process.cwd(), filePath)}:${lineNum}`
      );
      violations++;
    }
  }
}

function walkDir(dir) {
  const entries = fs.readdirSync(dir, { withFileTypes: true });
  for (const entry of entries) {
    if (entry.name === 'node_modules' || entry.name === '.next' || entry.name === '.git') {
      continue;
    }
    const fullPath = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      walkDir(fullPath);
    } else if (/\.(tsx?|jsx?)$/.test(entry.name)) {
      checkFile(fullPath);
    }
  }
}

console.log('Checking apps/web for raw mutating fetch calls...');
walkDir(ROOT_DIR);

if (violations > 0) {
  console.error(`\nFound ${violations} raw mutating fetch call(s). Use apiFetch from "@/lib/api-client" instead.`);
  process.exit(1);
} else {
  console.log('Passed: No raw mutating fetch calls found outside apps/web/lib/api-client.ts.');
  process.exit(0);
}

