# yt-shorts-generator

**English** · [한국어](README.ko.md)

Turn a story into a **Korean YouTube Shorts script and screen-by-screen captions**. Preview the captions in your browser, then use Figma MCP to lay them out with your own illustrations and export the finished screens as PNGs.

Apache Airflow runs the workflow. By default, it keeps your wording and splits the text into captions locally. An optional LLM pipeline writes and compares multiple scripts, picks a title, and breaks the narration into scenes. You review the wording and line breaks before creating the final screens.

| Goal | Start here | What you get |
| --- | --- | --- |
| Try the example without an API key | [Quick start](#quick-start) | A caption preview and a report for all 15 steps |
| Adapt your own story | [Prepare a story](#use-your-own-story), then [enable OpenAI](#rewrite-the-script-with-openai) | A new title, revised narration, captions, and the reasons behind each script choice |
| Create the visuals | [Connect Figma MCP](#export-screens-with-figma-mcp) | PNGs with captions and optional illustrations |

Both text modes work without Docker or Figma. The public release skips illustration generation. Video encoding and YouTube uploads are outside the [project scope](VISION.md).

## Quick start

With Python 3.12 installed, run this command from the repository root. The first run needs internet access to create a dedicated Airflow environment and install dependencies.

```sh
scripts/airflow/run examples/story.html
```

The runner reads one [sample story](examples/story.html) from disk. The default mode (`--llm off`) works offline without an API key. It uses a temporary SQLite database. The terminal prints a summary in Korean followed by four file paths.

```text
완료 · 성공 14개 · 이미지 생성 SKIP 1개 · 클립 3개
```

This means 14 steps succeeded, image generation was skipped, and the story produced three clips. Open `index.html` in a browser. The second sentence, “A puddle held the blue sky,” appears on one screen like this.

> 웅덩이 하나에<br>
> 파란 하늘이 들어<br>
> 있었다.

A **scene** is a moment in the story. A **clip** holds one screenful of captions. A long scene can span several clips. Follow **제작 과정** (Production process) to compare the text extracted in step 01 with the cleaned version in step 04.

Each run creates a new folder under `.runtime/shorts/`.

| File | Contents |
| --- | --- |
| `index.html` | Caption preview for each clip and a link to the report |
| `process.html` | Source text, extraction statistics, cleaned sentences, and any model decisions and drafts |
| `process.json` | Results and timings for all 15 steps, including model calls |
| `shorts.json` | Title and captions for each clip, with every `image` set to `null` |

**Keep your input and output files private.** The reports include the original story and intermediate drafts.

## Use your own story

Early versions collected posts from the Korean forum FM Korea (에펨코리아). After reviewing the site's rules, we stopped scraping it. Today you provide a story as a local text or HTML file. In the single-story runner, the step labeled **수집** (Collection) reads the title and body from that file.

For a UTF-8 text file, put the title on the first line and the story on the following lines. This example creates a short Korean diary entry about a morning walk.

```sh
mkdir -p .runtime
printf '산책 일기\n오늘은 해가 일찍 떴다.\n강가에 도착하니 물안개가 걷혔다.\n' > .runtime/walk.txt
scripts/airflow/run .runtime/walk.txt
```

Offline mode starts a new scene at a line break or at whitespace after sentence-ending punctuation. For HTML input, follow the [single-article example](examples/story.html). With no file argument, `scripts/airflow/run` looks for `.runtime/story.txt` first and falls back to the sample story.

## Rewrite the script with OpenAI

**This mode sends the title, story, and intermediate results to OpenAI and incurs API charges.** Set `OPENAI_API_KEY` in a `.env` file at the repository root. If that file is absent, the runner reads the environment variable of the same name.

Specify the file explicitly so you know which story will be sent. This command uses the diary entry from the previous section and leaves the source file unchanged.

```sh
scripts/airflow/run .runtime/walk.txt --llm openai
```

The runner uses `gpt-6.2-sol` with reasoning effort set to `high`. The runner makes **10 API requests** for each story that passes screening and completes the workflow. The cost varies with the length of the story and the generated drafts. All original production prompts have been excluded. The public version uses short instructions written specifically for this release.

### Why generate several drafts?

Of the prompting techniques we tried in production, **writing several versions of the same story and choosing the strongest one** worked best for us. The idea came from [Self-Consistency](https://arxiv.org/abs/2203.11171), which looks for agreement across reasoning paths. A story can have many equally valid tellings, so we adapted the idea into a best-of-N selection process. The model compares each candidate with the input to that step and picks the one that best preserves the events and sounds natural aloud.

Open `process.html` to follow the decisions.

1. **Step 10 · Draft.** The model writes five scripts in one request, varying the wording and pacing. A separate request selects one, then the model writes a title for it.
2. **Step 11 · Revise.** The model produces five revisions of the selected draft and chooses one. The report shows all candidates and the reason for each choice in both rounds.
3. **Step 12 · Compose.** The model divides the final narration into scenes and clips. Compare it with the original story to catch missing or invented events.

In both modes, step 13 displays `[13/15] SKIP  이미지 생성 (create_images)`. It makes no image API calls and creates no image files. The terminal shows progress, item counts, model request and response status, and elapsed time. If screening rejects a story or a step fails, the runner does not save a completed result.

The [Airflow guide](docs/airflow.md) covers all 15 steps, request counts, retries and recovery for the four operational DAGs, and Docker Compose setup.

## Review Korean captions

We tried both model-based and rule-based approaches to fully automate Korean caption breaks. Neither consistently captured the rhythm of the narration and the space available on screen. The workflow calculates line breaks automatically and leaves the final edit to a person.

Both modes use the same [rule-based caption splitter](src/yt_shorts/subtitles.py). It considers word boundaries, Korean particles, punctuation, and short quotations, with a limit of **10 characters per line and three lines per screen**.

Read the captions aloud while looking at `index.html`. If a break interrupts a phrase, adjust the subtitle lines in `shorts.json`. Check the result again in Figma with the actual font.

## Export screens with Figma MCP

We originally used **KlingAI** for most scene illustrations. In this release, supply your own artwork or create caption-only screens. The [Figma MCP server and plugin guide](docs/figma-mcp.md) explains how to connect your template and map illustrations to clips.

1. Run `render_shorts` on the reviewed `shorts.json`. The plugin creates instances of your template and fills in the captions and any linked artwork. You can reveal lines progressively or show them all at once.
2. Review the screens in Figma, then run `export_shorts` to save the selected screens as numbered PNG files in order.

## Run MongoDB and GridFS without Docker

The single-story runner uses SQLite by default. To try MongoDB and GridFS, install Python 3.12 and a local `mongod` executable. If `mongod` is outside your `PATH`, set `MONGOD` to its absolute path.

```sh
scripts/airflow/setup
scripts/airflow/with-mongo scripts/airflow/run examples/story.html --mongo
scripts/airflow/verify --mongo
```

Each command that starts a temporary database removes it on exit. The HTML and JSON files remain in the run folder. For persistent storage, see the [Compose and MongoDB guide](docs/airflow.md).

<a id="python-cli-사용하기"></a>

## Python CLI

The standalone CLI requires Python 3.11 or later. You can validate a file locally without external services or API keys.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
yt-shorts check examples/shorts.json
```

The [sample file](examples/shorts.json) uses fictional data. The message `형식 확인 완료 · 클립 2개` means the file passed validation and contains two clips.

To generate and validate captions locally, run both commands in the same environment.

```sh
mkdir -p .runtime/cli
yt-shorts generate examples/story.html > .runtime/cli/shorts.json
yt-shorts check .runtime/cli/shorts.json
```

`generate` writes JSON to standard output and the image-skip notice to standard error. Use the Airflow runner for step-by-step reports and model calls. To convert existing captions and image references to the public format, run `yt-shorts import path/to/asset_output.json`. The output omits the original image URLs.

## Data synthesis for fine-tuning

We explored combining synthetic data with fine-tuning to make KlingAI illustration generation safer and reduce costly retries. The training target was the **language model that writes image prompts**. We reviewed the resulting illustrations, revised descriptions that missed the intended scene, and kept successful examples for training. The [research notes](docs/data-synthesis.md) explain the experiment and the six papers that shaped it.

You can prepare training examples independently of the Shorts workflow. This command runs offline, skips image generation, and does not train a model or call KlingAI.

```sh
yt-shorts synthesis prepare examples/scenes.json .runtime/synthesis/demo
```

The command selects [fictional scenes](examples/scenes.json) for [quality, complexity, and diversity](docs/scene-selection.md), checks for duplicates, and drafts descriptions. Use `yt-shorts synthesis judge` to replay simulated judgments or evaluate illustrations you supply. The [synthesis CLI guide](docs/synthesis-cli.md) covers recording judgments, revising candidates from feedback, and exporting accepted examples as training and validation JSONL files.

## File format

| Field | Required value |
| --- | --- |
| `title` | A nonblank string |
| `clips` | An array containing at least one clip |
| `clips[].subtitles` | An array containing at least one string, with no blank entries |
| `clips[].image` | An image name using only ASCII letters, digits, hyphens, and underscores, or `null` |

The validator rejects extra fields. It checks structure and cannot identify sensitive content in titles or captions. Review the [public release guidelines](docs/public-scope.md) before committing any examples.

## Development

Install the [Python CLI](#python-cli) dependencies in your active environment and use Node.js 20 or later. Run `scripts/verify` for the basic Python and JavaScript checks. For the full regression suite, including Airflow integration tests, run the following from the repository root.

```sh
scripts/airflow/setup
scripts/verify --regression
```

Automated tests simulate OpenAI and Figma responses. Run `scripts/airflow/verify --mongo` separately to test a real local MongoDB instance. See the [Figma plugin guide](src/figma/README.md) for manual testing and the [agentic-starter guide](docs/agentic.md) for optional development tools.

The supporting guides are in Korean. Start with the [project goals](VISION.md), [system map](docs/system-map.md), or [documentation index](docs/document-map.md).
