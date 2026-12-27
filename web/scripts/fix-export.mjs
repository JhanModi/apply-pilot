// On Windows, Next 16 writes some prefetch files to a folder (__next.new/__PAGE__.txt) where the
// browser asks for a flat name (__next.new.__PAGE__.txt), because it only replaces "/" in paths.
// Links still work without them, only slower. On other systems this finds nothing to do.
import { readdir, rename, rmdir } from "node:fs/promises";
import { dirname, join, relative, sep } from "node:path";

const out = join(import.meta.dirname, "..", "out");

for (const entry of await readdir(out, { recursive: true, withFileTypes: true })) {
  if (!entry.isDirectory() || !entry.name.startsWith("__next.")) continue;
  const folder = join(entry.parentPath, entry.name);
  const inside = await readdir(folder, { recursive: true, withFileTypes: true });
  for (const file of inside.filter((item) => item.isFile())) {
    const path = join(file.parentPath, file.name);
    const flat = relative(dirname(folder), path).split(sep).join(".");
    await rename(path, join(dirname(folder), flat));
  }
  const folders = inside.filter((item) => item.isDirectory());
  for (const item of folders.reverse()) await rmdir(join(item.parentPath, item.name));
  await rmdir(folder);
}
