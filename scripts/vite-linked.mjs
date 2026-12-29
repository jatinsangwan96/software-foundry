/* A Vite config that wraps the repo's own, so packages linked from other working copies behave as if
   they were installed. local.py copies it out of the plugin and passes it as {vite_config}. Without it
   a linked package brings second copies of what it shares with the app (React then fails), Vite freezes
   the package on first use, and the browser keeps the old files.
   FOUNDRY_LINKED: {root, cache, packages: {<package name>: <its built folder>}} */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import {createRequire} from "node:module";
import {pathToFileURL} from "node:url";

const {root, cache, packages} = JSON.parse(process.env.FOUNDRY_LINKED);
const loaded = await import(pathToFileURL(createRequire(path.join(root, "package.json")).resolve("vite")).href);
const vite = loaded.loadConfigFromFile ? loaded : loaded.default; /* Vite 5 resolves to its CommonJS entry */
const names = Object.keys(packages);
const at = Object.fromEntries(names.map(n => [n, path.join(root, "node_modules", n)])), real = Object.fromEntries(names.map(n => [n, fs.realpathSync(at[n])]));
const manifest = dir => { try { return JSON.parse(fs.readFileSync(path.join(dir, "package.json"), "utf8")); } catch { return {}; } };
const nameOf = id => id.split("/").slice(0, id[0] === "@" ? 2 : 1).join("/");
const app = manifest(root), direct = {...app.dependencies, ...app.devDependencies, ...app.peerDependencies};

/* What the app has too must come from the app, or there are two of it: two Reacts, two copies of a shared
   class. An ordinary dependency is shared only when the two versions would be one in a normal install. */
const version = (dir, d) => manifest(path.join(dir, "node_modules", d)).version || "";
const line = v => { const [a, b] = v.split("."); return a === "0" ? `0.${b}` : a; };
const alike = (a, b) => !a || !b || line(a) === line(b);
const kind = {}; /* "<package> <dependency>": shared, own, or apart when its version clashes with another one's */
const shared = new Set(), apart = new Set();
for (const n of names) {
  const m = manifest(at[n]), peers = m.peerDependencies || {};
  for (const d of Object.keys({...m.dependencies, ...peers})) {
    if (names.includes(d)) continue;
    const mine = version(real[n], d);
    const clash = names.some(x => x !== n && d in (manifest(at[x]).dependencies || {}) && !alike(mine, version(real[x], d)));
    const k = d in peers || d in direct && alike(mine, version(root, d)) ? "shared" : d in direct || clash ? "apart" : "own";
    kind[`${n} ${d}`] = k;
    if (k === "shared") shared.add(d);
    if (k === "apart") apart.add(`${n} > ${d}`);
  }
}

/* Vite keeps what it bundled for as long as the app's own lockfile stays the same; the linked ones count too. */
const locks = crypto.createHash("sha1");
for (const n of names) for (const f of ["yarn.lock", "package-lock.json", "pnpm-lock.yaml", "bun.lock", "bun.lockb"]) {
  try { locks.update(n + f).update(fs.readFileSync(path.join(real[n], f))); } catch { /* it uses another one */ }
}
const cacheDir = path.join(cache, locks.digest("hex").slice(0, 12));
for (const old of fs.existsSync(cache) ? fs.readdirSync(cache) : []) if (path.join(cache, old) !== cacheDir) fs.rmSync(path.join(cache, old), {recursive: true, force: true});

const linked = {
  name: "foundry-linked-packages",
  enforce: "pre",
  /* Vite bundles older (CommonJS) modules when the app imports them, but not when a package does. So an
     import made by a linked package is looked up as if the app, or the package's own folder, had made it. */
  async resolveId(id, importer, options) {
    if (!importer || options?.scan || !/^[\w@]/.test(id) || /^[a-z]+:/.test(id)) return;
    const from = importer.split("?")[0], n = names.find(x => from.startsWith(at[x] + "/") && !from.slice(at[x].length).includes("/node_modules/"));
    const k = n && kind[`${n} ${nameOf(id)}`];
    if (k !== "shared" && k !== "own") return;
    return this.resolve(id, k === "shared" ? path.join(root, "index.html") : path.join(real[n], from.slice(at[n].length + 1)), {...options, skipSelf: true});
  },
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
  const own = (await vite.loadConfigFromFile(env, undefined, root))?.config || {}, out = own.optimizeDeps?.exclude || [];
  return vite.mergeConfig(own, {
    cacheDir, plugins: [linked],
    /* the linked ones are deduped as well: an installed package that Vite bundled asks for them from its cache */
    resolve: {dedupe: [...shared, ...names]},
    optimizeDeps: {exclude: names, include: [...apart].filter(x => !out.includes(x.split(" > ")[1]))},
    server: {fs: {allow: [...(own.server?.fs?.allow ? [] : [vite.searchForWorkspaceRoot(root)]), ...Object.values(real)]}},
  });
});
