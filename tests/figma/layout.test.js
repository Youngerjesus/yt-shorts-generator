const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const vm = require("node:vm");
const read = path => readFileSync(join(__dirname, "../..", path), "utf8");
const data = JSON.parse(read("examples/shorts.json"));
const params = {
  data, component: "template", progressive: true, x: 10, y: 20,
  images: { "sample-01": "a", "sample-02": "b" }
};

function canvas(slots = 3) {
  const nodes = new Map();
  const replies = [];
  const children = [];
  let cursor = 0;
  const template = {
    id: "template", name: "T", type: "COMPONENT", width: 1080, height: 1920,
    createInstance() {
      const id = String(++cursor);
      const layers = [];
      const frame = {
        id, type: "INSTANCE", layers,
        findAll: fn => layers.filter(fn),
        remove() { children.splice(children.indexOf(frame), 1); nodes.delete(id); },
        async exportAsync(opts) {
          assert.equal(opts.format, "PNG");
          return Buffer.from([137,80,78,71,13,10,26,10]);
        }
      };
      nodes.set(id, frame);
      for (const name of ["title", "image_content", "background", ...Array.from({length: slots}, (_, i) => "subtitle_" + (i+1))]) {
        const layer = { id: id + "/" + name, name, parent: frame, visible: true,
          type: name === "image_content" || name === "background" ? "RECTANGLE" : "TEXT", fontName: {} };
        layers.push(layer);
        nodes.set(layer.id, layer);
      }
      return frame;
    }
  };
  nodes.set("template", template);
  const figma = {
    showUI() {}, ui: { postMessage: msg => replies.push(msg) },
    currentPage: { selection: [template], appendChild(node) { children.push(node); node.parent = this; } },
    async getNodeByIdAsync(id) { return nodes.get(id); },
    async loadFontAsync() {}, base64Decode: s => Buffer.from(s,"base64"),
    base64Encode: b => b.toString("base64"), createImage: b => ({hash:b.toString()})
  };
  vm.runInNewContext(read("src/figma/code.js"), {figma,__html__:""});
  async function call(command, args) {
    await figma.ui.onmessage({ type: "mcp", id:"test", command, params:args });
    const reply = replies.pop();
    assert.equal(reply.id, "test");
    if (reply.error) throw new Error(reply.error);
    return reply.result;
  }
  return { call, children, nodes };
}

test("ordered progressive instances, template isolation and PNG export", async () => {
  const {call, children, nodes} = canvas();
  assert.equal((await call("get_local_components",{}))[0].componentKey,"template");
  assert.equal(await call("prepare_image",{image:"YQ=="}),"a");
  const frames = await call("render",params);
  assert.equal(frames.length,3);
  assert.deepEqual(children.map(n => [n.x,n.y]), [[10,20],[10,2004],[1154,20]]);
  assert.equal(nodes.get("1/subtitle_2").visible,false);
  assert.equal(nodes.get("2/subtitle_2").characters,data.clips[0].subtitles[1]);
  assert.equal(nodes.get("3/title").characters,data.title);
  assert.equal(nodes.get("2/image_content").fills[0].imageHash,"a");
  assert.equal(nodes.get("3/image_content").fills[0].imageHash,"b");
  assert.equal(nodes.get("1/background").fills,undefined);
  assert.equal(await call("export_node_as_image",{nodeId:frames[1].id}),"iVBORw0KGgo=");
  await assert.rejects(call("export_node_as_image",{nodeId:"template"}));
  await assert.rejects(call("set_image_fill",{nodeId:"1/background",image:"YQ=="}));
});

test("failed placement rolls back its own frames and leaves other jobs alone", async () => {
  const {call,children,nodes}=canvas(1);
  const first = await call("create_component_instance",{component:"template",x:1,y:2,name:"keep"});
  await assert.rejects(call("render",params));
  assert.deepEqual(children.map(c=>c.id),[first.id]);
  const text = await call("scan_nodes_by_types",{nodeId:first.id,types:["TEXT"]});
  await call("set_text_content",{nodeId:text[0].id,text:"변경"});
  assert.equal(nodes.get(first.id+"/title").characters,"변경");
});

test("the text-only Airflow format hides unused image layers", async () => {
  const {call,nodes}=canvas();
  const frames=await call("render",{...params,progressive:false,images:{},data:{title:"봄",clips:[{subtitles:["첫째","둘째"],image:null}]}});
  assert.equal(frames.length,1);
  assert.equal(nodes.get("1/image_content").visible,false);
  assert.equal(nodes.get("1/subtitle_2").visible,true);
});
