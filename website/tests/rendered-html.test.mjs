import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readdir, readFile } from "node:fs/promises";
import test from "node:test";
import { fileURLToPath } from "node:url";

const apiManifest = JSON.parse(
  await readFile(
    new URL("../app/reference-data/api-manifest.json", import.meta.url),
    "utf8",
  ),
);
const pythonSourcePaths = (
  await readdir(new URL("../../fs_diloco/", import.meta.url), { recursive: true })
)
  .filter((path) => path.endsWith(".py"))
  .map((path) => `fs_diloco/${path}`)
  .sort();
const repositoryRoot = fileURLToPath(new URL("../..", import.meta.url));

let workerPromise;

const routes = [
  ["/", "Filesystem Decoupled DiLoCo"],
  ["/overview", "Overview"],
  ["/getting-started", "Getting Started"],
  ["/concepts", "Concepts"],
  ["/user-guide", "User Guide"],
  ["/architecture", "Architecture"],
  ["/training-flow", "训练流程总览"],
  ["/training-flow/normal", "正常训练：源码执行路径"],
  ["/training-flow/fault-tolerance", "故障与容错：源码恢复路径"],
  ["/training-flow/termination", "停止与终态：源码执行路径"],
  ["/reference", "Reference"],
  ["/experiments", "Experiments"],
];

async function render(pathname) {
  workerPromise ??= import(new URL("../dist/server/index.js", import.meta.url).href);
  const { default: worker } = await workerPromise;

  return worker.fetch(
    new Request(`http://localhost${pathname}`, {
      headers: { accept: "text/html" },
    }),
    {
      ASSETS: {
        fetch: async () => new Response("Not found", { status: 404 }),
      },
    },
    {
      waitUntil() {},
      passThroughOnException() {},
    },
  );
}

for (const [pathname, expectedHeading] of routes) {
  test(`server-renders ${pathname}`, async () => {
    const response = await render(pathname);
    assert.equal(response.status, 200);
    assert.match(response.headers.get("content-type") ?? "", /^text\/html\b/i);

    const html = await response.text();
    assert.match(html, new RegExp(expectedHeading.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
    assert.match(html, /FS-DiLoCo/);
    assert.doesNotMatch(html, /codex-preview|Your site is taking shape|react-loading-skeleton/i);
  });
}

test("exposes every required documentation section from the landing page", async () => {
  const html = await (await render("/")).text();
  for (const label of [
    "Overview",
    "Getting Started",
    "Concepts",
    "User Guide",
    "Architecture",
    "训练流程总览",
    "Reference",
  ]) {
    assert.match(html, new RegExp(label));
  }
});

// Native anchors keep documentation navigation functional without vinext RSC prefetch.
test("renders internal navigation as native anchors", async () => {
  const html = await (await render("/")).text();
  assert.match(html, /<a[^>]+href="\/getting-started"/);
  assert.match(html, /<a[^>]+href="\/architecture"/);
  assert.match(html, /<a[^>]+href="\/reference"/);
});

// The generated manifest must maintain a one-to-one mapping from current Python files to API routes.
test("indexes every Python source file as a unique API module page", () => {
  assert.equal(apiManifest.modules.length, apiManifest.stats.modules);
  assert.deepEqual(
    apiManifest.modules.map((moduleDoc) => moduleDoc.sourcePath).sort(),
    pythonSourcePaths,
  );
  assert.equal(
    new Set(apiManifest.modules.map((moduleDoc) => moduleDoc.route)).size,
    apiManifest.modules.length,
  );
  assert.equal(
    new Set(apiManifest.modules.map((moduleDoc) => moduleDoc.sourcePath)).size,
    apiManifest.modules.length,
  );
  for (const moduleDoc of apiManifest.modules) {
    assert.match(moduleDoc.sourcePath, /^fs_diloco\/.+\.py$/);
    assert.match(moduleDoc.route, /^\/reference\/fs_diloco(?:\/[a-zA-Z0-9_]+)*$/);
  }
});

// Website-only commits must not change the revision used by generated Python source links.
test("pins generated source links to the latest fs_diloco commit", () => {
  const sourceRevision = execFileSync(
    "git",
    ["log", "-1", "--format=%H", "--", "fs_diloco"],
    { cwd: repositoryRoot, encoding: "utf8" },
  ).trim();
  assert.equal(apiManifest.sourceRevision, sourceRevision);
  return readFile(new URL("../app/site.ts", import.meta.url), "utf8").then(
    (siteSource) => {
      assert.match(siteSource, new RegExp(`sourceRevision = "${sourceRevision}"`));
    },
  );
});

// Flow pages keep code symbols in the site and terminology explanations in the reading context.
test("links training prose to Reference and opens terms without a glossary route", async () => {
  const html = await (await render("/training-flow")).text();
  assert.match(
    html,
    /href="\/reference\/fs_diloco\/runtime\/learner#run_admitted_learner"/,
  );
  assert.match(html, /aria-haspopup="dialog"/);

  for (const pathname of [
    "/training-flow",
    "/training-flow/normal",
    "/training-flow/fault-tolerance",
    "/training-flow/termination",
  ]) {
    const routeHtml = await (await render(pathname)).text();
    assert.doesNotMatch(routeHtml, /href="\/glossary(?:["/#?])/);
  }
});

// Source-level prose must never ship a symbol link whose generated Reference anchor is missing.
test("resolves every training-flow code link to a generated Reference anchor", async () => {
  const referenceLinks = new Set();
  for (const pathname of [
    "/training-flow",
    "/training-flow/normal",
    "/training-flow/fault-tolerance",
    "/training-flow/termination",
  ]) {
    const html = await (await render(pathname)).text();
    for (const match of html.matchAll(/href="(\/reference\/fs_diloco\/[^"#]+#[^"]+)"/g)) {
      referenceLinks.add(match[1]);
    }
  }

  assert.ok(referenceLinks.size > 0);
  const renderedTargets = new Map();
  for (const link of referenceLinks) {
    const [pathname, fragment] = link.split("#");
    let html = renderedTargets.get(pathname);
    if (!html) {
      html = await (await render(pathname)).text();
      renderedTargets.set(pathname, html);
    }
    assert.match(
      html,
      new RegExp(`id="${fragment.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}"`),
      link,
    );
  }
});

// Every generated route must render, so a valid source module cannot silently disappear from Reference.
test("server-renders every generated Python API module page", async () => {
  for (const moduleDoc of apiManifest.modules) {
    const response = await render(moduleDoc.route);
    assert.equal(response.status, 200, moduleDoc.route);
    const html = await response.text();
    assert.match(html, new RegExp(moduleDoc.module.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
    assert.match(html, /查看完整源码/);
  }
});

// The requested hf_data example exercises class, member, function, and callable-contract rendering.
test("renders complete member details for the hf_data API example", async () => {
  const response = await render("/reference/fs_diloco/modeling/hf_data");
  assert.equal(response.status, 200);
  const html = await response.text();
  assert.match(html, /fs_diloco\.modeling\.hf_data/);
  assert.match(html, />Batch</);
  assert.match(html, /build_indexed_batch_iterator/);
  assert.match(html, />Parameters</);
  assert.match(html, />Returns</);
  assert.match(html, />Raises</);
});
