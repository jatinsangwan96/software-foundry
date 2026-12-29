/* A Vite config that wraps the repo's own, so packages linked from other working copies behave as if
   they were installed. local.py copies it out of the plugin and passes it as {vite_config}. Without it
   a linked package brings second copies of what it shares with the app (React then fails), Vite freezes
   the package on first use, and the browser keeps the old files.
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
const manifest = dir => { try { return JSON.parse(fs.readFileSync(path.join(dir, "package.json"), "utf8")); } catch { return {}; } };
const app = manifest(root), direct = {...app.dependencies, ...app.devDependencies};

/* What the app has too must come from the app, or there are two of it: two Reacts, two copies of a
   shared class. The linked ones count too: an installed package that Vite bundled asks for them from its
   cache, where they are not. What a linked package really imports is read from its built files, because Vite does
   not look for older (CommonJS) modules behind a package it was told to leave alone. */
const shared = new Set(), include = new Set();
for (const [n, dist] of Object.entries(packages)) {
  const own = manifest(path.join(root, "node_modules", n)), peers = own.peerDependencies || {};
  const deps = {...own.dependencies, ...peers};
  for (const d of Object.keys(deps)) if (d in peers || d in direct) shared.add(d);
  for (const f of fs.readdirSync(dist, {recursive: true})) {
    if (!/\.m?js$/.test(f)) continue;
    for (const [, spec] of fs.readFileSync(path.join(dist, f), "utf8").matchAll(/(?:\bfrom|\bimport)\s*\(?\s*["']([^"'./][^"'\s]*)["']/g)) {
      const d = spec.split("/").slice(0, spec[0] === "@" ? 2 : 1).join("/");
      if (!(d in deps) || names.includes(d) || /\.(css|scss|woff2?|json|svg)$/.test(spec)) continue;
      if (!shared.has(d)) include.add(`${n} > ${spec}`);
      else if (fs.existsSync(path.join(root, "node_modules", d))) include.add(spec);
    }
  }
}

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
  return vite.mergeConfig(own?.config || {}, {cacheDir: cache, plugins: [linked], optimizeDeps: {exclude: names, include: [...include]}, resolve: {dedupe: [...shared, ...names]}});
});
