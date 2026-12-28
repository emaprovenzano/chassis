#!/usr/bin/env node
/**
 * Checks the interface strings against `src/libs/lang/<lang>/<namespace>.json`:
 *  - a key in one language and not in the other (it / en);
 *  - a key used with t("…") in src/ that neither language has, or only one has.
 *
 *   node scripts/i18n-audit.mjs
 *
 * Not a test: a check to run by hand. Exit code 1 when something is reported. Only literal keys are
 * read; a key built at run time (a template string) is not seen. The namespace of a key without
 * "ns:" is the first useTranslation("ns") of its file, else "common".
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname;
const source = join(root, "src");
const langDir = join(source, "libs", "lang");
const LANGUAGES = ["it", "en"];
const PLURAL = /_(zero|one|two|few|many|other)$/;

function files(dir) {
  const out = [];
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) {
      out.push(...files(path));
    } else if (/\.tsx?$/.test(entry) && !/\.test\.tsx?$/.test(entry)) {
      out.push(path);
    }
  }
  return out;
}

/** "ns:path.to.key" for every string in a namespace file; plural forms count as their base key. */
function flatten(value, prefix, out) {
  for (const [name, child] of Object.entries(value)) {
    if (child !== null && typeof child === "object") {
      flatten(child, `${prefix}${name}.`, out);
    } else {
      out.add(`${prefix}${name}`.replace(PLURAL, ""));
    }
  }
}

const have = {};
for (const lang of LANGUAGES) {
  have[lang] = new Set();
  for (const file of readdirSync(join(langDir, lang))) {
    const keys = new Set();
    flatten(
      JSON.parse(readFileSync(join(langDir, lang, file), "utf8")),
      "",
      keys
    );
    const ns = file.replace(/\.json$/, "");
    keys.forEach((key) => have[lang].add(`${ns}:${key}`));
  }
}

const problems = [];
for (const lang of LANGUAGES) {
  const other = LANGUAGES.find((item) => item !== lang);
  for (const key of [...have[lang]].sort()) {
    if (!have[other].has(key)) {
      problems.push(`only in ${lang}   ${key}`);
    }
  }
}

const used = new Map();
for (const path of files(source)) {
  const text = readFileSync(path, "utf8");
  const defaultNs =
    text.match(/useTranslation\(\s*["']([\w-]+)["']/)?.[1] ?? "common";
  // `t` of the file's own namespace, plus every `{ t: alias } = useTranslation("ns")`
  const readers = [[/(?:i18n\.)?t/, defaultNs]];
  for (const alias of text.matchAll(
    /\{\s*t:\s*(\w+)\s*\}\s*=\s*useTranslation\(\s*"([\w-]+)"/g
  )) {
    readers.push([new RegExp(alias[1]), alias[2]]);
  }
  for (const [name, ns] of readers) {
    const call = new RegExp(
      `(?<![\\w.$])${name.source}\\(\\s*"((?:[^"\\\\]|\\\\.)*)"`,
      "g"
    );
    for (const match of text.matchAll(call)) {
      const raw = match[1];
      const key = raw.includes(":") ? raw : `${ns}:${raw}`;
      if (!used.has(key)) {
        used.set(key, path.slice(source.length + 1));
      }
    }
  }
}
for (const [key, where] of [...used].sort()) {
  for (const lang of LANGUAGES) {
    if (!have[lang].has(key.replace(PLURAL, ""))) {
      problems.push(`missing in ${lang}   ${key}   (${where})`);
    }
  }
}

problems.forEach((line) => console.log(line));
console.log(
  `${problems.length} problems; ${used.size} keys used, ${have.it.size} it, ${have.en.size} en`
);
process.exit(problems.length === 0 ? 0 : 1);
