/**
 * Minimal Node.js shims for the test suite only.
 *
 * Vitest runs in Node, and a few tests read files from disk (the
 * theme boot script test in phase6.test.tsx). `@types/node` is not a
 * dependency of this project (and tsconfig restricts auto-included
 * types to vitest/globals), so the two Node modules the tests use are
 * declared here, untyped, plus the one `process` member they need.
 * Nothing in the shipped frontend imports these.
 */
declare module "node:fs";
declare module "node:path";
declare const process: { cwd(): string };
