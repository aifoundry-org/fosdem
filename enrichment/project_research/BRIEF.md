# Brief: which open-source projects is each proposal about? (FOSDEM 2027 "AI Plumbers" devroom)

> `<data>` is the data folder of the track browser (`PRETALX_DATA_DIR`, `~/fosdem-data` by default; see the README), `<repo>` the folder of this repository (the code).

## Why
The organizers are selecting talks for the AI Plumbers devroom at FOSDEM 2027
(Brussels, 31 Jan 2027; about 137 proposals). Their track browser gets a **Projects** tab: one plaque per
open-source project, with a link to its repository, the number of talks that cover it and links back to
those talks. Well-known projects (llama.cpp, vLLM, ...) come first. The organizers will use it to see what
the room would cover: seven talks on llama.cpp, three on llm-d, which talks are about a project nobody has
heard of, which are about nothing open at all.

So two things have to be right, and they are your job:
1. **Which projects a talk is really about**, as opposed to names it only drops.
2. **The repository link**, verified today. A wrong or dead link on a plaque is the worst outcome.

## Your input
A task file (path in your prompt): `proposals`, each with `code`, `title`, `abstract`, `description`,
`notes_to_organizers`, `software_licenses_answer`, `extra_review_material`, `links_in_text`, `text_hash`
(goes into your result unchanged) and
`pitch_check_hint`: what an earlier vendor-pitch check found (the talk's main subject, often with its
repository and licence, plus evidence links). The hint is a good starting point; it names one "product" per
talk, lumps several projects into one name, and was not written for this purpose. Read the proposal itself.

## What counts as a project
An open-source software project, open hardware design, open model or open specification that has
**publicly available source under an open-source licence** (OSI-approved or equivalent: MIT, Apache-2.0,
BSD, GPL/LGPL/AGPL, MPL, CERN-OHL, Solderpad, CC-BY for specs, ...).

- The speaker's own small or new project counts like any other, if the repository is public and licensed.
- **Name it the way its community does** (`llama.cpp`, `vLLM`, `llm-d`, `Kubernetes`), not the way the
  abstract spells it. Use the list at the end of this brief for the common ones.
- **Umbrella rule.** If the talk is about a part of a larger project that people know by one name, the
  project is the larger one and the part goes into `component`: the batch gateway of llm-d is `llm-d`;
  a kernel subsystem (DRM, io_uring, a driver) is `Linux kernel`; MLIR is `LLVM`; GGUF and ggml's file
  format work are `llama.cpp`; the Kubernetes scheduler or DRA is `Kubernetes`. A separately named tool
  with its own repository and identity stays its own project even inside a shared organisation
  (LLM Compressor and GuideLLM are not vLLM; KServe is not Kubernetes; whisper.cpp is not llama.cpp).
- **Forks and patch sets.** A talk about a fork, branch or out-of-tree patch of an upstream project (a new
  backend for llama.cpp living in someone's fork) is about the *upstream* project; put the fork in `component`.
- **Models.** List a model only when the talk is about that model (training it, its architecture, releasing
  it) and it is published under an open-source licence (Apache-2.0, MIT, ...). Models that merely serve as
  the workload ("we ran Qwen3 on it") are not listed. Models under custom or non-commercial terms (Llama,
  Gemma, ...) are not open source.
- **Not projects:** programming languages (Python, Rust, C++), instruction sets and hardware platforms
  (RISC-V, Apple Silicon, a GPU model), companies, file formats and APIs without a project behind them
  (the OpenAI API), generic techniques (LoRA, RAG, quantisation).
- **Not open source:** proprietary products and hosted services (Claude Code, CUDA, GitHub Copilot, Docker
  Desktop, a vendor's SaaS), "source-available" licences (BSL, SSPL, Elastic, non-commercial, custom), public
  repositories without any licence, and code that is announced but not public. These never go into
  `projects`. If such a thing is the talk's *main subject*, record it under `not_open` (see below); ignore
  it otherwise. For an open-core product, the project is the open repository, if the talk covers that part.

## Role: how much of the talk is about the project
For every project decide one role. The test is an attendee who cares about project X:

- **`subject`**: they would go to this talk *because of X*. The talk is about X: its internals, a new
  feature, backend or port, operating or tuning it, lessons from maintaining it, a comparison in which X is
  one of the things compared in depth, or X is the speaker's own project being presented. A talk can have
  several subjects ("llm-d and KServe in front of vLLM" has three).
- **`used`**: X is not the topic, but the talk has a real segment about it: it builds on X, integrates with
  it, extends it, measures it or demonstrates it, in a way that teaches something about X. The named pieces
  of a stack in an experience report are usually `used`.
- **`mentioned`**: X is only named: an example in a list ("agents like Claude Code, Codex CLI or
  OpenCode"), background, a compatibility claim ("works with Ollama and vLLM"), a baseline without detail.
  Mentions are not counted on the plaques. List the ones that are open-source projects with a known
  repository when you are sure of it; skip the rest. Don't spend searches on mentions.

Be strict with generic infrastructure. Linux, Kubernetes, PyTorch, Docker, Git, PostgreSQL and the like are
`used` or `subject` only if their own mechanisms are part of the content (the Kubernetes autoscaler, DRA or
scheduler; a kernel interface; PyTorch's compiler stack). "Runs on Linux", "deployed on Kubernetes",
"a PyTorch model" are mentions at most, and usually not worth listing.

When torn between two roles, take the weaker one. Most talks have one to three counted projects; some have
none (pure experience reports, surveys of a field, the devroom opening, talks about proprietary things).
That is a valid result: say so in `no_project`.

## Verifying repositories (mandatory)
Run the checker on **every** repository URL you put into `projects` (several URLs per call are fine):

    python3 <repo>/enrichment/project_stats.py check <url> [<url> ...]

It prints one line per URL: `OK` with the URL where the repository lives *now*, stars, licence, flags (FORK,
ARCHIVED) and the description, or `MISSING`.

- Write the URL **exactly as the checker prints it**. Repositories move (`ggerganov/llama.cpp` is now
  `ggml-org/llama.cpp`; Podman, gVisor, OpenCode, KAI Scheduler and others moved in 2026). Your memory of
  URLs is older than the web: never write a URL that the checker has not confirmed in this session.
- `MISSING`: do not use it. Search for the right repository (`web_search`, the project's website, the links
  in the proposal). If there is no public repository, it is not a project here: `not_open` if it is the
  talk's main subject, otherwise leave it out.
- Check that it is the *right* repository: the description (and if in doubt the README, e.g.
  `curl -sL https://raw.githubusercontent.com/<owner>/<repo>/HEAD/README.md | head -40`) must match what the
  proposal talks about. Same-named projects exist. For a speaker's own project, the proposal's links, the
  pitch hint's evidence or the speaker's GitHub account must lead to it.
- Use the project's **main upstream repository**: not a fork (unless the fork is the project), not a docs,
  website or examples repository, not a deep link into a subdirectory. Only if a project truly has no main
  repository may `repo` be the organisation page (`https://github.com/<org>`); the checker then says
  `ORGANISATION`.
- Projects hosted elsewhere keep their real home: GitLab instances, Codeberg, Hugging Face (models),
  kernel.org. Don't replace it with a GitHub mirror.
- Licence: take it from the checker. If it prints `LICENCE NOT DETECTED`, or `Other`, look at the LICENSE or
  COPYING file yourself (`curl -sL https://raw.githubusercontent.com/<owner>/<repo>/HEAD/LICENSE | head -5`).
  No licence at all means not open source (`not_open`, status `public repo, no licence`), unless the project
  is the talk's subject and the proposal's `software_licenses_answer` plus the repository make clear which
  licence is meant; then say so in `note`.
- Don't use the GitHub API (60 requests an hour for this whole machine) and don't use the browser tool
  (shared). `web_search` and `curl` are fine.

Budget: the checker for every URL; one or two searches for projects you don't know or can't find. The
common ones are listed below and need only the checker.

## Output
One file per proposal, also when it has no project:
`<data>/project_research/out/<PROPOSAL CODE>.json`

```json
{
  "code": "ABC123",
  "title": "Scaling on the right signal: llm-d and KServe in front of vLLM on Kubernetes",
  "projects": [
    {"name": "vLLM", "repo": "https://github.com/vllm-project/vllm", "role": "subject",
     "what": "engine metrics as autoscaling signals", "component": null, "license": "Apache-2.0",
     "named_in": "title"},
    {"name": "KServe", "repo": "https://github.com/kserve/kserve", "role": "subject",
     "what": "autoscaling LLM inference services", "component": null, "license": "Apache-2.0",
     "named_in": "title"},
    {"name": "llm-d", "repo": "https://github.com/llm-d/llm-d", "role": "subject",
     "what": "inference-aware scaling and routing", "component": null, "license": "Apache-2.0",
     "named_in": "title"},
    {"name": "Kubernetes", "repo": "https://github.com/kubernetes/kubernetes", "role": "used",
     "what": "why the Horizontal Pod Autoscaler's signals fail for LLMs",
     "component": {"name": "Horizontal Pod Autoscaler", "repo": null}, "license": "Apache-2.0",
     "named_in": "title"}
  ],
  "not_open": [],
  "no_project": null,
  "note": null,
  "checked_at": "2026-12-04",
  "text_hash": "3f1c0a9d2b7e"
}
```

- `projects`: every `subject` and `used` project, plus the mentions you are sure of. Order: subjects first.
  - `name`: the project's common name. `repo`: as printed by the checker.
  - `role`: `subject`, `used` or `mentioned`.
  - `what`: for `subject` and `used`, the talk's angle on this project in at most ten words, lower case, no
    full stop ("FP8 quantisation support", "RPC backend across old machines"). It is shown next to the talk
    on the project's plaque, so it should tell this talk apart from other talks on the same project. `null`
    for mentions.
  - `component`: `{"name": ..., "repo": ...}` when the talk concerns a specific part, sub-repository or fork
    (see the umbrella and fork rules); `repo` there may be `null`, otherwise it must pass the checker too.
    Else `null`.
  - `license`: as detected (SPDX id where possible).
  - `named_in`: where the proposal names the project: `title`, `abstract`, `notes`, `links` (only via a
    URL), or `inferred` (not named; you worked it out, e.g. from the speaker's repository). Explain every
    `inferred` in `note`.
- `not_open`: only for the talk's main subject when it is not open source:
  `[{"name": "Docker Sandboxes", "status": "proprietary", "url": "https://..."}]`. `status` is one of
  `proprietary`, `SaaS / hosted service`, `source-available (<licence>)`, `public repo, no licence`,
  `not public`, `unclear`. `url` optional.
- `no_project`: `null` if there is at least one `subject` or `used` project. Otherwise one short sentence
  that an organizer can read on the page: "Experience report on running local models; no specific project.",
  "The subject, Docker Sandboxes, is proprietary.", "Devroom opening.", "Code is not public yet."
- `note`: anything a reviewer of your work should know (doubts, an inferred project, a repository you could
  not find). Else `null`.
- `checked_at`: today's date.
- `text_hash`: copy it from the task, character for character. It is a fingerprint of the proposal text you
  read; the page uses it to notice that the speaker edited the proposal after your check.

Rules:
- Only write files for the proposals in your task file; skip a proposal whose file already exists (you were
  restarted). The exception is a task marked `"redo": true`: the speaker edited the proposal after it was
  checked. `previous` holds the earlier result. Read the proposal as it is now, keep what still holds
  (repositories still need the checker), and write the file anew with the task's `text_hash`.
- Write each file as soon as that proposal is done, then validate it:
  `python3 -m json.tool <file> >/dev/null`.
- Stick to what the proposal says. Don't add projects because the topic usually involves them.
- Don't contact anyone, don't log in anywhere, don't edit any other file.

## When you're done
Reply briefly: number of files written; the proposals with no project (code + reason); every project where
you were unsure about the repository, the licence or the role (code, project, one line). Nothing else.

## Common projects (names and repositories, verified 2026-12-04)
Use these names and URLs. The list is not a suggestion to include them, and not complete.

| Name | Repository |
|---|---|
| llama.cpp (incl. ggml, GGUF) | https://github.com/ggml-org/llama.cpp |
| whisper.cpp | https://github.com/ggml-org/whisper.cpp |
| vLLM | https://github.com/vllm-project/vllm |
| LLM Compressor | https://github.com/vllm-project/llm-compressor |
| GuideLLM | https://github.com/vllm-project/guidellm |
| llm-d (all llm-d/* repositories) | https://github.com/llm-d/llm-d |
| Ollama | https://github.com/ollama/ollama |
| KServe | https://github.com/kserve/kserve |
| Kubernetes (core, scheduler, HPA, DRA, ...) | https://github.com/kubernetes/kubernetes |
| Gateway API Inference Extension | https://github.com/kubernetes-sigs/gateway-api-inference-extension |
| Agent Sandbox (kubernetes-sigs) | https://github.com/kubernetes-sigs/agent-sandbox |
| Kueue | https://github.com/kubernetes-sigs/kueue |
| KEDA | https://github.com/kedacore/keda |
| KAI Scheduler | https://github.com/kai-scheduler/KAI-Scheduler |
| HAMi | https://github.com/Project-HAMi/HAMi |
| Istio | https://github.com/istio/istio |
| PyTorch | https://github.com/pytorch/pytorch |
| ExecuTorch | https://github.com/pytorch/executorch |
| TensorFlow | https://github.com/tensorflow/tensorflow |
| ONNX | https://github.com/onnx/onnx |
| tinygrad | https://github.com/tinygrad/tinygrad |
| MLX | https://github.com/ml-explore/mlx |
| IREE | https://github.com/iree-org/iree |
| LLVM (incl. MLIR, Clang) | https://github.com/llvm/llvm-project |
| Apache TVM | https://github.com/apache/tvm |
| OpenVINO | https://github.com/openvinotoolkit/openvino |
| SGLang | https://github.com/sgl-project/sglang |
| Triton Inference Server | https://github.com/triton-inference-server/server |
| Triton (GPU kernel language) | https://github.com/triton-lang/triton |
| NVIDIA Dynamo | https://github.com/ai-dynamo/dynamo |
| LiteLLM | https://github.com/BerriAI/litellm |
| LocalAI | https://github.com/mudler/LocalAI |
| RamaLama | https://github.com/containers/ramalama |
| OGX (formerly Llama Stack) | https://github.com/ogx-ai/ogx |
| LangGraph | https://github.com/langchain-ai/langgraph |
| Model Context Protocol (MCP; spec and SDKs) | https://github.com/modelcontextprotocol/modelcontextprotocol |
| OpenTelemetry (incl. GenAI semantic conventions) | https://github.com/open-telemetry/semantic-conventions for the conventions; otherwise the specific repository |
| Prometheus | https://github.com/prometheus/prometheus |
| Grafana | https://github.com/grafana/grafana |
| Hugging Face Transformers | https://github.com/huggingface/transformers |
| TRL | https://github.com/huggingface/trl |
| LeRobot | https://github.com/huggingface/lerobot |
| Unsloth | https://github.com/unslothai/unsloth |
| Whisper | https://github.com/openai/whisper |
| OpenCode | https://github.com/anomalyco/opencode |
| Codex CLI | https://github.com/openai/codex |
| OpenClaw | https://github.com/openclaw/openclaw |
| OpenShell | https://github.com/ai-openshell/openshell |
| sandbox-runtime (Anthropic) | https://github.com/anthropics/sandbox-runtime |
| Podman | https://github.com/podman-container-tools/podman |
| Moby (the open-source Docker Engine) | https://github.com/moby/moby |
| gVisor | https://github.com/gvisor/gvisor |
| Firecracker | https://github.com/firecracker-microvm/firecracker |
| Kata Containers | https://github.com/kata-containers/kata-containers |
| urunc | https://github.com/urunc-dev/urunc |
| vAccel | https://github.com/nubificus/vaccel |
| CRIU | https://github.com/checkpoint-restore/criu |
| Linux kernel | https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git |
| Mesa | https://gitlab.freedesktop.org/mesa/mesa |
| QEMU | https://gitlab.com/qemu-project/qemu |
| PostgreSQL | https://github.com/postgres/postgres (official mirror) |
| pgvector | https://github.com/pgvector/pgvector |
| DuckDB | https://github.com/duckdb/duckdb |
| Feast | https://github.com/feast-dev/feast |
| MLflow | https://github.com/mlflow/mlflow |
| Temporal | https://github.com/temporalio/temporal |
| Slurm | https://github.com/SchedMD/slurm |
| Tailscale (client) | https://github.com/tailscale/tailscale |
| model-transparency (OpenSSF Model Signing) | https://github.com/sigstore/model-transparency |
