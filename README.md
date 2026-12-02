# Format Necromancer

A verification gate for [Kaitai Struct](https://kaitai.io/) schemas proposed from binary samples. It tests whether a schema captures structure instead of just reading the bytes back.

**Status: early.** All six stages run. Stage G6 was designed with a known failure on the first invented test format in view. On two further invented formats, each tested with the gate frozen beforehand, it could not accept the correct schema: the second counts offsets in blocks (since supported), and the third made the gate crash (since fixed). The third is still `UNTESTABLE`. The gate has accepted a correct schema only for formats it was built or adjusted for.

**Try it:** https://format-necromancer.onrender.com is the judges' version: the example schemas run live through all six checks, and the four recorded agent runs can be read. It accepts no uploads. On the free plan it sleeps when idle, so the first visit can take about a minute.

## How Kiro was used

Kiro was used as part of the project's development and verification workflow, not simply as a code-completion tool. The project includes a tracked `.kiro/` directory containing the specifications, steering files, agent configuration, prompt materials, hooks and the task briefs used during development.

Kiro contributed to several parts of the project:

- **Specifications and planning:** Kiro wrote the spec in `.kiro/specs/verification-integrity/` (requirements, design and tasks) defining the coverage report, the verdict cap, format-aware perturbation and truthful reporting.
- **Steering:** `.kiro/steering/verification-integrity.md` set the project's coverage and reporting rules as context and constraints for agent work.
- **Hooks and automation:** Kiro wrote `tools/verify_saved_schema.py`, the script behind the hook in `.kiro/hooks/verify-schema-on-save.json`. The hook was tested within Kiro: it fired on a saved schema, ran the verification checks and wrote a verdict file next to it.
- **Verification infrastructure:** Kiro implemented part of the coverage measurement (the coverage summary, raw-field analysis and their tests).
- **Agent experiments:** Four recorded agent runs were conducted through Kiro against the RLQ sample format (see [Let an agent propose a schema](#let-an-agent-propose-a-schema)). None is accepted under the current checks. The runs exposed weaknesses in schema proposals and informed later improvements to the verification gate.

Kiro-generated implementation work was reviewed and tested, with corrections and refinements made during development. The final code passes the project's automated test suite.

The `.kiro/` directory is included in the repository so judges can inspect the specifications, steering, hooks and supporting development artifacts directly.

## Checks

| Stage | Passes when |
| --- | --- |
| G1 compile | The schema compiles to a read-write Python parser |
| G2 parse | Every training file parses within the time and memory limits |
| G3 round trip | Writing the parsed data back gives the same bytes |
| G4 byte accounting | No byte is covered only by data without a parsed boundary, and no non-zero byte is left undescribed |
| G5 held-out | G2 to G4 also hold on files the schema author never saw |
| G6 perturbation | Offsets are found, their regions are moved, and every parsed value stays the same |

Verdicts: `REJECT` (a stage failed), `UNTESTABLE` (nothing failed, something could not be run), `ACCEPT` (everything passed), `ERROR` (the tools failed). Exit codes are 1, 2, 0 and 3.

G4 judges how the generated code reads each byte, never field names:

| Class | Meaning |
| --- | --- |
| magic | Constant bytes the schema checks |
| typed | Numbers, bit fields and strings |
| fixed | Raw bytes of a literal size up to 16 |
| bounded | Raw data whose end a parsed value determines |
| unbounded | Raw data or single values repeated to the end of the file, or large literal sizes. **Fails** |
| undeclared | Never read. Allowed only if zero |

Held-out files are opened only after the training stages pass.

An array of one number type repeated to the end of a sized region counts as `bounded` raw data, like the same bytes read as a block.

## Coverage

Every report lists, for training and held-out files, the share of bytes read as typed values or signatures, the raw share and how much of it is zero, and each raw field with its size, zero share and entropy. All-zero raw data is padding; anything else is content the schema does not explain. Entropy is a rough hint only: pixel arrays or tables of small numbers have low entropy and are still values.

If every check passes but in more than half of the training or held-out files one non-zero raw read covers more than half of the file, the verdict is capped at `UNTESTABLE` and the report says why (`coverage_cap`). Smaller raw regions are listed, not judged. The true RLQ schema leaves 55% of the held-out bytes raw, almost all of it one 65,535-byte random payload in a single file, so it stays `ACCEPT`.

## Perturbation (G6)

An integer field is treated as a pointer when every one of its non-zero values, in every file, leads to the start of a region the parser visits. This comes from the data, so it also catches a schema that reads offsets and then ignores them.

Offsets may be counted in bytes or in blocks. A block size is a power of two, may differ between files, and must divide every position the parser jumps to. Zero means "no offset". A field holding the file length, in bytes or blocks, is updated too. Two changes are made to each file, with these fields rewritten:

- **P1** inserts zero padding before every pointed region: 16 bytes, or more to keep the block size and the largest power-of-two alignment (up to 4096) that all of the file's offsets share.
- **P2** reverses the order of the regions between the first and last pointed offset.

Each moved file must parse, round-trip and give the same values. Three outcomes are not held against the schema, because the format itself may forbid the move. Each makes G6 `NOT_RUN`, so the verdict is at best `UNTESTABLE`:

- the schema's own `valid` rule (not a `contents` signature) refuses the moved file: the schema states where regions must be;
- the padding only became the end of the raw region before it, as when a region's size is where the next one starts;
- P2 changes the values, but the samples never show regions in more than one order (no pointer field goes backwards, and no two kinds of region swap places between files).

G6 is also `NOT_RUN`, never a pass, when:

- no pointer is found, or fewer than three files had something to move;
- any pointed offset falls inside a single read of the file, so that region could not be moved;
- a sized region does not sit at one fixed distance after a pointed offset;
- more than a fixed header and block padding comes before the first pointed region.

It assumes offsets counted from the start of the file. **A correct schema for a format that forbids padding, without a `valid` rule or a size that ends at the next region, is still rejected.** An ordinary number that happens to match region starts in every file would be mistaken for a pointer. An offset with the same value in every sample is not recognised, so a format whose samples never move a table is `UNTESTABLE`. Offsets relative to another position, block sizes that are not powers of two, "no offset" values other than zero, and moving the directory itself are not handled.

## What a pass does not mean

- Passing is not correctness. Fields that never vary in the samples cannot be told apart.
- A schema reading the file as repeated two-field records passes G1 to G5, because it looks like a real table. G6 finds nothing to move, so it is `UNTESTABLE`.
- A schema that finds every region but leaves their contents as raw bytes **is accepted** unless one raw read covers more than half of most files. The verdict line reports the uninterpreted share.
- A wrong schema **can be accepted** if it follows some offsets and reads other regions in order without giving them a size. A test records this case.
- A wrong schema **can be accepted** if it misreads what a value means, for example a signed number as unsigned. No stage detects this unless parsing or writing back breaks. A test records this case.
- A large raw field whose size is computed from a parsed value is accepted as bounded.
- Checksums are read as numbers and not verified, and moved files keep the old ones.
- Schemas with imports are not supported.
- Time and memory limits are **not a security sandbox**. Generated code runs with your permissions.
- Tested on Windows and, through GitHub Actions, on Ubuntu 24.04 (the test suite and the judges' container).
- Inference on unfamiliar real-world formats has **not** been demonstrated. The test fixtures use RLQ, a format invented for testing.

## Setup

Needs Python 3.13 and Java 8 or later. Place these in `.tools/`:

| File | Source | SHA-256 |
| --- | --- | --- |
| `kaitai-struct-compiler-0.11.zip`, extracted there | [GitHub release 0.11](https://github.com/kaitai-io/kaitai_struct_compiler/releases/download/0.11/kaitai-struct-compiler-0.11.zip) | `ff89389d9dc9e770d78a24af328763cb1f8e7b31ce7766c9edf10669a060f2a2` |
| `kaitaistruct-0.11-py2.py3-none-any.whl` | [PyPI](https://pypi.org/project/kaitaistruct/0.11/) | `5c6ce79177b4e193a577ecd359e26516d1d6d000a0bffd6e1010f2a46a62a561` |

The compiler is GPL-3.0 and is not part of this repository. `NECRO_KSC_DIR` and `NECRO_KAITAI_RUNTIME` override the locations.

## Use

```
python -m necro verify SCHEMA.ksy --train TRAIN_DIR --heldout HELDOUT_DIR --json report.json
```

Give a schema author the training directory only. Omitting `--heldout` gives training feedback without opening held-out files.

## Local app

```
python serve.py
```

Opens `http://127.0.0.1:8731/` in your browser. **Samples** starts a session from your own files (split into training and held-out files by a seed) or from one of the invented test formats. **Verification** runs the six checks on an example schema or one you paste or open, showing each check as it finishes and how every byte was read. Results are kept in `sessions/NAME/checks/`.

The app listens on this computer only and refuses other host names and requests without its page token. A checked schema runs as code with your permissions, so never expose the app to a network.

### Judges' version

```
python serve.py --judge
```

Runs only what ships with the project: one session per invented format, with its example schemas, and every recorded agent run in `runs/` (their sample files are put back from `tests/fixtures` by hash). Uploading files, pasting or opening schemas and judging new work are refused by the server, not just hidden. Each viewer's chosen session is kept in a cookie, so viewers do not change each other's view. Sessions live in a temporary folder that is removed on exit.

Only this version may listen on another address, and only for Host names you list:

```
python serve.py --judge --host 0.0.0.0 --port 8080 --allowed-host judges.example.org
```

The example schemas still run as generated code under the time and memory limits, which are not a sandbox. Each session accepts at most 300 checks. The `Dockerfile` builds this version as an unprivileged container meant to run with a read-only file system.

`python tools/smoke_judge.py URL [--run-check]` probes a running judges' version from outside: the recorded runs are there, uploads, pasted schemas, judging, unlisted Host names and requests without the page token are refused, and (with `--run-check`) a shipped schema runs through all six checks. `.github/workflows/checks.yml` builds the container, starts it read-only and runs this probe against it, and runs the test suite on Linux.

`runs/` is made by `python tools/export_runs.py SESSION...`, which copies a finished session's record without its sample files and replaces local paths, the user name and e-mail addresses.

## Let an agent propose a schema

```
python -m necro session new RUN --train TRAIN_DIR --heldout HELDOUT_DIR
python -m necro session finish
```

A session copies the files, limits the number of submissions and records every tool call in `sessions/RUN/`. `python -m necro.agent_tools` serves five tools over MCP for the current session: `list_samples`, `view_bytes`, `compare_bytes` (the same range of every file, from the start or the end), `try_schema` (parses every training file with a draft and lists each field read with its position and value; 40 free tries, judges nothing) and `submit_schema` (runs the checks on the training files; 8 submissions). None can reach held-out files. `finish` judges the last submission on them, once.

The agent definition is `.kiro/agents/schema-proposer.json`, with its instructions in `.kiro/agent-prompts/schema-proposer.md`. It gives the agent those five tools and no others, so it has no file or shell access. Run Kiro from the repository root with a Python 3.13 `python` first on PATH (the MCP server is started as `python -m necro.agent_tools`):

```
kiro-cli chat --v3 --agent schema-proposer
```

then ask: `Infer the schema for the current samples.` Without a terminal:

```
kiro-cli chat --v3 --no-interactive --agent schema-proposer --trust-tools=@necro --trust-workspace "Infer the schema for the current samples."
```

Four such runs on the RLQ format (Kiro CLI 3.8.0, Claude Sonnet 4.5), recorded in `runs/` without their sample files:

| Run | Tools | Credits | Submissions | Verdict when judged | Held-out bytes left raw |
| --- | --- | --- | --- | --- | --- |
| kiro-rlq-1 | four, no `try_schema` | 3.64 | 8 | `UNTESTABLE` | 99.3% |
| kiro-rlq-2 | four, no `try_schema` | 2.67 | 8 | `REJECT` (files not written back exactly) | not reached |
| kiro-rlq-3 | five | 8.91 | 3, after 13 drafts | `ACCEPT` under the checks of the time; `UNTESTABLE` under the current coverage cap | 95.6% |
| kiro-rlq-4 | five | 9.93 | 3, after 21 drafts | `UNTESTABLE` (coverage cap) | 99.3% |

With `try_schema`, both runs found the container: the header, the directory at a stored position, and each section read at its stored offset and length, which survives perturbation. Neither described what the sections contain. Run 3 read them as arrays of 4-byte numbers, which counted as typed values until arrays repeated to the end of a region were counted as raw; run 4 left them as raw blocks and said so. **No agent run has produced an accepted schema under the current checks.** Submitted schemas execute as code with your permissions.

## Report page

```
python demo/build.py
```

Runs the gate on the first invented format and writes `demo/site/index.html`, a static page showing the verdicts and one file whose sections can be moved. It takes a few minutes. `--page-only` re-renders from the last run. The page loads its fonts from Google Fonts and falls back to installed serifs.

## Tests

```
python -m unittest discover -s tests -t .
```

About forty minutes (104 tests). `tests/fixtures/rlq` holds one invented format: sound schemas (`schemas/`), schemas built to cheat the checks (`cheats/`), and files with padding gaps (`gaps/`). `tests/fixtures/pinfold` holds a second invented format with block offsets, and `tests/fixtures/gloomspire` a third.

## License

MIT, see `LICENSE`. The Kaitai Struct compiler (GPL-3.0) and Python runtime (MIT) are installed separately and are not included.
