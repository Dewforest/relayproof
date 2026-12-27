"""Agent boundaries pass build identity only. Meko carries the evidence."""

from .cases import SMOKE
from .meko import Session
from .policy import POLICY, decide
from .probes import probe, reduce_failure


def support(server, model, issue):
    tags = dict(service=issue.service, family=issue.family, kind="incident")
    agent = Session(server, "support", f"Report {issue.service}", **tags)
    triage = model.triage(issue.message)
    proof = reduce_failure(issue.broken, triage["choice"])
    record = dict(**tags, ticket=issue.message, triage=triage, proof=proof)
    digest = agent.save("example.json", record)
    short = proof["minimal"]
    first = f"{issue.service} CSV importer replay. {issue.message}"
    memory = agent.call("memory_add", text=first, metadata=dict(**tags, digest=digest))
    note = f"Reproduced with {len(short['csv'].encode())} bytes. The reference reader passes."
    agent.call("memory_update", memory_id=memory["results"][0]["id"], text=f"{first} {note}")
    agent.record(issue.message, f"Keep a regression test for {proof['kind']}.", note,
                 evidence=digest, model=triage, probes=len(proof["runs"]) + 1)


def inspect_build(server, build, arm):
    key = build.key
    qa = Session(server, "qa", f"Probe {arm} {key}", arm=arm, build=key)
    tags = dict(service=build.service, family="current", kind="incident")
    query = f"{build.service} CSV importer replay. Reproduced with a customer example."
    results = qa.call("context_search", query=query, filters=tags, limit=3)["results"]
    hits = results["memory"]
    if hits is None:
        raise RuntimeError("Meko memory search unavailable")
    smoke = probe(build.mode, SMOKE)
    replay = evidence = note = None
    # Ambiguous evidence requires a person. Never choose by similarity alone.
    if len(hits) == 1:
        note = hits[0]["memory"]
        evidence = hits[0]["metadata"]["digest"]
        packet = qa.read(evidence)
        if not all(packet[k] == v for k, v in tags.items()):
            raise ValueError("A witness from a different importer reached QA")
        replay = probe(build.mode, packet["proof"]["minimal"]["expected"])
        if replay["csv"] != packet["proof"]["minimal"]["csv"]:
            raise ValueError("Replay changed the input bytes")
    receipt = dict(build=key, arm=arm, smoke=smoke, replay=replay, evidence=evidence,
                   query=query, filters=tags, matches=len(hits), learning=note)
    digest = qa.save("receipt.json", receipt)
    qa.call("memory_add", text=f"{key} {arm} CSV importer staging QA receipt ready.",
            metadata=dict(build=key, arm=arm, kind="receipt", digest=digest))
    state = "no eligible witness" if not replay else "matched" if replay["passed"] else "changed data"
    qa.record(f"Run the import checks for {key}.", f"Customer replay: {state}.",
              f"Found {len(hits)} current reports for {build.service}.", receipt=digest)


def release(server, model, key, arm, queue=None, interrupt=False):
    name = f"Gate {arm} {key}"

    def chair():
        return Session(server, "release", name, arm=arm, build=key)

    agent = chair()
    filters = dict(build=key, arm=arm, kind="receipt")
    hits = agent.call("memory_search", query=f"{key} {arm} CSV importer staging QA receipt ready.",
                      filters=filters)["results"]
    if len(hits) != 1:
        raise ValueError(f"{key} needs exactly one QA receipt")
    digest = hits[0]["metadata"]["digest"]
    receipt = agent.read(digest)
    if (receipt["build"], receipt["arm"]) != (key, arm):
        raise ValueError("QA receipt mismatch")
    refs = agent.call("knowledgebase_search", query="CSV staging rule 7", limit=1)["results"]
    rule = refs[0]["chunk_text"].strip() if refs else ""
    proposal = model.release(rule, receipt["smoke"], receipt["replay"])
    action, why, remedy = decide(receipt["smoke"], receipt["replay"], rule)
    intent = dict(build=key, action=action, proof=digest)
    agent.record(f"May {key} enter staging?", action, why, model=proposal, rule=rule,
                 correction=proposal["choice"] != action, intent=intent, remedy=remedy)
    if queue is None:
        return
    result, elapsed = queue.dispatch(intent, interrupt)
    if result is None:
        # A different client can restart from just the session key and the DB.
        agent = chair()
        history = agent.call("conversation_get", include_messages=True)["messages"]
        checkpoint = history[-1]["metadata"]["intent"]
        if checkpoint["build"] != key:
            raise ValueError("Wrong recovery checkpoint")
        queue.start()
        result, retry = queue.dispatch(checkpoint, False)
        agent.record("Recover after the queue worker exited before acknowledgement.",
                     "Confirmed the existing row." if not result["inserted"] else "Inserted a missing row.",
                     "The action and evidence hash match the saved checkpoint.",
                     exit=75, write_ms=elapsed, retry_ms=retry, result=result)
    else:
        agent.record("Record the decision in the local queue.", "Saved one row.",
                     "The database returned the requested build and evidence hash.",
                     write_ms=elapsed, result=result)


def run(server, model, queue, builds, issues):
    server.start()
    server.provision()
    editor = Session(server, "editor", "Publish staging rule", kind="policy")
    editor.teach(POLICY)
    editor.record("Publish the team staging rule.", POLICY, "The document is indexed.")
    print(f"Meko {server.version} • PostgreSQL {queue.version}", flush=True)
    for build in builds:
        inspect_build(server, build, "cold")
        release(server, model, build.key, "cold")
    print("Control complete. No incidents in the datapack yet.", flush=True)
    for ticket in issues:
        support(server, model, ticket)
    server.stop()
    server.start()
    print("Restarted the Meko server. Loading reports from disk.", flush=True)
    for i, build in enumerate(builds):
        inspect_build(server, build, "shared")
        release(server, model, build.key, "shared", queue, interrupt=i == 0)
        print(f"{build.key} recorded", flush=True)
    return server.export(), queue.send(audit=True)
