# RelayProof audit

Fourteen synthetic release candidates ran through local CLI processes. Only the shared arm wrote to the local staging queue.

Meko 1.20261215.0 recorded 340 MCP calls in the RelayProof datapack. The readback from embedded PostgreSQL 19.0 contains 14 distinct rows.

| Method | Matches | Staged against key | Review requests |
|---|---:|---:|---:|
| Smoke only · calculated | 8/14 | 6 | 0 |
| Rule before support history | 4/14 | 0 | 11 |
| Model proposal with history | 9/14 | 0 | 6 |
| Rule with history | 14/14 | 0 | 1 |

The hand-authored key is read only at scoring time. These are controlled cases. Agreement measures this rule on these releases and does not estimate performance on other data.

| Build | Key | Smoke only | Cold | Model | Final |
|---|---|---|---|---|---|
| Atlas-107 | hold | stage | review | review | hold |
| Atlas-108 | stage | stage | review | stage | stage |
| Finch-244 | stage | stage | review | stage | stage |
| Cove-151 | hold | stage | review | review | hold |
| Vale-392 | hold | stage | review | review | hold |
| Atlas-109 | hold | hold | hold | hold | hold |
| Cove-152 | stage | stage | review | stage | stage |
| Vale-393 | stage | stage | review | stage | stage |
| Finch-245 | hold | stage | review | review | hold |
| Kite-210 | review | stage | review | review | review |
| Finch-246 | hold | hold | hold | hold | hold |
| Cove-153 | hold | stage | review | review | hold |
| Vale-394 | hold | hold | hold | hold | hold |
| Atlas-110 | stage | stage | review | stage | stage |

## Cost and recovery

33 constrained local classifications consumed 4,138 prompt tokens and 33 one-token choices. The local model readouts include both arms and support triage. No paid API was invoked.

The Atlas-107 worker committed and exited 75 before acknowledging. A fresh client read the intent from Meko. The restarted queue found the same action and proof. Its retry inserted zero rows.

## Native MCP call log

| Tool | Count | Server ms |
|---|---:|---:|
| `artifact_get` | 41 | 0 |
| `artifact_put` | 33 | 0 |
| `context_search` | 28 | 450 |
| `conversation_add_message` | 76 | 2 |
| `conversation_create` | 63 | 4 |
| `conversation_get` | 1 | 0 |
| `datapack_create` | 1 | 0 |
| `knowledgebase_document_status` | 2 | 0 |
| `knowledgebase_search` | 28 | 200 |
| `knowledgebase_upload_document` | 1 | 0 |
| `memory_add` | 33 | 106 |
| `memory_search` | 28 | 257 |
| `memory_update` | 5 | 78 |

Durations come from the official call log in integer milliseconds. Model and CLI times are separate wall-clock measurements. The initial conversation in Meko’s default datapack is outside this export.
