/* A Vite config that wraps the repo's own, so packages linked from other working copies behave as if
   they were installed. local.py copies it out of the plugin and passes it as {vite_config}. Without it
   a linked package brings a second copy of its peers (React then fails), Vite freezes the package on
   first use, and the browser keeps the old files.
   FOUNDRY_LINKED: {root, cache, packages: {<package name>: <its built folder>}} */
import fs from "node:fs";
import path from "node:path";
import {createRequire} from "node:module";
import {pathToFileURL} from "node:url";

const {root, cache, packages} = JSON.parse(process.env.FOUNDRY_LINKED);
const need = createRequire(path.join(root, "package.json"));
const loaded = await import(pathToFileURL(need.resolve("vite")).href);
const vite = loaded.loadConfigFromFile ? loaded : loaded.default; /* Vite 5 resolves to its CommonJS entry */
const names = Object.keys(packages);
const peers = names.flatMap(n => {
  try { return Object.keys(JSON.parse(fs.readFileSync(path.join(root, "node_modules", n, "package.json"), "utf8")).peerDependencies || {}); } catch { return []; }
});

const linked = {
  name: "foundry-linked-packages",
  configureServer(server) {
    server.middlewares.use((req, res, next) => {
      if (names.some(n => req.url.includes(`/node_modules/${n}/`))) {
        const set = res.setHeader.bind(res);
        res.setHeader = (k, v) => set(k, /^cache-control$/i.test(k) ? "no-cache" : v);
      }
      next();
    });
    for (const dir of Object.values(packages)) {
      let timer;
      const watch = fs.watch(dir, {recursive: true}, (_, file) => {
        if (!/\.(m?js|cjs|css)$/.test(file || "")) return;
        clearTimeout(timer);
        timer = setTimeout(() => { server.moduleGraph.invalidateAll(); server.ws.send({type: "full-reload"}); }, 500);
      });
      server.httpServer?.once("close", () => watch.close());
    }
  },
};

export default vite.defineConfig(async env => {
  const own = await vite.loadConfigFromFile(env, undefined, root);
  return vite.mergeConfig(own?.config || {}, {cacheDir: cache, plugins: [linked], optimizeDeps: {exclude: names}, resolve: {dedupe: [...new Set(peers)]}});
});
