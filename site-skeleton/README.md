# {{SITE_TITLE}}

A static ComfyUI column atlas generated from public Bilibili columns. Site scope, UIDs, locales and base path are read from `atlas.yaml`, `site.config.yaml` and `template.lock.json`; the generic frontend and scripts live in the template repository.

- Template repository: `{{TEMPLATE_REPOSITORY}}`
- Locked template ref: `{{TEMPLATE_REF}}`

## Repository layout

| Path | Purpose |
| --- | --- |
| `atlas.yaml` | Public collection configuration: UIDs, fetch policy, output paths, media rules. |
| `site.config.yaml` | Public site metadata: title, description, locales, base path. |
| `template.lock.json` | Template repository and tag/commit used by Actions and local builds. |
| `content/<locale>/about.md` | Site-level copy for each locale. |
| `data/` | Generated, sanitized public JSON (committed). |
| `public/media/` | Generated thumbnails and previews only (committed). |
| `state/` | Public-safe incremental state: hashes, matches, column summaries (committed). |
| `dist/` | Static site build output (ignored). |

Private files that must never be committed: `atlas.local.yaml`, `.env`, `.cache/`, `.originals/`, `logs/`, `.venv/`, `.atlas-template/`.

## Updating data

Local machine (from this repository):

```powershell
# 1. Install the locked template next to this repository (or pass --template-dir).
# 2. Run update, validation and static build:
atlas update --config atlas.yaml
atlas validate --config atlas.yaml
atlas build --config atlas.yaml --template-dir ..\comfyui-column-atlas-template
atlas privacy-scan --root . --config atlas.yaml
```

Optional credentials are injected through environment variables only (`BILIBILI_COOKIE`, `CIVITAI_TOKEN`); they never belong in YAML or commits. Without a cookie the updater tries public access first and degrades to cached data when Bilibili rejects the request.

## GitHub Actions

- `validate.yml`: runs on pull requests with no secrets. Validates config, data schema, media, frontend tests, static build and privacy scan.
- `update-data.yml`: manual or scheduled update. Injects optional secrets, runs update + validation + privacy scan, and commits only `data/`, `state/`, `public/media/` using the GitHub Actions bot identity.
- `deploy-pages.yml`: builds and deploys the static site from `main` after validation. Only `dist/` is uploaded to Pages.

## Data schema, privacy and troubleshooting

- Public schema files are exported by the template at `schemas/v1/`.
- See the template's `docs/data-schema.md`, `docs/privacy.md` and `docs/deployment.md` for details.
- A failed first build refuses to write empty data; an incremental run keeps the last valid data and reports `partial` or `degraded` in `data/report.json`.

## Attribution

Images and columns remain the copyright of their original authors. This repository only keeps public metadata, sanitized derivatives and links to original Bilibili columns. See `ATTRIBUTION.md` and the About page.