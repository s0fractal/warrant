#!/usr/bin/env python3
"""Regression test for F1: selectRoundEnvelopes must not follow extra body
fields (`ask`/`target`) on envelope types that do not reference by that field."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

JS_BODY = r"""
const env = await import(ROOT_ENVELOPE);
const hub = await import(ROOT_HUB);
const war = await import(ROOT_WARRANT);

const AT = "2026-12-11T00:00:00Z";
const model = { runtime: "ollama", name: "m:1", digest: "d" };
const op = await env.keyPairFromSeed(await env.sha256Hex("review-f1 op"));
const m1 = await env.keyPairFromSeed(await env.sha256Hex("review-f1 m1"));
const stranger = await env.keyPairFromSeed(
  await env.sha256Hex("review-f1 stranger"),
);
const roster = {
  v: "myc.fed/0",
  operators: [{ key: op.pub, name: "op", since: "2026-12-11" }],
};

const card = await env.sign(
  op,
  "card",
  { member: m1.pub, name: "m1", node: "n", model },
  AT,
);
const ask1 = await env.sign(
  op,
  "ask",
  { prompt: "How many r in strawberry?", to: [], seed: 1 },
  AT,
);
const ask2 = await env.sign(
  op,
  "ask",
  { prompt: "How many s in mississippi?", to: [], seed: 2 },
  AT,
);
const cardId = await env.envelopeId(card);
const ask1Id = await env.envelopeId(ask1);
const ask2Id = await env.envelopeId(ask2);

const ans1 = await env.sign(
  m1,
  "answer",
  {
    ask: ask1Id,
    text: "3",
    text_sha256: await env.sha256Hex("3"),
    model,
    eval_ms: 1,
  },
  AT,
);
const ans1Id = await env.envelopeId(ans1);
const ans2 = await env.sign(
  m1,
  "answer",
  {
    ask: ask2Id,
    text: "there are 2 s",
    text_sha256: await env.sha256Hex("there are 2 s"),
    model,
    eval_ms: 1,
  },
  AT,
);
const ans2Id = await env.envelopeId(ans2);

// All four extra-field envelopes are valid under SPEC §4 ("Extra body fields
// are allowed and signed") and §5 (any key may sign a challenge).
const chal2 = await env.sign(
  stranger,
  "challenge",
  {
    target: ans2Id,
    quote: "there are 2 s",
    claimed: 2,
    check: { op: "count", text: "mississippi", needle: "s" },
    expect: 4,
    ask: ask1Id,
  },
  AT,
);
const ans2Extra = await env.sign(
  m1,
  "answer",
  {
    ask: ask2Id,
    target: ask1Id,
    text: "4",
    text_sha256: await env.sha256Hex("4"),
    model,
    eval_ms: 2,
  },
  AT,
);
const stance2Extra = await env.sign(
  op,
  "stance",
  { target: ask2Id, ask: ask1Id, stance: "agree", reason: "ok" },
  AT,
);
const ask3Extra = await env.sign(
  op,
  "ask",
  { prompt: "unrelated follow-up", to: [], seed: 3, target: ask1Id },
  AT,
);

const base = [card, ask1, ask2, ans1, ans2];
const want = [cardId, ask1Id, ans1Id].join(",");
const scenarios = [
  ["challenge_extra_ask", [...base, chal2]],
  ["answer_extra_target", [...base, ans2Extra]],
  ["stance_extra_ask", [...base, stance2Extra]],
  ["ask_extra_target", [...base, ask3Extra]],
];

const failures = [];
for (const [name, log] of scenarios) {
  const rep = await hub.replay(roster, log);
  if (rep.rejected.length !== 0) {
    throw new Error(
      `setup ${name} had rejected envelopes: ${JSON.stringify(rep.rejected)}`,
    );
  }
  try {
    const exp = await war.buildWarrantExport(roster, log, {
      exporterKey: op,
      actorName: "op",
      askId: ask1Id,
    });
    const got = exp.lines
      .map((l) => JSON.parse(l).record)
      .filter((r) => r.kind === "entity")
      .map((r) => String(r.body.envelope_id))
      .join(",");
    if (got !== want) {
      failures.push(`${name}: exported ${exp.summary.exported} (want 3)`);
    }
  } catch (err) {
    failures.push(`${name}: threw ${err instanceof Error ? err.message : err}`);
  }
}

console.log(JSON.stringify({ ok: failures.length === 0, failures }));
"""

NODE_SHIM = r"""
import { registerHooks } from "node:module";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.startsWith("jsr:@std/path")) {
      return { url: "virtual:std-path", shortCircuit: true };
    }
    return nextResolve(specifier, context);
  },
  load(url, context, nextLoad) {
    if (url === "virtual:std-path") {
      return {
        format: "module",
        source:
          'export { dirname, join } from "node:path"; export { fileURLToPath as fromFileUrl } from "node:url";',
        shortCircuit: true,
      };
    }
    if (url.endsWith("x7010_fed_hub.ts")) {
      const src = readFileSync(fileURLToPath(url), "utf8").replace(
        "constructor(public map: Map<string, string> = new Map()) {}",
        "map: Map<string, string>; constructor(map: Map<string, string> = new Map()) { this.map = map; }",
      );
      return { format: "module-typescript", source: src, shortCircuit: true };
    }
    if (url.endsWith("x7020_fed_node.ts")) {
      const src = readFileSync(fileURLToPath(url), "utf8")
        .replace(
          "constructor(public path: string) {",
          "path: string; constructor(path: string) {",
        )
        .replace(
          "super(new Map(entries));",
          "super(new Map(entries)); this.path = path;",
        );
      return { format: "module-typescript", source: src, shortCircuit: true };
    }
    return nextLoad(url, context);
  },
});
"""


def main() -> int:
    root = Path.cwd().as_uri() + "/src/"
    code = JS_BODY
    for token, name in [
        ("ROOT_ENVELOPE", "x7000_fed_envelope.ts"),
        ("ROOT_HUB", "x7010_fed_hub.ts"),
        ("ROOT_WARRANT", "x7040_fed_warrant.ts"),
    ]:
        code = code.replace(token, json.dumps(root + name))

    if shutil.which("deno"):
        cmd = ["deno", "eval", code]
    elif shutil.which("node"):
        cmd = ["node", "--input-type=module", "-e", NODE_SHIM + code]
    else:
        print("ERROR neither deno nor node found on PATH", file=sys.stderr)
        return 2

    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0 or not p.stdout.strip():
        print(p.stdout + p.stderr, file=sys.stderr)
        return 2

    res = json.loads(p.stdout.strip().splitlines()[-1])
    if res["ok"]:
        print("ok F1 round export ignores non-reference extra body fields")
        return 0
    print(
        "FAIL F1 round export follows extra body fields: "
        + "; ".join(res["failures"])
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
