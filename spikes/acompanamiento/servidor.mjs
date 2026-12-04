// Servidor local mínimo del spike F3-T01: la página, las librerías (node_modules) y el audio de la caché.
// Uso: node servidor.mjs [puerto]   (por defecto 8765). El audio vive fuera del repo: <GUITAR_CACHE_DIR>/f3-spike.
import { createReadStream, existsSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { homedir } from "node:os";
import { extname, join, normalize, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const aqui = fileURLToPath(new URL(".", import.meta.url));
const cache = process.env.GUITAR_CACHE_DIR ?? join(homedir(), "GuitarApp", "cache");
const RAICES = {
  "/lib/": join(aqui, "node_modules"),
  "/audio/": join(cache, "f3-spike", "clips"),
  "/": join(aqui, "web"),
};
const TIPOS = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript",
  ".mjs": "text/javascript",
  ".json": "application/json",
  ".wasm": "application/wasm",
  ".wav": "audio/wav",
};

function resolverRuta(url) {
  const ruta = decodeURIComponent(new URL(url, "http://x").pathname);
  for (const [prefijo, raiz] of Object.entries(RAICES)) {
    if (!ruta.startsWith(prefijo)) continue;
    const archivo = resolve(raiz, normalize(ruta.slice(prefijo.length) || "index.html"));
    if (archivo.startsWith(resolve(raiz) + sep) && existsSync(archivo) && statSync(archivo).isFile()) {
      return archivo;
    }
  }
  return null;
}

export function iniciar(puerto = 8765) {
  const servidor = createServer((req, res) => {
    const archivo = resolverRuta(req.url);
    if (!archivo) {
      res.writeHead(404).end("no encontrado");
      return;
    }
    const { size } = statSync(archivo);
    const cabeceras = { "Content-Type": TIPOS[extname(archivo)] ?? "application/octet-stream", "Accept-Ranges": "bytes" };
    const rango = /^bytes=(\d*)-(\d*)$/.exec(req.headers.range ?? "");
    if (rango) {
      const inicio = rango[1] ? Number(rango[1]) : 0;
      const fin = rango[2] ? Number(rango[2]) : size - 1;
      res.writeHead(206, { ...cabeceras, "Content-Range": `bytes ${inicio}-${fin}/${size}`, "Content-Length": fin - inicio + 1 });
      createReadStream(archivo, { start: inicio, end: fin }).pipe(res);
      return;
    }
    res.writeHead(200, { ...cabeceras, "Content-Length": size });
    createReadStream(archivo).pipe(res);
  });
  return new Promise((ok) => servidor.listen(puerto, "127.0.0.1", () => ok(servidor)));
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const puerto = Number(process.argv[2] ?? 8765);
  await iniciar(puerto);
  console.log(`Página de escucha: http://127.0.0.1:${puerto}/   (Ctrl+C para cerrar)`);
}
