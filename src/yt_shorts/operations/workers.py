"""Implement only the operational path. No private provider is bundled."""

from contextlib import contextmanager
from importlib import import_module
from os import environ
from pathlib import Path

from .crawlers import CrawlerDispatcher, Source
from .store import open_store


class Provider:
    """Install a separate module exporting a Provider subclass on each worker."""

    def sources(self):
        """Return a context manager yielding a configured CrawlerDispatcher."""
        raise NotImplementedError("sources")

    def manual_items(self, run):
        """Return (stable reference, object) pairs for manual input."""
        raise NotImplementedError("manual_items")

    def process(self, stage, data, key):
        """Use key for idempotent external calls. Only filtering may reject."""
        raise NotImplementedError(stage)


class Simulation(Provider):
    """Exercise scheduling and storage with artificial records only."""

    @contextmanager
    def sources(self):
        dispatcher = CrawlerDispatcher()
        pages = {
            "https://sample.invalid/": (
                '<article><a href="/item/1">Sample A</a>'
                '<p itemprop="articleBody">Example one</p></article>'
                '<a href="/page/2" rel="next">Next</a>'
            ),
            "https://sample.invalid/page/2": (
                '<article><a href="/item/2">Sample B</a>'
                '<p itemprop="articleBody">Example two</p></article>'
            ),
        }
        dispatcher.register(
            "sample", Source("https://sample.invalid/", pages.__getitem__)
        )
        yield dispatcher

    def manual_items(self, run):
        yield "manual-example", {"title": "Manual example", "text": "Sample"}

    def process(self, stage, data, key):
        return {"simulation": True, "stage": stage, "key": key}


def runtime():
    # Configuration is read from the worker environment, never DAG run parameters.
    module = environ.get("SHORTS_PROVIDER", "simulation")
    root = Path(environ.get("SHORTS_STATE_DIR", Path.home() / ".yt-shorts"))
    if not all(part.isidentifier() for part in module.split(".")):
        raise ValueError("Invalid provider module")
    if module == "local":
        from .simple import Local

        return open_store(root / module / "state.sqlite3", module), Local()
    provider = (
        Simulation() if module == "simulation" else import_module(module).Provider()
    )
    return open_store(root / module / "state.sqlite3", module), provider


PREPROCESS = (
    "preprocess_stories",
    "identify_stories",
    "assess_stories",
    "finalize_stories",
)
PRODUCTION = (
    "create_scripts",
    "optimize_story",
    "create_scenes",
    "create_images",
    "create_assets",
)
TEXT_PRODUCTION = tuple(s for s in PRODUCTION if s != "create_images")
FILTERS = {"preprocess_stories", "identify_stories", "assess_stories", "filter_stories"}


def execute(
    store,
    provider,
    run,
    stage,
    params,
    expected=None,
    manual=False,
    *,
    production=PRODUCTION,
):
    """Execute one retryable task and return counts only."""
    if stage == "run_crawler":
        with provider.sources() as dispatcher:
            return dispatcher.collect(store, run, params["limit_page"])
    if stage == "get_high_watermark":
        return {"position": store.position("raw")}
    if stage == "fetch_new_raw_stories":
        if type(expected) is not int:
            raise ValueError("Missing watermark")
        store.begin(run, "raw", params["batch_size"], expected)
        return {"count": len(store.items(run))}
    if stage == "load_manual_stories":
        for ref, data in provider.manual_items(run):
            store.enqueue("manual", ref, data, run)
        store.begin(run, "manual", params["batch_size"])
        return {"count": len(store.items(run))}
    if stage == "filter_stories":
        store.begin(run, "ready", params["batch_size"])
    if stage == "update_high_watermark":
        store.finish(run, PREPROCESS[-1], "ready")
        return {"count": store.inserted("ready", run)}
    if stage == "update_watermark":
        store.finish(run, production[-1], "assets")
        return {"count": store.inserted("assets", run)}

    def process(name, data, key):
        result = provider.process(name, data, key)
        if result is None and name not in FILTERS:
            raise RuntimeError("Unexpected empty output")
        return result

    sequence = (
        PREPROCESS
        if stage in PREPROCESS
        else (production if manual else ("filter_stories", *production))
    )
    index = sequence.index(stage)
    previous = sequence[index - 1] if index else None
    count = store.apply(run, stage, previous, process)
    if manual and stage == production[-1]:
        store.finish(run, stage, "assets")
    if stage == "filter_stories" and not count and store.items(run):
        # A fully rejected batch must not starve later items.
        store.finish(run, production[-1], "assets")
    return {"count": count}
