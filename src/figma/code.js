// Only instances created in this plugin session can be edited or exported.
function fields(value, keys) {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    && Object.keys(value).length === keys.length
    && keys.every(key => Object.prototype.hasOwnProperty.call(value, key));
}

function text(value) {
  return typeof value === "string" && value.trim().length > 0;
}

function validClip(clip) {
  return fields(clip, ["subtitles", "image"])
    && Array.isArray(clip.subtitles) && clip.subtitles.length > 0
    && clip.subtitles.every(text)
    && (clip.image === null || (text(clip.image) && /^[A-Za-z0-9_-]+$/.test(clip.image)));
}

function validShorts(data) {
  return fields(data, ["title", "clips"]) && text(data.title)
    && Array.isArray(data.clips) && data.clips.length > 0
    && data.clips.every(validClip);
}

const created = new Set();
let generation = 0;

function templates() {
  return figma.currentPage.selection.filter(node => node.type === "COMPONENT");
}

function selected(id) {
  const node = templates().find(item => item.id === id || item.key === id);
  if (!node) throw new Error("Select the template component first");
  return node;
}

async function owned(id, type) {
  const node = await figma.getNodeByIdAsync(id);
  if (!node || (type && node.type !== type)) throw new Error("Layer not found");
  let parent = node;
  while (parent && !created.has(parent.id)) parent = parent.parent;
  if (!parent || parent.parent !== figma.currentPage) throw new Error("Outside the active job");
  return node;
}

function planFrames(data, progressive) {
  if (!validShorts(data)) throw new Error("Invalid job");
  const frames = [];
  data.clips.forEach((clip, index) => {
    const n = clip.subtitles.length;
    for (let end = progressive ? 1 : n; end <= n; end++) {
      frames.push({ clip: index + 1, lines: clip.subtitles.slice(0, end), image: clip.image });
    }
  });
  return frames;
}

function createFrame(component, x, y, name) {
  if (!Number.isFinite(x) || !Number.isFinite(y) || !text(name)) throw new Error("Invalid position");
  const instance = component.createInstance();
  try {
    figma.currentPage.appendChild(instance);
    instance.x = x;
    instance.y = y;
    instance.name = name;
    created.add(instance.id);
    return instance;
  } catch (error) {
    instance.remove();
    throw error;
  }
}

async function setText(node, value) {
  if (typeof value !== "string") throw new Error("Expected text");
  const fonts = node.fontName === figma.mixed
    ? node.getRangeAllFontNames(0, node.characters.length) : [node.fontName];
  for (const font of fonts) await figma.loadFontAsync(font);
  node.characters = value;
}

function fill(node, hash) {
  if (node.name !== "image_content" || node.type !== "RECTANGLE" || !text(hash)) {
    throw new Error("Missing image layer or artwork");
  }
  node.fills = [{ type: "IMAGE", scaleMode: "FILL", imageHash: hash }];
  node.visible = true;
}

function info(node) {
  return { id: node.id, name: node.name, type: node.type };
}

async function render(params) {
  const current = generation;
  const component = selected(params.component);
  const frames = planFrames(params.data, params.progressive);
  const instances = [];
  try {
    for (const frame of frames) {
      if (current !== generation) throw new Error("Disconnected");
      const node = createFrame(component,
        params.x + (frame.clip - 1) * (component.width + 64),
        params.y + (params.progressive ? frame.lines.length - 1 : 0) * (component.height + 64),
        "Clip " + frame.clip + " · " + frame.lines.length);
      instances.push(node);
      const layers = node.findAll(layer => layer.type === "TEXT" || layer.type === "RECTANGLE");
      const title = layers.find(layer => layer.type === "TEXT" && layer.name === "title");
      if (title) await setText(title, params.data.title);
      const captions = layers.filter(layer => layer.type === "TEXT" && /^subtitle_[1-9]\d*$/.test(layer.name));
      for (const layer of captions) layer.visible = false;
      for (let i = 0; i < frame.lines.length; i++) {
        const matches = captions.filter(layer => layer.name === "subtitle_" + (i + 1));
        if (matches.length !== 1) throw new Error("Missing or ambiguous subtitle layer");
        await setText(matches[0], frame.lines[i]);
        matches[0].visible = true;
      }
      const pictures = layers.filter(layer => layer.name === "image_content" && layer.type === "RECTANGLE");
      if (frame.image) {
        if (pictures.length !== 1) throw new Error("Missing or ambiguous artwork layer");
        fill(pictures[0], params.images[frame.image]);
      } else {
        for (const layer of pictures) layer.visible = false;
      }
    }
    if (current !== generation) throw new Error("Disconnected");
    return instances.map(info);
  } catch (error) {
    for (const node of instances) {
      created.delete(node.id);
      if (!node.removed) node.remove();
    }
    throw error;
  }
}

async function exportImage(id) {
  if (!created.has(id)) throw new Error("Unknown instance");
  const node = await owned(id, "INSTANCE");
  return figma.base64Encode(await node.exportAsync({ format: "PNG" }));
}

async function command(name, p) {
  switch (name) {
    case "get_local_components":
      return templates().map(node => Object.assign(info(node), { componentKey: node.id }));
    case "create_component_instance":
      return info(createFrame(selected(p.component), p.x, p.y, p.name));
    case "scan_nodes_by_types":
      return (await owned(p.nodeId, "INSTANCE")).findAll(layer => p.types.includes(layer.type)).map(info);
    case "set_text_content":
      await setText(await owned(p.nodeId, "TEXT"), p.text);
      return true;
    case "prepare_image": return figma.createImage(figma.base64Decode(p.image)).hash;
    case "set_image_fill":
      fill(await owned(p.nodeId, "RECTANGLE"), figma.createImage(figma.base64Decode(p.image)).hash);
      return true;
    case "render": return render(p);
    case "export_node_as_image": return exportImage(p.nodeId);
    default: throw new Error("Unsupported command");
  }
}

figma.showUI(__html__, { width: 384, height: 440 });
figma.ui.onmessage = async message => {
  if (message && message.type === "disconnect") {
    generation++;
    created.clear();
  } else if (message && message.type === "mcp") {
    const reply = { type: "reply", id: message.id };
    try {
      reply.result = await command(message.command, message.params);
    } catch (error) {
      reply.error = "Command failed";
    }
    figma.ui.postMessage(reply);
  } else if (message && message.type === "check" && validShorts(message.data)) {
    figma.ui.postMessage({ type: "checked", clips: message.data.clips.length });
  } else {
    figma.ui.postMessage({ type: "invalid" });
  }
};
