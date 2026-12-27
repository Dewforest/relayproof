import { createInterface } from "node:readline";

import { PGlite } from "@electric-sql/pglite";
const db = new PGlite(process.argv[2]);
await db.exec(`
  CREATE TABLE IF NOT EXISTS release_queue(
    build TEXT PRIMARY KEY,
    action TEXT NOT NULL CHECK (action IN ('stage','hold','review')),
    proof TEXT NOT NULL CHECK (length(proof) = 64)
  )
`);
const output = obj => process.stdout.write(JSON.stringify(obj) + "\n");
output((await db.query("SELECT current_setting('server_version') AS version")).rows[0]);

for await (const line of createInterface({ input: process.stdin })) {
  const req = JSON.parse(line);
  if (req.audit) {
    output((await db.query("SELECT * FROM release_queue ORDER BY build")).rows);
    continue;
  }
  const {build, action, proof} = req.intent;
  const result = await db.query(
    "INSERT INTO release_queue VALUES ($1,$2,$3) ON CONFLICT(build) DO NOTHING RETURNING build",
    [build, action, proof]);
  if (req.interrupt) {
    // Fault injection: commit is durable, but no response reaches the dispatcher.
    await db.close();
    process.exit(75);
  }
  const rows = (await db.query("SELECT * FROM release_queue WHERE build = $1", [build])).rows;
  if (rows.length !== 1 || rows[0].action !== action || rows[0].proof !== proof) {
    output({ conflict: true });
    continue;
  }
  output({ inserted: result.rows.length === 1, row: rows[0] });
}
await db.close();
