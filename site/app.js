"use strict";

const {sessions, calls, artifacts, order, queue, model, meko, postgres} = RELAY_PROOF;
const scores = RELAY_SCORES;
const app = document.querySelector("#app");
const dialog = document.querySelector("#detail");
const inspector = document.querySelector("#inspector");
const labels = {hold: "Hold", stage: "Stage", review: "Review"};
const glyph = {hold: "Ⅱ", stage: "✓", review: "?"};
const esc = value => String(value).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const json = data => esc(JSON.stringify(data, null, 2));
const flag = (action, label = labels[action], large = false) =>
  `<span class="flag ${action} ${large ? "large" : ""}"><i aria-hidden="true">${glyph[action]}</i>${esc(label)}</span>`;
const count = (method, pred) => scores.filter(s => pred(s[method], s.key)).length;
const reviews = method => count(method, a => a === "review");
const risky = method => count(method, (a, k) => a === "stage" && k !== "stage");
const badge = (run, name) => !run ? flag("review", name + " missing") :
  run.passed ? flag("stage", name + " passed") : flag("hold", name + " failed");
const dataLink = (key, text) => `<button class="link" data-open="${key}">${text}</button>`;
const selected = value => value ? 'aria-current="page"' : "";
let filter = "all";
let active = null;
let lastBuild = order[0];

function readBuild(key, arm="shared") {
  const name = `Gate ${arm} ${key}`;
  const [turn, ack] = sessions[name].turns;
  const fact = turn.metadata;
  const receipt = artifacts[fact.intent.proof];
  const witness = artifacts[receipt.evidence];
  const support = witness ? "Report " + witness.service : "";
  const qa = `Probe ${arm} ${key}`;
  return {key, arm, name, turn, ack, fact, receipt, witness, support, qa};
}

function queuePanel(key) {
  const items = scores.filter(s => filter === "all" || s.shared === filter);
  return `<aside class="aside panel" aria-label="Release queue">
    <div class="row"><h2>Releases <small>${items.length}</small></h2>
      <select id="filter" aria-label="Final decision filter">
        ${Object.entries({all: "All", ...labels}).map(([k,v]) =>
          `<option value="${k}" ${filter===k ? "selected" : ""}>${v}</option>`).join("")}
      </select>
    </div>
    ${items.map(({build, shared})=> `<a class="item" ${selected(key===build)} href="#${build}"><span>${build}</span>${flag(shared)}</a>`).join("")}
  </aside>
  <label class="mobile">Releases <select id="build">
    ${scores.map(s=>`<option value="${s.build}" ${s.build===key?"selected":""}>${s.build} · ${labels[s.shared]}</option>`).join("")}
  </select></label>`;
}

function cells(rows) {
  return rows.map(row => `<div class="gridrow">${row.length ?
    row.map(c=>`<div class="cell">${c === "" ? "<em>Empty field</em>" : esc(c)}</div>`).join("") :
    '<div class="cell"><em>No fields</em></div>'}</div>`).join("");
}

function compare(run, smoke) {
  const csv = run.csv.replace(/\n$/, "").replaceAll("\n", "↵");
  return `<div class="proofbox">
    <div class="row">
      <div class="row flow"><h3>${smoke?"Smoke input":"Saved CSV"}</h3><code>${esc(csv)}</code></div>
      <small>${new TextEncoder().encode(run.csv).length} bytes · ${run.ms} ms</small>
    </div>
    <div class="comparison">
      <div><h3>Expected</h3>${cells(run.expected)}</div>
      <div class="${run.passed?"fine":"diff"}"><h3>Imported by ${active.key}</h3>${cells(run.actual)}</div>
    </div>
  </div>`;
}

function timeline(n, title, text, src, inspect) {
  return `<div class="trace">
    <div class="role">${n}</div>
    <div class="copy"><h3>${title}</h3><p>${esc(text)}</p></div>
    ${inspect ? dataLink(inspect, src) : `<small>${src}</small>`}
  </div>`;
}

function showDecision(build, arm) {
  active = readBuild(build,arm);
  const {turn, ack, fact, receipt, witness} = active;
  const {smoke, replay} = receipt;
  const cold = arm==="cold";
  const reason = !smoke.passed ? turn.reasoning : !replay ?
    (cold ? "Support has not handed over a test case yet." : "The only report belongs to a retired importer.") :
    !replay.passed && witness.proof.kind==="comma" ? "One customer name became two fields." : turn.reasoning;
  const next = scores.find(s => s.build.split("-")[0] === build.split("-")[0] &&
    s.shared==="stage" && readBuild(s.build).receipt.smoke.mode==="standard");
  const match = !cold && turn.output==="hold" && next;
  const log = calls.filter(c => [active.support,active.qa,active.name].includes(c.session));
  const receiptBytes = replay ? new TextEncoder().encode(replay.csv).length : 0;
  app.innerHTML = `<div class="desk">${queuePanel(build)}<section class="detail" aria-label="Selected decision">
    <div class="panel overview">
      <div class="row titleline">
        <div class="row flow"><h1>${build}</h1>${flag(turn.output, labels[turn.output], true)}</div>
        <div class="switch" aria-label="Experiment arm">
          <a href="#${build}/cold" ${selected(cold)}>Before handoff</a>
          <a href="#${build}" ${selected(!cold)}>With Meko history</a>
        </div>
      </div>
      <p class="reason">${esc(reason)}</p>
      <p class="muted">${esc(fact.remedy)}</p>
      <div class="checks">${badge(smoke,"Smoke test")}${badge(replay,"Customer replay")}${dataLink("rule","Read rule 7 ↗")}</div>
      ${!smoke.passed ? compare(smoke,true) : replay ? compare(replay,false) :
        `<div class="emptycase">${cold ? "The control run found no support history. The same staging rule asks a person to review this build." :
        "The old report cannot prove this edition works. QA requires a matching report from the current importer."}</div>`}
      <div class="actionline"><span>${cold ? "Control run · No queue write" :
        `Local staging queue · <strong>${labels[turn.output]}</strong> · 1 verified row`}</span>
        ${match?`<a class="link" href="#${next.build}">Compare fixed ${next.build} →</a>` :
          cold?`<a class="link" href="#${build}">See the handoff →</a>`:
          `<a class="link" href="#audit">Compare all builds →</a>`}
      </div>
    </div>
    <div class="panel handoff">
      <div class="row"><h2>How the team decided</h2><button class="outline" data-open="trace">Trace · ${log.length} calls ↗</button></div>
      ${witness?timeline("01","Support saved a failing example",witness.ticket,"Source ↗","source") :
          timeline("01","QA searched prior reports",cold?"This run preceded the support shift.":"No current report matched this service.","Search ↗","source")}
      ${timeline("02",replay?"QA reran the original bytes":"QA checked the ordinary row",
        replay?`Meko returned the ${receiptBytes}-byte example. ${replay.passed?"This build preserved every field.":"This build changed the data."}`:
        `The smoke test ${smoke.passed?"passed":"failed"}. No eligible example was available.`,"Receipt ↗","receipt")}
      ${timeline("03",fact.correction?"The rule overrode the model":"The release check agreed with the model",
        `The model proposed ${labels[fact.model.choice]}. Rule 7 requires ${labels[turn.output]}.`,
        "Model ↗","model")}
      ${ack?.metadata.exit ? `<div class="actionline"><span>Worker stopped after commit. The retry found the same row.</span>
        <a class="link" href="#recovery">Replay recovery →</a></div>` : ""}
    </div>
  </section></div>`;
  document.querySelector("#filter").onchange = e => {
    filter = e.target.value;
    const item = scores.find(s => filter === "all" || s.shared===filter);
    if (filter === "all" || scores.find(s=>s.build===build).shared===filter) showDecision(build, arm);
    else location.hash=item.build;
  };
  document.querySelector("#build").onchange=e=>location.hash=e.target.value;
}

function nativeTable(entries) {
  return `<div class="table"><table><thead><tr><th>Meko tool</th><th>Results</th><th>ms</th></tr></thead><tbody>
    ${entries.map(c=>`<tr><td>${esc(c.tool)}</td><td>${c.memory_n+c.kb_n+c.conversation_n || (c.ok?"OK":"Error")}</td><td>${c.ms}</td></tr>`).join("")}
  </tbody></table></div>`;
}

function inspect(type) {
  const {name, turn, ack, fact, receipt, witness, support, qa} = active;
  let html;
  if(type==="source"){
    const memory = RELAY_PROOF.memories.find(m=>m.session===support);
    html=witness ? `<h2>Support report</h2><p>${esc(witness.ticket)}</p>
      <h3>Before reduction</h3><pre>${esc(witness.proof.original.csv)}</pre>
      <h3>Smallest example found</h3>${compare(witness.proof.minimal,false).replace("Imported by "+active.key,"Original failure")}
      <p>The clean reference reader preserved the same bytes. QA later reran them against this build.</p>
      <h3>Memory history</h3>${memory.events.map(e=>`<p>${esc(e.action)} · ${esc(e.value)}</p>`).join("")}
      <details><summary>All reduction probes</summary><pre>${json(witness.proof.runs)}</pre></details>` :
      `<h2>Scope of the search</h2><p>${esc(receipt.query)}</p><pre>${json(receipt.filters)}</pre><p>${receipt.matches} matching memories</p>`;
  } else if(type==="rule") {
    html=`<h2>Staging rule 7</h2><p>${esc(fact.rule)}</p>
      <h3>Knowledge base</h3><p>Rule text retrieved from the local Meko datapack before the release decision.</p>
      <pre>rule7.txt\nSHA-256\n${RELAY_PROOF.rule_sha}</pre>`;
  } else if(type==="receipt") {
    html=`<h2>QA receipt</h2><p>Meko artifact · SHA-256</p><pre>${fact.intent.proof}</pre>
      <pre>${json(receipt)}</pre>`;
  } else if(type==="model"){
    html=`<h2>Model and rule</h2><p>${esc(model)} · local MLX</p>
      <p>Model proposal <b>${labels[fact.model.choice]}</b> · Rule 7 <b>${labels[turn.output]}</b></p>
      <p>${esc(turn.reasoning)}</p><h3>Prompt</h3><pre>${esc(fact.model.prompt)}</pre>
      <p>${fact.model.input_tokens} input tokens · 1 selected token · ${fact.model.ms} ms</p>
      <h3>Relative weights across the three choices</h3><pre>${json(fact.model.scores)}</pre>
      <small>Single-token local classification. These weights are uncalibrated.</small>`;
  } else {
    html=`<h2>${active.key} trace</h2>
      <p>From Meko’s native call log and conversation export. Durations are server milliseconds.</p>
      ${[support,qa,name].filter(Boolean).map(id=>`<h3>${esc(id)}</h3>
        ${sessions[id].turns.map(t=>`<p>${esc(t.input)}<br><strong>${esc(t.output)}</strong> ${esc(t.reasoning)}</p>`).join("")}
        ${nativeTable(calls.filter(c=>c.session===id))}
        <details><summary>Turn metadata</summary><pre>${json(sessions[id].turns.map(t=>t.metadata))}</pre></details>`).join("")}
      ${ack?`<h3>PostgreSQL readback</h3><pre>${json(queue.find(q=>q.build===active.key))}</pre>`:""}`;
  }
  inspector.innerHTML=html;
  dialog.showModal();
  dialog.scrollTop=0;
}

function showAudit() {
  const models = Object.values(sessions).flatMap(s=>s.turns).map(t=>t.metadata.model).filter(Boolean);
  const correct = method=> count(method,(a,k)=>a===k);
  const overrides = scores.filter(s=>s.shared!==s.model).length;
  const methods = {smoke:"Smoke only (derived)",cold:"Rule before handoff",model:"Model with handoff",shared:"Rule with handoff"};
  app.innerHTML=`<section class="panel page">
    <div class="row"><h1>Release audit</h1><a class="outline" href="evidence/audit.md" download>Download report ↓</a></div>
    <p class="lede">The same ${order.length} synthetic builds ran before and after the support shift. Both runs used the same policy and model. Only the second wrote to the queue.</p>
    <div class="metricline">
      <div class="metric"><b>${reviews("cold")} → ${reviews("shared")}</b><span>Manual reviews after handoff</span></div>
      <div class="metric"><b>${risky("smoke")}</b><span>Wrong releases under smoke alone</span></div>
      <div class="metric"><b>${overrides}</b><span>Model proposals corrected by rule 7</span></div>
    </div>
    <h2>Compared with a separate answer key</h2>
    <div class="table"><table><thead><tr><th>Method</th><th>Matches</th><th>Wrong stages</th><th>Reviews</th></tr></thead>
      <tbody>${Object.entries(methods).map(([key,m])=>`<tr><td>${m}</td><td>${correct(key)} / ${order.length}</td><td>${risky(key)}</td><td>${reviews(key)}</td></tr>`).join("")}</tbody></table></div>
    <p class="muted">The evaluator reads the hand-written key after execution. These numbers describe this small controlled workload. Passing one replay leaves other defects possible.</p>
    <h2>Inspect any decision</h2>
    <div class="table"><table><thead><tr><th>Release</th><th>Smoke only</th><th>Before</th><th>Model</th><th>Final</th><th>Key</th></tr></thead>
      <tbody>${scores.map(s=>`<tr><td><a href="#${s.build}">${s.build} ↗</a></td>
        ${["smoke","cold","model"].map(k=>`<td class="${s[k]===s.key?"":"diff"}">${labels[s[k]]}</td>`).join("")}
        <td>${flag(s.shared)}</td><td>${labels[s.key]}</td></tr>`).join("")}</tbody></table></div>
    <h2>Where the work happened</h2><p class="lede">Meko ${meko} recorded ${calls.length} calls across the project datapack. PostgreSQL ${postgres} returned ${queue.length} rows.
    ${models.length} local model calls used ${models.reduce((n,m)=>n+m.input_tokens,0).toLocaleString("en-US")} prompt tokens and ${models.length} one-token choices.</p>
    <details><summary>View the native tool log</summary>${nativeTable(calls)}</details>
  </section>`;
}

function showRecovery(i) {
  const {ack, fact, key} = readBuild(order[0]);
  const m = ack.metadata;
  const steps = [
    ["Checkpoint", "Save the decision first", "The release agent saved the chosen action and the QA receipt hash in a Meko conversation.", `${key}  /  ${fact.intent.action.toUpperCase()}\nconversation_add_message\nproof  ${fact.intent.proof.slice(0,16)}…`],
    ["Interruption", "The worker stopped after commit", "The test deliberately ended the queue process after its durable write, before the release agent received confirmation.", `INSERT INTO release_queue\nCOMMIT  /  ${m.write_ms} ms including shutdown\nWorker exit  ${m.exit}\nAcknowledgement missing`],
    ["Resume", "A new client read the trace", "The same session key recovered the saved intent. A new PostgreSQL worker checked for an existing item with the same build, action and proof.", `conversation_get  /  ${key}\nRestart worker\nINSERT … ON CONFLICT DO NOTHING\nNew rows  ${Number(m.result.inserted)}  /  ${m.retry_ms} ms`],
    ["Readback", "One decision reached the queue", "The final database readback matched the recorded decision. A conflicting action or evidence hash would have stopped the run.", `${key}  /  ${m.result.row.action.toUpperCase()}\nproof  ${m.result.row.proof.slice(0,16)}…\nRows for ${key}  ${queue.filter(q=>q.build===key).length}`],
  ];
  const [,title,text,log] = steps[i];
  app.innerHTML=`<section class="page panel">
    <h1>When the worker disappears</h1>
    <p class="lede">Replay a controlled process exit from the recorded ${key} run. Follow the checkpoint across a restart.</p>
    <div class="step">${steps.map((s,n)=>`<button data-step="${n}" ${selected(i===n)}>0${n+1} · ${s[0]}</button>`).join("")}</div>
    <div class="recoverbox" aria-live="polite"><div><h2>${title}</h2><p>${text}</p></div><pre>${esc(log)}</pre></div>
    <div class="row"><a class="link" href="#${key}">← View ${key}</a>
      <button class="primary" data-step="${(i+1)%4}">${i===3?"Replay from start":"Next · "+steps[i+1][0]+" →"}</button></div>
  </section>`;
}

function render(){
  const [requested, option] = location.hash.slice(1).split("/");
  const view = ["audit","recovery"].includes(requested)?requested:"desk";
  if(dialog.open)dialog.close();
  if(view==="audit")showAudit();
  else if(view==="recovery")showRecovery(0);
  else{
    lastBuild=order.includes(requested)?requested:order[0];
    if(filter!=="all" && filter!==scores.find(s=>s.build===lastBuild).shared)filter="all";
    showDecision(lastBuild, option==="cold"?"cold":"shared");
  }
  document.querySelector("#desk").href="#"+lastBuild;
  document.querySelectorAll("nav a").forEach(a=>{
    if(view===a.id) a.setAttribute("aria-current","page"); else a.removeAttribute("aria-current");
  });
  window.scrollTo(0,0);
}
app.addEventListener("click", event=>{
  const el=event.target.closest("button");
  if(el?.dataset.open)inspect(el.dataset.open);
  if(el?.dataset.step)showRecovery(Number(el.dataset.step));
});
window.addEventListener("hashchange",render);
render();
