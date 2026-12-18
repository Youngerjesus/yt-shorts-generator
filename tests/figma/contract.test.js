const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const vm = require("node:vm");
const read = path => readFileSync(join(__dirname, "../..", path), "utf8");
const sample = JSON.parse(read("examples/shorts.json"));

function plugin() {
  const messages = [];
  const figma = { showUI() {}, ui: { postMessage: msg => messages.push(msg) } };
  const context = vm.createContext({ figma, __html__: read("src/figma/ui.html") });
  vm.runInContext(read("src/figma/code.js"), context);
  return { context, messages, send: figma.ui.onmessage };
}

test("Python handoff opens in the plugin shell without a canvas", async () => {
  const { send, messages } = plugin();
  const data = JSON.parse(require("node:child_process").execFileSync(
    process.env.PYTHON || "python3",
    ["-c", "from pathlib import Path; from yt_shorts.contract import read; print(read(Path('examples/shorts.json')).to_json())"],
    { cwd: join(__dirname, "../.."), env: { ...process.env, PYTHONPATH: "src" } }
  ));
  await send({ type: "check", data });
  assert.equal(JSON.stringify(messages), JSON.stringify([{ type: "checked", clips: 2 }]));
});

test("reject extra metadata, empty subtitles, paths and URLs", async () => {
  const { send, messages } = plugin();
  for (const data of [null, { ...sample, extra: true }, { ...sample, clips: [] },
    ...[{ extra: true }, { image: "../file" }, { image: "https://example.org" },
        { subtitles: [" "] }].map(change => ({ ...sample, clips: [{ ...sample.clips[0], ...change }] }))
  ]) {
    await send({ type: "check", data });
    assert.equal(messages.pop().type, "invalid");
  }
});

test("only the development loopback bridge is enabled", () => {
  assert.deepEqual(JSON.parse(read("src/figma/manifest.json")).networkAccess,
    { allowedDomains: ["none"], devAllowedDomains: ["ws://127.0.0.1:3055"] });
});

test("the file picker shows the count and resets after a malformed file", async () => {
  const { send, messages } = plugin();
  const input = { files: [{ text: async () => JSON.stringify(sample) }] };
  const button = { disabled: true };
  const output = {};
  const elements = { input, "#check": button, output, "#connect": {}, "#code": {}, "#state": {} };
  const parent = { postMessage: ({ pluginMessage }) => send(pluginMessage) };
  const window = {};
  const ui = read("src/figma/ui.html").split("<script>")[1].split("</script>")[0];
  vm.runInNewContext(ui, {
    document: { querySelector: name => elements[name] }, parent, window
  });
  input.onchange();
  assert.equal(button.disabled, false);
  await button.onclick();
  window.onmessage({ source: parent, data: { pluginMessage: messages.pop() } });
  assert.match(output.textContent, /2개/);
  input.files[0].text = async () => "{";
  input.onchange();
  await button.onclick();
  assert.match(output.textContent, /JSON/);
  assert.equal(input.disabled, false);
  assert.equal(messages.length, 0);
});

test("late replies cannot cross reconnections", () => {
  const sockets = [], posts = [];
  class WebSocket {
    constructor() { sockets.push(this); this.readyState = 1; this.sent = []; }
    send(data) { this.sent.push(data); }
    close() { this.onclose(); }
    receive(data) { this.onmessage({data:JSON.stringify(data)}); }
  }
  const parent = { postMessage: msg => posts.push(msg.pluginMessage) };
  const window = {};
  const elements = {};
  const document = { querySelector: k => elements[k] = {} };
  vm.runInNewContext(read("src/figma/ui.html").split("<script>")[1].split("</script>")[0],
    {parent,window,document,WebSocket});
  function pair(index) {
    elements["#code"].value = "test";
    elements["#connect"].onclick();
    const s = sockets[index];
    s.onopen();
    s.receive({type:"joined"});
    s.receive({id:"same",command:"export_node_as_image",params:{}});
    return posts.at(-1).id;
  }
  const first = pair(0);
  sockets[0].close();
  const second = pair(1);
  function reply(id) { window.onmessage({source:parent,data:{pluginMessage:{type:"reply",id,result:"png"}}}); }
  reply(first);
  assert.equal(sockets[1].sent.length,1);
  reply(second);
  assert.equal(JSON.parse(sockets[1].sent[1]).id,"same");
});
