"""Local stdio MCP server with an opt-in loopback bridge to the Figma plugin."""

import asyncio
import base64
import json
import os
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from mcp.server.fastmcp import FastMCP, Image
from websockets.asyncio.server import serve

from .contract import Shorts, read
from .pipeline import import_assets

LIMIT = 8 * 1024 * 1024
PNG = b"\x89PNG\r\n\x1a\n"


def artwork(url: str) -> str:
    """Resolve user-approved HTTPS hosts or GridFS references on the server only."""
    address = urlsplit(url)
    allowed = {
        s.strip().lower()
        for s in os.environ.get("SHORTS_IMAGE_HOSTS", "").split(",")
        if s.strip()
    }
    if address.scheme == "gridfs" and re.fullmatch(r"gridfs://[0-9a-f]{24}", url):
        from bson import ObjectId
        from .operations.mongo import Archive, database

        fs = Archive(database(os.environ["SHORTS_MONGO_URI"])).fs
        data = fs.get(ObjectId(address.netloc)).read(LIMIT + 1)
    elif (
        address.scheme == "https"
        and address.hostname in allowed
        and address.port in (None, 443)
        and address.username is None
        and not address.query
        and not address.fragment
    ):
        with httpx.stream(
            "GET", url, follow_redirects=False, trust_env=False, timeout=15
        ) as response:
            if response.status_code != 200:
                raise ValueError("Image download failed")
            data = bytearray()
            for chunk in response.iter_bytes(65536):
                data.extend(chunk)
                if len(data) > LIMIT:
                    raise ValueError("Image too large")
    else:
        raise ValueError("Unapproved image source")
    if len(data) > LIMIT or not data.startswith((PNG, b"\xff\xd8\xff")):
        raise ValueError("Expected PNG or JPEG up to 8 MiB")
    return base64.b64encode(data).decode("ascii")


class FigmaBridge:
    def __init__(self):
        self.code = secrets.token_urlsafe(24)
        self.peer = None
        self.lock = asyncio.Lock()

    async def connect(self, socket):
        try:
            value = await asyncio.wait_for(socket.recv(), 10)
            if (
                self.peer is not None
                or not isinstance(value, str)
                or not secrets.compare_digest(value.encode(), self.code.encode())
            ):
                await socket.close(1008, "Invalid channel")
                return
            self.peer = socket
            self.code = secrets.token_urlsafe(24)
            await socket.send(json.dumps({"type": "joined"}))
            await socket.wait_closed()
        finally:
            if self.peer is socket:
                self.peer = None

    def paired(self):
        if self.peer is None:
            raise RuntimeError("Connect the Figma plugin first")
        return self.peer

    async def request(self, command, *, peer=None, **params):
        socket = self.paired() if peer is None else peer
        async with self.lock:
            if socket is not self.peer:
                raise RuntimeError("Figma connection changed")
            ident = uuid4().hex
            message = json.dumps({"id": ident, "command": command, "params": params})
            try:
                await socket.send(message)
                result = json.loads(await asyncio.wait_for(socket.recv(), 90))
                if result.get("id") != ident:
                    raise ValueError("Mismatched reply")
            except (TimeoutError, ValueError, AttributeError):
                await socket.close()
                raise RuntimeError("Check the canvas before retrying") from None
            if "error" in result:
                raise RuntimeError("Figma could not complete " + command)
            return result["result"]

    async def send(
        self,
        shorts: Shorts,
        component: str,
        sources: dict[str, str],
        progressive: bool,
        x: float,
        y: float,
    ):
        if not component or not shorts.clips:
            raise ValueError("Missing template or clips")
        peer = self.paired()
        images = {}
        for clip in shorts.clips:
            if clip.image and clip.image not in images:
                if clip.image not in sources:
                    raise ValueError("Missing image mapping")
                if self.peer is not peer:
                    raise RuntimeError("Figma connection changed")
                encoded = await asyncio.to_thread(artwork, sources[clip.image])
                images[clip.image] = await self.request(
                    "prepare_image", peer=peer, image=encoded
                )
        return await self.request(
            "render",
            peer=peer,
            data=json.loads(shorts.to_json()),
            component=component,
            images=images,
            progressive=progressive,
            x=x,
            y=y,
        )

    async def export_images(self, node_ids):
        if not node_ids or len(set(node_ids)) != len(node_ids):
            raise ValueError("Expected unique instance IDs")
        peer = self.paired()
        for node_id in node_ids:
            data = base64.b64decode(
                await self.request("export_node_as_image", peer=peer, nodeId=node_id),
                validate=True,
            )
            if not data.startswith(PNG):
                raise ValueError("Invalid PNG response")
            yield data


bridge = FigmaBridge()


@asynccontextmanager
async def lifespan(server):
    async with serve(
        bridge.connect, "127.0.0.1", 3055, max_size=32 * 1024 * 1024, compression=None
    ):
        yield {}


mcp = FastMCP("YT Shorts", lifespan=lifespan, log_level="WARNING")


@mcp.tool()
def join_channel() -> str:
    """Return a single-use pairing code to paste into the local Figma plugin."""
    return "Connected" if bridge.peer else bridge.code


@mcp.tool()
async def get_local_components() -> list[dict]:
    """List selected Figma components available as templates."""
    return await bridge.request("get_local_components")


@mcp.tool()
async def create_component_instance(
    componentKey: str, x: float, y: float, name: str
) -> dict:
    """Place a selected local template at the requested position."""
    return await bridge.request(
        "create_component_instance", component=componentKey, x=x, y=y, name=name
    )


@mcp.tool()
async def scan_nodes_by_types(nodeId: str, types: list[str]) -> list[dict]:
    """List matching descendants of an instance created in this plugin session."""
    return await bridge.request("scan_nodes_by_types", nodeId=nodeId, types=types)


@mcp.tool()
async def set_text_content(nodeId: str, text: str) -> bool:
    """Edit a text layer in a generated instance."""
    return await bridge.request("set_text_content", nodeId=nodeId, text=text)


@mcp.tool()
async def set_image_from_url(nodeId: str, imageUrl: str) -> bool:
    """Apply an approved existing illustration to an image_content rectangle."""
    peer = bridge.paired()
    try:
        image = await asyncio.to_thread(artwork, imageUrl)
    except Exception:
        raise ValueError("Check the image reference and approved hosts") from None
    return await bridge.request("set_image_fill", peer=peer, nodeId=nodeId, image=image)


def job_file(filename):
    root = Path(os.environ.get("SHORTS_WORK_DIR", ".runtime")).resolve()
    path = (root / filename).resolve()
    if not path.is_relative_to(root) or path.name not in {
        "asset_output.json",
        "shorts.json",
    }:
        raise ValueError(
            "Expected shorts.json or asset_output.json under SHORTS_WORK_DIR"
        )
    return path


@mcp.tool()
async def render_shorts(
    filename: str,
    componentKey: str,
    progressive: bool = True,
    x: float = 0,
    y: float = 0,
) -> list[dict]:
    """Place ordered clips from a local job. Optional images.json maps image names or clip-001 to references."""
    path = job_file(filename)
    if path.name == "asset_output.json":
        shorts = import_assets(path)
        rows = json.loads(path.read_text(encoding="utf-8-sig"))["clips"]
        sources = {
            c.image: r["images_urls"][0] for c, r in zip(shorts.clips, rows) if c.image
        }
    else:
        from .contract import Clip

        shorts = read(path)
        mapping = path.with_name("images.json")
        sources = (
            json.loads(mapping.read_text())
            if mapping.is_file() and not mapping.is_symlink()
            else {}
        )
        if not isinstance(sources, dict) or not all(
            isinstance(v, str) for v in sources.values()
        ):
            raise ValueError("Invalid image mapping")
        clips = []
        for i, clip in enumerate(shorts.clips, 1):
            key = f"clip-{i:03d}"
            clips.append(
                Clip(clip.subtitles, clip.image or (key if key in sources else None))
            )
        shorts = Shorts(shorts.title, tuple(clips))
    try:
        return await bridge.send(shorts, componentKey, sources, progressive, x, y)
    except (httpx.HTTPError, KeyError, ValueError):
        raise ValueError("Check template, assets and approved image sources") from None


@mcp.tool()
async def export_node_as_image(nodeId: str, format: str = "PNG") -> Image:
    """Return a PNG of a generated instance."""
    if format != "PNG":
        raise ValueError("Only PNG is supported")
    return Image(data=await anext(bridge.export_images([nodeId])), format="png")


@mcp.tool()
async def export_shorts(node_ids: list[str], archive: bool = False) -> dict:
    """Save reviewed instances in order, optionally backing up the PNGs to GridFS."""
    root = Path(os.environ.get("SHORTS_WORK_DIR", ".runtime")) / "figma"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = root / uuid4().hex
    with TemporaryDirectory(dir=root) as tmp:
        count = 0
        async for png in bridge.export_images(node_ids):
            count += 1
            (Path(tmp) / f"{count:04}.png").write_bytes(png)
        if archive:
            from .operations.mongo import Archive, database

            store = Archive(database(os.environ["SHORTS_MONGO_URI"]))
            await asyncio.to_thread(
                store.save,
                target.name,
                {f.name: f for f in Path(tmp).iterdir()},
            )
        Path(tmp).rename(target)
    return {"folder": str(target.resolve()), "count": count}


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
