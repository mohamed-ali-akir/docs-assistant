import { defineConfig } from "vitest/config";

// Tests unitaires seulement ; les parcours navigateur (e2e/) passent par Playwright.
export default defineConfig({ test: { include: ["src/**/*.test.ts"] } });
