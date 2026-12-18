// Public Figma plugin shell. The check path does not read or change the canvas.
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

async function planFrames(shorts) {
  throw new Error("planFrames is not implemented");
}

async function createFrame(plan) {
  throw new Error("createFrame is not implemented");
}

async function exportImage(frame) {
  throw new Error("exportImage is not implemented");
}

async function render(shorts) {
  const plans = await planFrames(shorts);
  const images = [];
  for (const plan of plans) {
    images.push(await exportImage(await createFrame(plan)));
  }
  return images;
}

figma.showUI(__html__, { width: 364, height: 284 });
figma.ui.onmessage = async message => {
  if (!message || !validShorts(message.data)) {
    figma.ui.postMessage({ type: "invalid" });
    return;
  }
  if (message.type === "check") {
    figma.ui.postMessage({ type: "checked", clips: message.data.clips.length });
  } else if (message.type === "render") {
    try {
      const images = await render(message.data);
      figma.ui.postMessage({ type: "rendered", images });
    } catch {
      figma.ui.postMessage({ type: "unavailable" });
    }
  }
};
