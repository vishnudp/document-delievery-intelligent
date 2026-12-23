import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { themeSwitch } from "./themeSwitch.postcss";

// The reading part of the public documentation site. Relative addresses, so it works in any folder of any web server.
export default defineConfig({
  plugins: [react()],
  css: { postcss: { plugins: [themeSwitch()] } },
  base: "./",
  publicDir: false,
  build: { outDir: "dist-docs", rollupOptions: { input: "docs.html" }, chunkSizeWarningLimit: 1500 },
});
