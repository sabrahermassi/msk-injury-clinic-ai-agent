import { createHash } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

// Only the app's own files run, and no page may frame the app: a hidden frame turns a click meant for that page into a Delete.
function headers(scripts: string, styles: string) {
  const policy = [
    "default-src 'self'", `script-src ${scripts}`, `style-src ${styles}`, "img-src 'self' data:", "font-src 'self' data:",
    "object-src 'none'", "base-uri 'none'", "form-action 'self'", "frame-ancestors 'none'",
  ];
  return { "Content-Security-Policy": policy.join("; "), "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer" };
}

// PDF.js's decoders and character maps, served from the app's own address: nothing imports them, so no build would copy them.
function pdfAssets(): Plugin {
  const folder = (name: string) => new URL(`./node_modules/pdfjs-dist/${name}/`, import.meta.url);
  const files = () =>
    new Map<string, URL>(
      ["wasm", "cmaps"].flatMap((name) =>
        readdirSync(folder(name))
          .filter((file) => !file.startsWith("quickjs")) // runs a PDF's scripts, which the app never does
          .map((file): [string, URL] => [`pdfjs/${name}/${file}`, new URL(file, folder(name))]),
      ),
    );
  return {
    name: "pdf-assets",
    configureServer(server) {
      const found = files();
      server.middlewares.use((request, response, next) => {
        const path = request.url?.split("?")[0].slice(1) ?? "";
        const file = found.get(path);
        if (!file) return next();
        response.setHeader("Content-Type", path.endsWith(".js") ? "text/javascript" : path.endsWith(".wasm") ? "application/wasm" : "application/octet-stream");
        response.end(readFileSync(file));
      });
    },
    generateBundle() {
      for (const [fileName, file] of files()) this.emitFile({ type: "asset", fileName, source: readFileSync(file) });
    },
  };
}

// `npm run dev` puts one script (React's fast refresh, allowed by its hash) and the styles inside the page. The build does not.
const refresh = createHash("sha256").update(react.preambleCode.replace("__BASE__", "/")).digest("base64");

// https://vite.dev/config/
// The demo alone carries the recording and its PDFs (demo-public/).
export default defineConfig(({ mode }) => ({
  publicDir: mode === "demo" ? "demo-public" : "public",
  build: { outDir: mode === "demo" ? "dist-demo" : "dist" },
  plugins: [react(), pdfAssets()],
  server: {
    headers: headers(`'self' 'sha256-${refresh}'`, "'self' 'unsafe-inline'"),
    // Calls to /api/... go to the TS API, so the browser only talks to one address (no CORS).
    proxy: {
      "/api": "http://127.0.0.1:3000", // the TS API listens on 127.0.0.1 only, so the proxy goes there too
    },
  },
  preview: { headers: headers("'self'", "'self'"), allowedHosts: [".trycloudflare.com"] }, // the free tunnel's addresses
}));
