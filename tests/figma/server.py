"""Run the MCP tools against an in-memory peer. No Figma or HTTP connection."""

import asyncio
import base64
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from yt_shorts import figma
from yt_shorts.contract import Clip, Shorts

# A synthetic 1 by 1 PNG, returned by the simulated export endpoint.
PIXEL = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="


class Peer:
    def __init__(self):
        self.calls = []
        self.result = PIXEL

    async def send(self, message):
        self.calls.append(json.loads(message))

    async def recv(self):
        cmd = self.calls[-1]
        result = {
            "prepare_image": "hash",
            "render": [{"id": "instance"}],
            "export_node_as_image": self.result,
        }.get(cmd["command"], True)
        return json.dumps({"id": cmd["id"], "result": result})


class Tools(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(
            patch.dict(
                os.environ,
                {"SHORTS_WORK_DIR": temp.name, "SHORTS_IMAGE_HOSTS": "example.invalid"},
            )
        )
        self.peer = Peer()
        self.bridge = figma.FigmaBridge()
        self.enterContext(patch.object(figma, "bridge", self.bridge))
        self.bridge.peer = self.peer

    async def test_registered_tools_and_asset_flow(self):
        tools = {t.name for t in await figma.mcp.list_tools()}
        self.assertEqual(
            tools,
            {
                "join_channel",
                "get_local_components",
                "create_component_instance",
                "scan_nodes_by_types",
                "set_text_content",
                "set_image_from_url",
                "render_shorts",
                "export_node_as_image",
                "export_shorts",
            },
        )
        data = {
            "title": "테스트",
            "clips": [
                {
                    "subtitles": ["산책"],
                    "images_urls": ["https://example.invalid/a.png"],
                },
                {"subtitles": ["비"], "images_urls": []},
            ],
        }
        (self.root / "asset_output.json").write_text(json.dumps(data))
        with patch.object(figma, "artwork", return_value=PIXEL) as load:
            await figma.mcp.call_tool(
                "render_shorts",
                {"filename": "asset_output.json", "componentKey": "key"},
            )
            load.assert_called_once_with("https://example.invalid/a.png")
        self.assertEqual(
            [c["command"] for c in self.peer.calls], ["prepare_image", "render"]
        )
        params = self.peer.calls[-1]["params"]
        self.assertEqual(params["images"], {"clip-001": "hash"})
        self.assertNotIn("invalid", str(params))
        self.assertIsNone(params["data"]["clips"][1]["image"])
        result = await figma.export_shorts(["id-1", "id-2"])
        for name in ["0001.png", "0002.png"]:
            self.assertEqual(
                (Path(result["folder"]) / name).read_bytes(), base64.b64decode(PIXEL)
            )
        self.peer.result = "bm90cG5n"
        with self.assertRaises(ValueError):
            await figma.export_shorts(["broken"])
        self.assertEqual(len(list((self.root / "figma").iterdir())), 1)

    async def test_per_image_messages_and_sidecar(self):
        job = Shorts("예제", tuple(Clip(("문장",), None) for i in range(15)))
        (self.root / "shorts.json").write_text(job.to_json())
        (self.root / "images.json").write_text(
            json.dumps(
                {
                    f"clip-{i + 1:03d}": "https://example.invalid/img.png"
                    for i in range(15)
                }
            )
        )
        with patch.object(figma, "artwork", return_value=PIXEL):
            await figma.render_shorts("shorts.json", "key")
        self.assertEqual(len(self.peer.calls), 16)
        self.assertNotIn(PIXEL, str(self.peer.calls[-1]))
        self.assertEqual(len(self.peer.calls[-1]["params"]["images"]), 15)

    async def test_reconnect_aborts_jobs(self):
        self.bridge.peer = None
        with patch.object(figma, "artwork") as fetch:
            with self.assertRaises(RuntimeError):
                await figma.set_image_from_url("id", "https://example.invalid/a.png")
            fetch.assert_not_called()
        self.bridge.peer = self.peer
        exports = self.bridge.export_images(["a", "b"])
        await anext(exports)
        replacement = Peer()
        self.bridge.peer = replacement
        with self.assertRaises(RuntimeError):
            await anext(exports)
        self.assertFalse(replacement.calls)

        def disconnect(*args):
            self.bridge.peer = self.peer
            return PIXEL

        with patch.object(figma, "artwork", side_effect=disconnect):
            with self.assertRaises(RuntimeError):
                await figma.set_image_from_url("id", "https://example.invalid/a.png")
        self.assertEqual(len(self.peer.calls), 1)

    async def test_pairing(self):
        self.bridge.peer = None

        class Socket:
            def __init__(self, code):
                self.code = code
                self.joined = asyncio.Event()
                self.done = asyncio.Event()

            async def recv(self):
                return self.code

            async def send(self, data):
                self.joined.set()

            async def close(self, *args):
                self.done.set()

            async def wait_closed(self):
                await self.done.wait()

        code = figma.join_channel()
        socket = Socket(code)
        running = asyncio.create_task(self.bridge.connect(socket))
        await asyncio.wait_for(socket.joined.wait(), 1)
        self.assertIs(self.bridge.peer, socket)
        socket.done.set()
        await running
        stale = Socket(code)
        await asyncio.wait_for(self.bridge.connect(stale), 1)
        self.assertFalse(stale.joined.is_set())

    async def test_offline_limits(self):
        with self.assertRaises(ValueError):
            figma.job_file("../shorts.json")
        with patch.object(figma.httpx, "stream") as stream:
            for url in (
                "http://example.invalid/a",
                "https://example.invalid/a?t=x",
                "https://other.invalid/a",
            ):
                with self.assertRaises(ValueError):
                    figma.artwork(url)
            stream.assert_not_called()
            response = stream.return_value.__enter__.return_value
            response.status_code = 200
            response.iter_bytes.return_value = [base64.b64decode(PIXEL)]
            self.assertEqual(figma.artwork("https://example.invalid/a.png"), PIXEL)
            response.status_code = 302
            with self.assertRaises(ValueError):
                figma.artwork("https://example.invalid/b.png")


if __name__ == "__main__":
    unittest.main()
