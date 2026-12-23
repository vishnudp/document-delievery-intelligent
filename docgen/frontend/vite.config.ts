import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { themeSwitch } from "./themeSwitch.postcss";

export default defineConfig({
  plugins: [react()],
  css: { postcss: { plugins: [themeSwitch()] } },
  server: {
    port: 5173,
    // the backend sees the address the browser used, which it compares when somebody logs in
    proxy: Object.fromEntries(["/api", "/public"].map((p) => [p, { target: "http://localhost:8000", changeOrigin: false }])),
  },
});
