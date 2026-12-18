"""Optional MCP integration boundary. No credentials, server or tool bindings."""

from .contract import Shorts


class FigmaBridge:
    def send(self, shorts: Shorts) -> None:
        raise NotImplementedError("send")

    def export_images(self) -> list[bytes]:
        raise NotImplementedError("export_images")
