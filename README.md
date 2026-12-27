# RelayProof

**A green test missed a broken import. The previous shift left a 12-byte test that caught it.**

[Open the recorded release desk](https://dewforest.github.io/relayproof/) · [Watch the two-minute demo](https://dewforest.github.io/relayproof/RelayProof.mp4) · [Read the jury deck](https://dewforest.github.io/relayproof/RelayProof.pdf) · [Read the audit](evidence/audit.md) · [Inspect the trace data](evidence/trace.js)

Atlas-107 can import an ordinary row. Give it the single name `"Lake, Mia"` and it creates two columns. A support agent saved this failing input in Meko. QA retrieved it after a restart and tested a new build. The release agent put Atlas-107 on hold. Atlas-108 preserved the same name and entered the local staging queue.

[![Atlas-107 passed the smoke test and failed the customer replay.](evidence/decision.png)](https://dewforest.github.io/relayproof/#Atlas-107)

## Explain one decision

Open [index.html](index.html) in a browser from the downloaded repository. The interactive recording works offline. All customers, importers and releases are synthetic. Each recorded probe, local model classification, Meko call and queue write ran on a real machine.

1. Select **Before handoff**. With no eligible report yet, the rule requests human review.
2. Select **With Meko history → Source**. Compare the original three-row example with the single field left after reduction. The 12 bytes include quotes and a newline.
3. Open **Trace** for the agent conversations, MCP calls and timings. **Model** exposes the prompt and one-token recommendation. The agent proposed review. A failed test required a hold.
4. Select **Compare fixed Atlas-108**. Then open [Kite-210](index.html#Kite-210) to see why a report about a retired importer cannot clear a new one.
5. Step through [Recovery](index.html#recovery). The worker exited after committing. A new worker found the same evidence and inserted zero additional rows.

## Test your own importer

Only Python 3.11+ is needed for the CLI below. The importer command is a program you trust. It receives UTF-8 CSV on standard input and writes a JSON array of rows of strings on standard output. RelayProof runs it first with an ordinary row, then with a saved failure if exactly one current report matches. It prints both outcomes. These commands exercise the included importer.

```sh
python3 -m relayproof check Atlas -- python3 relayproof/importer.py standard
python3 -m relayproof check Atlas -- python3 relayproof/importer.py split
python3 -m relayproof check Kite -- python3 relayproof/importer.py standard
```

The examples return **0** for stage, **2** for hold and **3** for manual review, respectively. An execution error or malformed output also fails the command. Replace the command after `--` with your adapter. Choose Atlas for quoted commas, Finch for empty fields, Cove for embedded quotes or Vale for multiline cells.

Use this as a regression check in CI. Other defects can survive. Atlas-110 passes its quoted-comma test even though it drops empty fields. The staging queue is local and has no deployment connection.

## What changed with memory?

The same 14 candidates ran twice. The control run queried the same Meko datapack before support supplied any incident records. The second run followed five support conversations and a restart of Meko. Both used the same model and policy. The evaluator opened a [separate answer key](tests/key.json) after execution.

| Decision source | Matches out of 14 | Incorrect stages | Reviews |
|---|---:|---:|---:|
| Ordinary smoke result alone, calculated | 8 | 6 | 0 |
| Rule before handoff | 4 | 0 | 11 |
| Model proposal after handoff | 9 | 0 | 6 |
| Rule after handoff | 14 | 0 | 1 |

The reduction in manual reviews came from replaying evidence. The model suggested review on five builds with failing customer replays. The guard changed all five to hold. A preliminary prompt with bare action names returned review for every candidate. The recorded run spells out the condition behind each option. This is a controlled regression suite on known cases. Its labels measure conformance to the stated policy, with no claim of general model accuracy.

## Verify the published evidence

```sh
python3 -m unittest discover -s tests -v
python3 -m relayproof verify
python3 -m relayproof audit
```

Verification hashes all 33 exported artifacts, reruns the importer probes as child processes, reconciles the decisions with the saved policy, checks retrieval counts against Meko’s log and matches each committed intent with the PostgreSQL readback. These commands need no model, server or credentials. The PGlite integration test activates when the Node dependency is installed.

## How it works

| Participant | Evidence it reads | What it leaves in Meko |
|---|---|---|
| Policy editor | The versioned staging rule | A document indexed through the local knowledge upload API |
| Support agent | A synthetic report and executable buggy importer | A model-selected probe, row and field reduction attempts, clean control, learning and verified memory update |
| QA agent | A build identifier, current service scope and Meko search results | A content-addressed receipt and a memory pointing to its hash |
| Release agent | The matching QA memory, artifact bytes and retrieved knowledge | A model recommendation, policy explanation, intended queue row and final acknowledgement |

The agents have separate Meko identities and conversations. Two model-backed roles use the same local Qwen weights with different prompts. QA and the policy editor use deterministic tools. A model selects the first reproduction probe. The agent only saves a failure it observes and can cross-check against a clean reader. A reference copy of the release rule guards model suggestions.

**Meko** owns the shared context. The harness creates a fresh datapack through [the official local MCP interface](https://github.com/yugabyte/meko/blob/meko-v1.20261215.0/src/meko/docs/api.md), uploads the rule by a local one-use ticket, and uses filtered searches for service, edition and experiment arm. The public trace is reconstructed from the native datapack export. It retains the tool log, agent turns, memory revisions and original artifact bytes in canonical JSON. Generated identifiers, embeddings, private paths, tickets and credentials are omitted. Model token counts and wall-clock times come from our local instrumentation. Meko reports its own server timings in integer milliseconds.

**PostgreSQL** runs separately through [PGlite](https://pglite.dev/) in a temporary directory. The release agent saves the intended build, action and artifact hash in Meko before asking the queue worker to insert. On the first build the worker closes the database and deliberately exits with code 75 before acknowledging. A fresh client opens the same conversation, reads the saved intent, restarts the worker and tries again. The primary key prevents a second insert. A mismatching action or proof fails the operation.

The recorded run used Meko 1.20261215.0, PostgreSQL 19.0, 62 conversations, 340 MCP calls in the project datapack and 79 importer executions. Its 33 local classifications consumed 4,138 prompt tokens and selected 33 single-token answers. The [audit](evidence/audit.md) breaks down each tool. The demo presents a static trace viewer built for this project. The run uses no managed cloud database, hosted model or Meko Cloud account.

## Reproduce the complete run

The tested full environment was an Apple Silicon Mac with Python 3.12 and Node 22. Install the pinned dependencies in an isolated environment. The [Meko release](https://github.com/yugabyte/meko/releases/tag/meko-v1.20261215.0) includes the local embedding model. The [Qwen weights](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct/tree/2e1fd397ee46e1388853d2af2c993145b0f1098a) require several GB of disk space. Setup downloads public packages. Execution uses only local processes.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
npm ci --ignore-scripts --no-audit --no-fund
mkdir -p .runtime/meko
curl -fL https://github.com/yugabyte/meko/releases/download/meko-v1.20261215.0/meko-1.20261215.0-darwin-arm64.tar.gz -o .runtime/meko.tar.gz
echo 'dc5f282879e5ecf0d375a3078758e1d242d9b2dfcbd9f1b9d4d79b498401ba6b  .runtime/meko.tar.gz' | shasum -a 256 -c -
tar -xzf .runtime/meko.tar.gz --strip-components 1 -C .runtime/meko
hf download Qwen/Qwen2.5-Coder-1.5B-Instruct --revision 2e1fd397ee46e1388853d2af2c993145b0f1098a --local-dir .runtime/qwen
```

The following commands leave the published recording intact.

```sh
python -m unittest discover -s tests -v
python -m relayproof run --meko .runtime/meko/bin/meko --weights .runtime/qwen \
  --model-label Qwen2.5-Coder-1.5B-Instruct > .runtime/trace.js
python -m relayproof verify .runtime/trace.js
python -m relayproof audit .runtime/trace.js
```

To view a new run in a scratch checkout, copy the validated trace into `evidence/trace.js`, then run `python -m relayproof scores > evidence/scores.js` and `python -m relayproof audit > evidence/audit.md`. Reload the page. Latency measurements and the hashes of receipts containing them will vary.

The harness starts a disposable loopback-only Meko server with an empty profile. It disables telemetry, web UI, auto-update and system keychain use. Its temporary data routes are unauthenticated on localhost so other programs on the machine can access the synthetic fixtures during execution. Use a trusted single-user environment and keep private data out of this lab. Both databases are removed when the run finishes. If a system temp path is too deep for Unix sockets, pass `--temp` with an existing short directory.

## Project

Built for [ContextCon](https://www.hackerearth.com/lp/challenges/contextcon), Challenge 07, Show Your Work. Development used AI coding assistance. The runtime uses local model inference and explicit, auditable test outcomes.

[MIT license](LICENSE). External runtimes and weights are downloaded separately under their own licenses.
