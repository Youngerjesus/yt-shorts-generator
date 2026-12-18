"""Extension points only. Implementations belong outside the public tree."""

from dataclasses import dataclass
from pathlib import Path

from .contract import Clip, Shorts


@dataclass(frozen=True)
class Script:
    title: str
    body: str


@dataclass(frozen=True)
class Scene:
    description: str


@dataclass(frozen=True)
class ClipDraft:
    text: str


class Generator:
    def collect_story(self, source: Path) -> str:
        raise NotImplementedError("collect_story")

    def create_script(self, story: str) -> Script:
        raise NotImplementedError("create_script")

    def create_scenes(self, script: Script) -> list[Scene]:
        raise NotImplementedError("create_scenes")

    def create_clips(self, scenes: list[Scene]) -> list[ClipDraft]:
        raise NotImplementedError("create_clips")

    def create_images(self, clips: list[ClipDraft]) -> list[Clip]:
        raise NotImplementedError("create_images")

    def assemble(self, script: Script, clips: list[Clip]) -> Shorts:
        raise NotImplementedError("assemble")

    def generate(self, source: Path) -> Shorts:
        story = self.collect_story(source)
        script = self.create_script(story)
        scenes = self.create_scenes(script)
        drafts = self.create_clips(scenes)
        return self.assemble(script, self.create_images(drafts))


def import_assets(source: Path) -> Shorts:
    """Adapt an existing generator export to the public handoff."""
    raise NotImplementedError("import_assets")
