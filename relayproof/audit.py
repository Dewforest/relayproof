"""Produce a public, replayable projection of a native Meko datapack export."""

from collections import Counter
import json
from pathlib import Path

from .cases import BUILDS, ISSUES, SMOKE
from .meko import canonical, sha
from .policy import POLICY, decide
from .probes import probe

ROOT = Path(__file__).resolve().parent.parent
PREFIX = "globalThis.RELAY_PROOF="
RECORDING = ROOT / "evidence" / "trace.js"


def project(raw, rows, meko, pg, model):
    sessions = {}
    names = {}
    for s in raw["conversations"]:
        names[s["id"]] = s["title"]
        sessions[s["title"]] = dict(agent=s["agent_id"], turns=[
            {k: t[k] for k in ("input", "output", "reasoning", "metadata")}
            for t in s["turns"]
        ])
    calls = []
    for c in raw["calls"]:
        name = names.get(c["conversation_id"])
        if not name:
            if c["tool"] != "datapack_create":
                raise ValueError(f"Unlinked Meko tool {c['tool']}")
            name = "Open the release lab"
        call = {k: c[k] for k in ("tool", "ms", "ok", "kb_n", "memory_n", "conversation_n")}
        calls.append(dict(session=name, **call))
    history = []
    for m in raw["memories"]:
        history.append(dict(
            session=names[m["conversation_id"]], text=m["text"],
            events=[dict(action=e["action"], value=e["new_value"]) for e in m["history"]],
        ))
    return dict(
        schema=1, meko=meko, postgres=pg, model=model, counts=raw["counts"],
        sessions=sessions, calls=calls, artifacts=raw["artifacts"], memories=history,
        rule_sha=raw["knowledge"][0]["sha256"], queue=rows,
        order=[b.key for b in BUILDS],
    )


def read_recording(path=RECORDING):
    text = path.read_text(encoding="utf-8").strip()
    if not text.startswith(PREFIX) or not text.endswith(";"):
        raise ValueError("Invalid RelayProof recording")
    return json.loads(text[len(PREFIX):-1])


def check(condition, cause):
    if not condition:
        raise ValueError(cause)


def check_run(run, mode, inputs, execute):
    from .probes import encode
    check(run["mode"] == mode and run["expected"] == inputs and run["csv"] == encode(inputs),
          "Probe input changed")
    check(run["passed"] == (run["expected"] == run["actual"]), "Incorrect probe verdict")
    if execute:
        result = probe(mode, inputs)
        check(result["actual"] == run["actual"], "Probe no longer reproduces")


def validate(data, execute=False):
    """Reconcile decisions with the artifacts, tool log and SQL readback."""
    sessions, artifacts = data["sessions"], data["artifacts"]
    check(data["schema"] == 1 and data["rule_sha"] == sha(POLICY.encode()), "Unverified policy")
    check(data["order"] == [b.key for b in BUILDS], "Incomplete set of builds")
    check(all(c["ok"] for c in data["calls"]), "Meko reported a tool failure")
    for name, items in {"calls": data["calls"], "artifacts": artifacts, "conversations": sessions,
                        "memories": data["memories"]}.items():
        check(data["counts"][name] == len(items), f"Incomplete {name}")
    for k, v in artifacts.items():
        check(sha(canonical(v)) == k, "Artifact bytes changed")
    for t in sessions.values():
        for turn in t["turns"]:
            m = turn["metadata"].get("model")
            if m:
                check(max(m["scores"], key=m["scores"].get) == m["choice"], "Bad model readout")
    for issue in ISSUES:
        turn = sessions[f"Report {issue.service}"]["turns"][0]
        saved = artifacts[turn["metadata"]["evidence"]]
        check(saved["ticket"] == issue.message and saved["triage"] == turn["metadata"]["model"],
              "Wrong report")
        history = [item for item in data["memories"] if item["session"] == f"Report {issue.service}"]
        check(len(history) == 1, "Incident is missing its memory")
        events = history[0]["events"]
        check([e["action"] for e in events] == ["ADD", "UPDATE"]
              and events[-1]["value"] == history[0]["text"], "Memory history inconsistent")
        p = saved["proof"]
        for run in p["runs"]:
            check_run(run, issue.broken, run["expected"], execute)
        check(p["minimal"] in p["runs"] and not p["minimal"]["passed"], "No failing example")
        check_run(p["control"], "standard", p["minimal"]["expected"], execute)
        check(p["control"]["passed"], "A clean parser failed")
    committed = []
    for build in BUILDS:
        for arm in ("cold", "shared"):
            name = f"Gate {arm} {build.key}"
            calls = [c["tool"] for c in data["calls"] if c["session"] == name]
            check({"memory_search", "artifact_get", "knowledgebase_search",
                   "conversation_add_message"} <= set(calls), "Missing release trace")
            turns = sessions[name]["turns"]
            t = turns[0]
            f = t["metadata"]
            intent = f["intent"]
            proof = intent["proof"]
            qa = sessions[f"Probe {arm} {build.key}"]["turns"][0]
            check(proof == qa["metadata"]["receipt"], "Release used a different receipt")
            r = artifacts[proof]
            check(r["arm"] == arm and r["build"] == build.key, "Wrong receipt scope")
            check_run(r["smoke"], build.mode, SMOKE, execute)
            query = dict(service=build.service, family="current", kind="incident")
            check(r["filters"] == query, "Wrong incident filters")
            probe_calls = [c for c in data["calls"] if c["session"] == f"Probe {arm} {build.key}"
                           and c["tool"] == "context_search"]
            check(len(probe_calls) == 1 and probe_calls[0]["memory_n"] == r["matches"],
                  "Search result count disagrees with Meko")
            if r["evidence"]:
                e = artifacts[r["evidence"]]
                check(arm == "shared" and e["family"] == "current" and e["service"] == build.service,
                      "Cross-edition or cross-service evidence")
                check(r["evidence"] == sessions[f"Report {build.service}"]["turns"][0]["metadata"]["evidence"],
                      "Receipt does not link to the support artifact")
                check(e["proof"]["minimal"]["csv"] == r["replay"]["csv"], "Different replay bytes")
                check_run(r["replay"], build.mode, e["proof"]["minimal"]["expected"], execute)
            else:
                check(r["replay"] is None, "Replay without evidence")
            check(f["rule"] == POLICY, "Wrong policy text")
            answer = decide(r["smoke"], r["replay"], f["rule"])
            check(answer == (t["output"], t["reasoning"], f["remedy"]), "Incorrect explanation")
            check(intent == dict(build=build.key, action=answer[0], proof=proof), "Wrong intent")
            if arm == "shared":
                ack = turns[1]["metadata"]
                check(ack["result"]["row"] == intent, "Queue and trace disagree")
                recovery = build == BUILDS[0]
                check(ack["result"]["inserted"] == (not recovery), "Duplicate write")
                if recovery:
                    check(ack.get("exit") == 75 and "conversation_get" in calls, "Missing recovery")
                committed.append(intent)
    check(sorted(committed, key=lambda r: r["build"]) == data["queue"], "Queue reconciliation failed")


def score(data, key_file=ROOT / "tests" / "key.json"):
    labels = json.loads(key_file.read_text())
    check(set(labels) == set(data["order"]), "Key does not cover all builds")
    rows = []
    for build in data["order"]:
        before, after = [data["sessions"][f"Gate {arm} {build}"]["turns"][0]
                         for arm in ("cold", "shared")]
        receipt = data["artifacts"][after["metadata"]["intent"]["proof"]]
        smoke = "stage" if receipt["smoke"]["passed"] else "hold"
        rows.append(dict(build=build, key=labels[build], smoke=smoke, cold=before["output"],
                         model=after["metadata"]["model"]["choice"], shared=after["output"]))
    return rows


def audit(data):
    rows = score(data)
    models = [turn["metadata"]["model"] for s in data["sessions"].values()
              for turn in s["turns"] if turn["metadata"].get("model")]
    lines = [
        "# RelayProof audit", "",
        "Fourteen synthetic release candidates ran through local CLI processes. "
        "Only the shared arm wrote to the local staging queue.", "",
        f"Meko {data['meko']} recorded {len(data['calls'])} MCP calls in the RelayProof datapack. "
        f"The readback from embedded PostgreSQL {data['postgres']} contains {len(data['queue'])} distinct rows.", "",
        "| Method | Matches | Staged against key | Review requests |",
        "|---|---:|---:|---:|",
    ]
    for kind, title in [("smoke", "Smoke only · calculated"), ("cold", "Rule before support history"),
                        ("model", "Model proposal with history"), ("shared", "Rule with history")]:
        ok = sum(r[kind] == r["key"] for r in rows)
        bad = sum(r[kind] == "stage" and r["key"] != "stage" for r in rows)
        review = sum(r[kind] == "review" for r in rows)
        lines.append(f"| {title} | {ok}/{len(rows)} | {bad} | {review} |")
    lines += ["", "The hand-authored key is read only at scoring time. These are controlled cases. "
              "Agreement measures this rule on these releases and does not estimate performance on other data.", "",
              "| Build | Key | Smoke only | Cold | Model | Final |",
              "|---|---|---|---|---|---|"]
    for r in rows:
        lines.append("| " + " | ".join(r.values()) + " |")
    lines += ["", "## Cost and recovery", "",
              f"{len(models)} constrained local classifications consumed "
              f"{sum(m['input_tokens'] for m in models):,} prompt tokens and "
              f"{sum(m['output_tokens'] for m in models)} one-token choices. "
              "The local model readouts include both arms and support triage. No paid API was invoked.",
              "", "The Atlas-107 worker committed and exited 75 before acknowledging. A fresh client "
              "read the intent from Meko. The restarted queue found the same action and proof. "
              "Its retry inserted zero rows.", "", "## Native MCP call log", "",
              "| Tool | Count | Server ms |", "|---|---:|---:|"]
    for name, count in sorted(Counter(c["tool"] for c in data["calls"]).items()):
        elapsed = sum(c["ms"] for c in data["calls"] if c["tool"] == name)
        lines.append(f"| `{name}` | {count} | {elapsed} |")
    lines += ["", "Durations come from the official call log in integer milliseconds. "
              "Model and CLI times are separate wall-clock measurements. "
              "The initial conversation in Meko’s default datapack is outside this export."]
    return "\n".join(lines)
