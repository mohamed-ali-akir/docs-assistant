import { defineConfig } from "@playwright/test";

// Parcours réels : l'API (port 8000, avec Ollama et le corpus indexé) et le front
// (port 3000) doivent tourner. Lancer : npm run e2e
export default defineConfig({
  testDir: "./e2e",
  timeout: 180_000,
  use: { baseURL: "http://localhost:3000", screenshot: "only-on-failure" },
  outputDir: "./e2e/resultats",
});
