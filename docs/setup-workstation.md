# GW Knowledge Service — Workstation Setup

This guide brings a new laptop to a working local copy of the service. It is
written for the current implementation: Docker runs the API and PostgreSQL
with pgvector; PDFs and generated Markdown live on the host machine, outside
the container image.

> **Security rule:** keep API keys in your shell environment or your
> organisation's secret manager. Do not commit a `.env` file, a database dump,
> or the documentation corpus to Git.

## What a working copy contains

```mermaid
flowchart LR
  G[Git clone<br/>code + Compose config] --> A[API container]
  D[Host documentation folder<br/>PDF and Markdown] -->|read-only mount| A
  C[Host canonical folder<br/>generated Markdown] <-->|writable mount| A
  A --> P[(PostgreSQL + pgvector<br/>Docker named volume)]
  B[Portable database backup<br/>optional restore] --> P
```

The Git clone alone is deliberately not the whole system. It does not include:

- raw Guidewire documents;
- generated canonical Markdown;
- the database volume, vectors, or usage-audit history;
- API keys.

Bring those across separately when they are needed.

## 1. Install prerequisites

### macOS

Install or confirm:

1. Git.
2. Docker Desktop, then open it and wait until it says it is running.
3. Python 3.12 and [uv](https://docs.astral.sh/uv/) if you will run the CLI or
   test suite outside Docker.
4. Tesseract only if you intend to OCR sparse/scanned PDF pages locally.

Check the basic tools:

```sh
git --version
docker --version
docker compose version
uv --version
tesseract --version  # optional, but required for OCR fallback
```

### Windows

Use **PowerShell 7** (recommended) or PowerShell, and install or confirm:

1. Git for Windows.
2. Docker Desktop for Windows. Start it and wait until its engine is running.
3. Python 3.12 and [uv](https://docs.astral.sh/uv/) if you will run the CLI or
   tests outside Docker.
4. Tesseract for Windows only when local OCR fallback is required.

Check the basic tools in PowerShell:

```powershell
git --version
docker --version
docker compose version
uv --version
tesseract --version  # optional, but required for OCR fallback
```

Docker Desktop must be allowed to access the Windows drive that contains the
corpus and canonical-artifact directories. If you use WSL, run the project
consistently from either Windows/PowerShell or from the WSL filesystem; do not
mix Windows and WSL paths in one Compose invocation.

In PowerShell, use `curl.exe` for curl examples. `curl` can be an alias for
PowerShell's `Invoke-WebRequest`, whose flags do not match Unix curl.

## 2. Clone and prepare the project

```sh
git clone <your-repository-url> gw-knowledge-service
cd gw-knowledge-service
uv sync
```

Do **not** copy a previous laptop's `.env` file into the repository. The
project may read one for local convenience, but it is an opaque local secret
store and must never be inspected, staged, or shared through Git.

## 3. Configure non-secret locations

The configuration reference is [`.env.example`](../.env.example). It documents
variable names and safe sample values, not a file to commit after adding a
real key.

Decide where this laptop will keep its data. For example, on macOS:

```text
/Users/<you>/KnowledgeData/GuidewireCloudDocs       raw source documents
/Users/<you>/KnowledgeData/canonical-documents      generated Markdown
```

On Windows, the equivalent could be:

```text
C:\Users\<you>\KnowledgeData\GuidewireCloudDocs       raw source documents
C:\Users\<you>\KnowledgeData\canonical-documents      generated Markdown
```

The raw source directory is mounted read-only. Canonical Markdown is a
reusable artifact: it can be regenerated from the raw source, but retaining it
avoids repeating extraction/OCR when only embeddings need to be rebuilt.

### macOS: zsh

Export the mount locations in your shell session:

```sh
export KNOWLEDGE_DOCUMENTS_DIR="/Users/<you>/KnowledgeData/GuidewireCloudDocs"
export KNOWLEDGE_CANONICAL_DOCUMENTS_DIR="/Users/<you>/KnowledgeData/canonical-documents"
```

To keep those non-secret locations across terminal sessions, add the two
`export` lines to `~/.zshrc`, then open a new terminal or run:

```sh
source ~/.zshrc
```

`zsh` is the command shell normally used by macOS Terminal. `~/.zshrc` is its
per-user startup file; it is not part of this repository.

### Windows: PowerShell

Set the values for the current PowerShell window:

```powershell
$env:KNOWLEDGE_DOCUMENTS_DIR = 'C:\Users\<you>\KnowledgeData\GuidewireCloudDocs'
$env:KNOWLEDGE_CANONICAL_DOCUMENTS_DIR = 'C:\Users\<you>\KnowledgeData\canonical-documents'
```

To persist those non-secret values for your Windows user, run:

```powershell
[Environment]::SetEnvironmentVariable(
  'KNOWLEDGE_DOCUMENTS_DIR',
  'C:\Users\<you>\KnowledgeData\GuidewireCloudDocs',
  'User'
)
[Environment]::SetEnvironmentVariable(
  'KNOWLEDGE_CANONICAL_DOCUMENTS_DIR',
  'C:\Users\<you>\KnowledgeData\canonical-documents',
  'User'
)
```

Close and reopen PowerShell (and Docker Desktop if it was already running) so
new processes receive the persistent values. The `[Environment]` commands set
your Windows-user environment; they do not change the repository.

## 4. Configure provider credentials safely

The current OpenRouter configuration uses one environment variable for both
the embedding and LLM adapters.

### macOS: zsh

```sh
export OPENROUTER_API_KEY='paste-your-key-here'
```

Store that line in `~/.zshrc` or an approved secret manager, never in Git.
Do not paste the key into issue comments, logs, screenshots, or requests.

For the existing vector corpus, the embedding identity must match the identity
used to create its vector table:

```sh
export EMBEDDING_PROVIDER=openrouter
export OPENROUTER_EMBEDDING_MODEL='liquid/lfm-2.5-embedding-350m:free'
export EMBEDDING_DIMENSIONS=1024
```

To ask real synthesis questions through OpenRouter instead of the deterministic
test double:

```sh
export LLM_PROVIDER=openrouter
export OPENROUTER_LLM_MODEL='<a currently available chat model>'
export SYNTHESIS_ENABLED=true
```

The model name must be currently available to your OpenRouter account. A
`404` from `/chat/completions` commonly means a formerly-free model is no
longer offered under that `:free` slug; choose another available model rather
than treating it as a service-code failure.

### Windows: PowerShell

For the current PowerShell session:

```powershell
$env:OPENROUTER_API_KEY = 'paste-your-key-here'
$env:EMBEDDING_PROVIDER = 'openrouter'
$env:OPENROUTER_EMBEDDING_MODEL = 'liquid/lfm-2.5-embedding-350m:free'
$env:EMBEDDING_DIMENSIONS = '1024'
$env:LLM_PROVIDER = 'openrouter'
$env:OPENROUTER_LLM_MODEL = '<a currently available chat model>'
$env:SYNTHESIS_ENABLED = 'true'
```

To persist the secret for your Windows user, use Windows Credential Manager or
your organisation's secret manager. If you deliberately use a user environment
variable instead, replace the placeholder and run:

```powershell
[Environment]::SetEnvironmentVariable('OPENROUTER_API_KEY', 'paste-your-key-here', 'User')
```

Open a fresh PowerShell window afterwards. Do not put the key in a repository
file, Dockerfile, or committed Compose override.

## 5. Start the local service

Build and start it:

```sh
docker compose up -d --build
docker compose ps
curl -i http://localhost:8000/healthz
```

In Windows PowerShell, the same health check is:

```powershell
curl.exe -i http://localhost:8000/healthz
```

Success looks like two running services: `api` on port `8000` and `db` on port
`5432`, with a `200` health response containing `{"status":"ok","database":"ok"}`.

Useful diagnostics:

```sh
docker compose logs -f api
docker compose logs -f db
docker compose down              # stops containers; preserves the database volume
```

Do not run `docker compose down -v` unless you intentionally want to remove
the local PostgreSQL volume. Restore a backup first if the data matters.

## 6. Restore an existing database (optional, recommended for a second laptop)

Use a portable logical PostgreSQL dump. Do **not** copy the Docker volume and
do **not** put a dump in Git. A dump contains document text, vectors, and
audit records, so transfer it through an approved private location.

### Create the backup on the source laptop

With the database running, choose a secure directory outside the repository.
The commands below create a temporary dump inside the `db` container and copy
it out. This is binary-safe on both macOS and Windows; it avoids PowerShell's
text-redirection pitfalls for a PostgreSQL custom-format dump.

**macOS:**

```sh
mkdir -p /Users/<you>/KnowledgeBackups
backup_path="/Users/<you>/KnowledgeBackups/knowledge-YYYYMMDD.dump"
docker compose exec -T db sh -c 'pg_dump -U knowledge -d knowledge -Fc -f /tmp/knowledge-backup.dump'
docker compose cp db:/tmp/knowledge-backup.dump "$backup_path"
docker compose exec -T db rm -f /tmp/knowledge-backup.dump
```

**Windows PowerShell:**

```powershell
$backupDirectory = Join-Path $env:USERPROFILE 'KnowledgeBackups'
New-Item -ItemType Directory -Force -Path $backupDirectory
$backupPath = Join-Path $backupDirectory 'knowledge-YYYYMMDD.dump'
docker compose exec -T db sh -c 'pg_dump -U knowledge -d knowledge -Fc -f /tmp/knowledge-backup.dump'
docker compose cp db:/tmp/knowledge-backup.dump $backupPath
docker compose exec -T db rm -f /tmp/knowledge-backup.dump
```

`-Fc` creates PostgreSQL's compressed custom dump format. It captures every
current schema/table, including the active embedding-space table, lexical
indexes, and usage audit tables.

Copy that one dump to the work laptop through an approved private channel.

### Restore on the destination laptop

First start only the database. Then copy the dump into the container and
restore it into the local database.

**macOS:**

```sh
docker compose up -d db
backup_path="/Users/<you>/KnowledgeBackups/knowledge-YYYYMMDD.dump"
docker compose cp "$backup_path" db:/tmp/knowledge-restore.dump
docker compose exec -T db pg_restore -U knowledge -d knowledge \
  --clean --if-exists --no-owner --no-privileges /tmp/knowledge-restore.dump
docker compose exec -T db rm -f /tmp/knowledge-restore.dump
docker compose up -d api
```

**Windows PowerShell:**

```powershell
docker compose up -d db
$backupPath = Join-Path $env:USERPROFILE 'KnowledgeBackups\knowledge-YYYYMMDD.dump'
docker compose cp $backupPath db:/tmp/knowledge-restore.dump
docker compose exec -T db pg_restore -U knowledge -d knowledge --clean --if-exists --no-owner --no-privileges /tmp/knowledge-restore.dump
docker compose exec -T db rm -f /tmp/knowledge-restore.dump
docker compose up -d api
```

`--clean --if-exists` replaces objects already present in the destination
database. It affects the **destination database** only; run it only when that
is the intended target.

Verify the restore:

```sh
docker compose ps
curl -s http://localhost:8000/healthz
```

The database backup does not contain the host-mounted PDFs or canonical
Markdown. Copy those separately when the work laptop must ingest new material
or regenerate artifacts.

## 7. Verify retrieval and optional answer synthesis

First test retrieval without spending an LLM synthesis call:

```sh
curl -s http://localhost:8000/v1/knowledge/query \
  -H 'content-type: application/json' \
  -d '{
    "question":"What does genExternalSchemas do?",
    "include_answer":false,
    "include_results":true
  }'
```

Then test the synthesis path only after `LLM_PROVIDER`, `OPENROUTER_LLM_MODEL`,
and `OPENROUTER_API_KEY` are set:

```sh
curl -s http://localhost:8000/v1/knowledge/query \
  -H 'content-type: application/json' \
  -d '{
    "question":"What does genExternalSchemas do?",
    "include_answer":true,
    "include_results":false
  }'
```

The second response should have an `answer` with `[chunk_id]` citation markers.
If the answer is `null` and `warnings` contains `Answer synthesis failed.`,
inspect the safe server metadata with `docker compose logs api`; do not add
credentials to any diagnostic output.

The equivalent PowerShell verification commands avoid shell-specific JSON
quoting and Unix line continuations:

```powershell
$retrievalBody = @{
  question = 'What does genExternalSchemas do?'
  include_answer = $false
  include_results = $true
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://localhost:8000/v1/knowledge/query' -ContentType 'application/json' -Body $retrievalBody

$answerBody = @{
  question = 'What does genExternalSchemas do?'
  include_answer = $true
  include_results = $false
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://localhost:8000/v1/knowledge/query' -ContentType 'application/json' -Body $answerBody
```

## 8. Ingesting documents on the current implementation

The currently implemented CLI is product-root based. Materialise only (no
embedding call) before a full ingestion:

```sh
uv run python -m knowledge_service.ingestion.cli \
  GuidewireCloudDocs/PolicyCenter \
  --materialize-only
```

To embed canonical artifacts, without rereading raw PDFs:

```sh
uv run python -m knowledge_service.ingestion.cli \
  GuidewireCloudDocs/PolicyCenter \
  --reuse-existing-artifacts
```

To run the complete current pipeline:

```sh
uv run python -m knowledge_service.ingestion.cli GuidewireCloudDocs/PolicyCenter
```

The next planned corpus redesign changes this operational model to a
version-first global corpus with filename-based deduplication. Until that work
is implemented, do not mix the new 63-PDF global bucket into the existing
product-root index: build it as a new corpus/index after the redesign is
specified and implemented.

## 9. Final workstation checklist

- [ ] Docker Desktop is running.
- [ ] `docker compose ps` shows healthy `db` and running `api`.
- [ ] `/healthz` returns `200`.
- [ ] Host document and canonical locations are mounted as intended.
- [ ] Provider key is available in the shell, not committed to the repository.
- [ ] The embedding provider/model/dimensions match the restored vector table.
- [ ] A retrieval-only query succeeds.
- [ ] If enabled, a synthesis query succeeds with citations.
