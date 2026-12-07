import { defineConfig } from "vite";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("./docs", import.meta.url));

function cleanUrlMiddleware(req, _res, next) {
  if (req.url === "/privacy" || req.url === "/privacy/") {
    req.url = "/privacy.html";
  } else if (req.url === "/terms" || req.url === "/terms/") {
    req.url = "/terms.html";
  }
  next();
}

export default defineConfig({
  root,
  publicDir: resolve(root, "../assests/images"),
  base: "/",
  build: {
    outDir: resolve(root, "../dist"),
    emptyOutDir: true,
    rollupOptions: {
      input: {
        index: resolve(root, "index.html"),
        privacy: resolve(root, "privacy.html"),
        terms: resolve(root, "terms.html")
      }
    }
  },
  plugins: [
    {
      name: "clean-legal-pages",
      configureServer(server) {
        server.middlewares.use(cleanUrlMiddleware);
      },
      configurePreviewServer(server) {
        server.middlewares.use(cleanUrlMiddleware);
      }
    }
  ]
});
