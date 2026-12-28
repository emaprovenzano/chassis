import { readFileSync } from "node:fs";
import openapiTS, { astToString } from "openapi-typescript";
import { expect, test } from "vitest";

const CONTRACT = new URL(
  "../../../../../contract/openapi.json",
  import.meta.url
);
const GENERATED = new URL("./api.gen.ts", import.meta.url);

test("api.gen.ts is generated from contract/openapi.json", async () => {
  const ast = await openapiTS(CONTRACT);
  const stored = readFileSync(GENERATED, "utf-8").replaceAll("\r\n", "\n");
  // The CLI puts its own header in front of the same source text.
  expect(stored.endsWith(astToString(ast)), "run `npm run gen:api`").toBe(true);
});
