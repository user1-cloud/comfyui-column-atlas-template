from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import typer
import yaml

from comfyui_column_atlas import SCHEMA_VERSION, __version__
from comfyui_column_atlas.config import (
    config_overrides_from_cli,
    load_config,
    resolve_paths,
)
from comfyui_column_atlas.migrate.legacy import migrate_legacy
from comfyui_column_atlas.pipeline.update import (
    FORCE_STAGES,
    AtlasPipeline,
    UpdateOptions,
)
from comfyui_column_atlas.privacy.redact import configure_logging
from comfyui_column_atlas.privacy.scan import scan_tree
from comfyui_column_atlas.schema.validate import validate_site
from comfyui_column_atlas.sources.base import SourceAdapter
from comfyui_column_atlas.sources.bilibili import BilibiliClient, BilibiliSource
from comfyui_column_atlas.sources.local_crawl import LocalCrawlSource

app = typer.Typer(
    name="atlas",
    help="ComfyUI Column Atlas: index locally archived ComfyUI columns and build a static atlas.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)


def _echo_json(payload: Any) -> None:
    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))


def _fail(message: str, code: int = 2) -> None:
    typer.echo(f"error: {message}", err=True)
    raise typer.Exit(code=code)


def _load(
    config: str,
    local_config: str | None = None,
    *,
    uids: list[str] | None = None,
    comfyui_root: str | None = None,
    lora_dirs: list[str] | None = None,
    output_dir: str | None = None,
    cache_dir: str | None = None,
    strict_mode: bool | None = None,
    base: str | None = None,
):
    overrides = config_overrides_from_cli(
        uids=uids,
        comfyui_root=comfyui_root,
        lora_dirs=lora_dirs,
        output_dir=output_dir,
        cache_dir=cache_dir,
        strict_mode=strict_mode,
        base=base,
    )
    try:
        return load_config(
            config,
            local_config_path=local_config,
            overrides=overrides,
        )
    except FileNotFoundError as exc:
        _fail(str(exc))
    except Exception as exc:  # pydantic validation / YAML errors
        _fail(f"invalid configuration: {exc}")


def _resolve_template_dir(site_dir: Path, explicit: str | None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    if os.environ.get("ATLAS_TEMPLATE_DIR"):
        candidates.append(Path(os.environ["ATLAS_TEMPLATE_DIR"]))
    candidates.append(site_dir / ".atlas-template")
    candidates.append(Path(__file__).resolve().parents[2])
    for candidate in candidates:
        if candidate and (candidate / "frontend" / "package.json").exists():
            return candidate.resolve()
    _fail(
        "template checkout with frontend/ not found; pass --template-dir or set ATLAS_TEMPLATE_DIR"
    )
    raise AssertionError("unreachable")


def _pnpm_command() -> list[str]:
    configured = os.environ.get("ATLAS_PNPM")
    if configured:
        return [configured]
    if os.name == "nt":
        for name in ("pnpm.cmd", "pnpm.exe", "pnpm.bat"):
            found = shutil.which(name)
            if found:
                return [found]
        ps1 = shutil.which("pnpm.ps1")
        if ps1:
            return ["pwsh", "-NoProfile", "-Command", ps1]
    found = shutil.which("pnpm") or shutil.which("pnpm.cjs")
    if found:
        return [found]
    return ["pnpm"]


def _run_build(
    *,
    config: str,
    local_config: str | None,
    base: str | None,
    template_dir: str | None,
    skip_install_check: bool = False,
) -> dict[str, Any]:
    loaded = _load(config, local_config, base=base)
    cfg = loaded.config
    paths = resolve_paths(cfg)
    site_dir = loaded.site_dir
    if not (paths.output_dir / "manifest.json").exists():
        return {"ok": False, "error": "data/manifest.json not found; run `atlas update` first"}
    tpl = _resolve_template_dir(site_dir, template_dir)
    frontend = tpl / "frontend"
    pnpm = _pnpm_command()
    if not (frontend / "node_modules").exists() and not skip_install_check:
        install = subprocess.run(
            [*pnpm, "install", "--frozen-lockfile"],
            cwd=str(frontend),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if install.returncode != 0:
            return {
                "ok": False,
                "error": "frontend dependency install failed",
                "stderr_tail": (install.stderr or install.stdout or "")[-2000:],
            }
    out_dir = site_dir / "dist"
    env = os.environ.copy()
    env["ATLAS_SITE_DIR"] = str(site_dir)
    env["ATLAS_BASE"] = cfg.site.base
    env["ATLAS_OUT_DIR"] = str(out_dir)
    env["ATLAS_TEMPLATE_VERSION"] = __version__
    proc = subprocess.run(
        [*pnpm, "run", "build"],
        cwd=str(frontend),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        return {
            "ok": False,
            "error": "frontend build failed",
            "stdout_tail": (proc.stdout or "")[-2000:],
            "stderr_tail": (proc.stderr or proc.stdout or "")[-3000:],
        }
    return {
        "ok": True,
        "out_dir": str(out_dir),
        "base": cfg.site.base,
        "template_version": __version__,
    }


def _run_update(
    *,
    config: str,
    local_config: str | None,
    uids: list[str] | None,
    comfyui_root: str | None,
    lora_dirs: list[str] | None,
    output_dir: str | None,
    cache_dir: str | None,
    offline: bool,
    skip_fetch: bool,
    force: list[str] | None,
    dry_run: bool,
    strict: bool | None,
) -> tuple[int, dict[str, Any], dict[str, Any] | None, str | None]:
    loaded = _load(
        config,
        local_config,
        uids=uids,
        comfyui_root=comfyui_root,
        lora_dirs=lora_dirs,
        output_dir=output_dir,
        cache_dir=cache_dir,
        strict_mode=True if strict else None,
    )
    cfg = loaded.config
    paths = resolve_paths(cfg)
    force_set = set(force or [])
    unknown = force_set - FORCE_STAGES
    if unknown:
        return 2, {}, None, f"unknown --force stage(s): {', '.join(sorted(unknown))}"
    for warning in loaded.warnings:
        typer.echo(f"warning: {warning}", err=True)
    if not dry_run:
        configure_logging(
            paths.logs_dir / "atlas.log",
            forbidden_strings=cfg.privacy.forbidden_strings,
            env=os.environ,
        )
    cookie = os.environ.get(cfg.sources.bilibili.cookie_env) or None
    try:
        if cfg.sources.local.root:
            local_source: SourceAdapter = LocalCrawlSource(cfg.sources.local.root)
            pipeline = AtlasPipeline(
                config=cfg,
                paths=paths,
                site_dir=loaded.site_dir,
                source=local_source,
                env=os.environ,
            )
            outcome = pipeline.run_update(
                UpdateOptions(
                    offline=offline,
                    skip_fetch=skip_fetch,
                    force=force_set,
                    dry_run=dry_run,
                )
            )
        else:
            with BilibiliClient(
                api_base=cfg.sources.bilibili.api_base,
                cookie=cookie,
                timeout_s=cfg.sources.bilibili.timeout_s,
                max_retries=cfg.sources.bilibili.max_retries,
                request_interval_ms=cfg.sources.bilibili.request_interval_ms,
            ) as client:
                remote_source: SourceAdapter = BilibiliSource(
                    client, page_size=cfg.sources.bilibili.page_size
                )
                pipeline = AtlasPipeline(
                    config=cfg,
                    paths=paths,
                    site_dir=loaded.site_dir,
                    source=remote_source,
                    env=os.environ,
                )
                outcome = pipeline.run_update(
                    UpdateOptions(
                        offline=offline,
                        skip_fetch=skip_fetch,
                        force=force_set,
                        dry_run=dry_run,
                    )
                )
    except RuntimeError as exc:
        return 2, {}, None, str(exc)
    except Exception as exc:
        # Local source construction errors are user-facing configuration errors.
        if cfg.sources.local.root:
            return 2, {}, None, str(exc)
        raise
    return outcome.exit_code, outcome.report, outcome.preview, outcome.error


@app.command("version")
def cmd_version() -> None:
    """Print the CLI version and public schema version."""
    _echo_json({"template_version": __version__, "schema_version": SCHEMA_VERSION})


@app.command("init-site")
def cmd_init_site(
    destination: Path = typer.Argument(..., help="Directory for the new site repository."),
    title: str = typer.Option("My ComfyUI Atlas", "--title", help="Public site title."),
    local_root: str | None = typer.Option(
        None, "--local-root", help="Local archive root written to ignored atlas.local.yaml."
    ),
    comfyui_root: str | None = typer.Option(
        None, "--comfyui-root", help="ComfyUI root written to ignored atlas.local.yaml."
    ),
    template_repo: str | None = typer.Option(
        None, "--template-repo", help="owner/repo written to template.lock.json."
    ),
    ref: str = typer.Option(
        "v1.0.0", "--ref", help="Template tag or commit SHA written to template.lock.json."
    ),
    template_dir: str | None = typer.Option(
        None, "--template-dir", help="Template checkout directory."
    ),
) -> None:
    """Create a local-first site repository skeleton from site-skeleton/."""
    tpl = _resolve_template_dir(Path.cwd(), template_dir)
    skeleton = tpl / "site-skeleton"
    if not skeleton.exists():
        _fail(f"site-skeleton not found under template: {skeleton}")
    dest = destination.resolve()
    if dest.exists() and any(dest.iterdir()):
        _fail(f"destination already exists and is not empty: {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(skeleton, dest, dirs_exist_ok=True)

    local_cfg: dict[str, Any] = {}
    if local_root:
        local_cfg["sources"] = {"local": {"root": str(Path(local_root).expanduser().resolve())}}
    if comfyui_root:
        local_cfg.setdefault("models", {})["comfyui_root"] = str(
            Path(comfyui_root).expanduser().resolve()
        )
    if local_cfg:
        (dest / "atlas.local.yaml").write_text(
            yaml.safe_dump(local_cfg, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
            newline="\n",
        )

    site_cfg_path = dest / "site.config.yaml"
    site_text = site_cfg_path.read_text(encoding="utf-8")
    raw_site = yaml.safe_load(site_text) or {}
    site_block = raw_site.get("site") or {}
    site_block["title"] = title
    raw_site["site"] = site_block
    site_cfg_path.write_text(
        yaml.safe_dump(raw_site, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
        newline="\n",
    )

    lock_path = dest / "template.lock.json"
    lock_obj = json.loads(lock_path.read_text(encoding="utf-8"))
    if template_repo:
        lock_obj["repository"] = template_repo
    lock_obj["ref"] = ref
    lock_path.write_text(
        json.dumps(lock_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    readme_path = dest / "README.md"
    if readme_path.exists():
        readme = readme_path.read_text(encoding="utf-8")
        readme = readme.replace("{{SITE_TITLE}}", title)
        readme = readme.replace("{{TEMPLATE_REPOSITORY}}", str(lock_obj.get("repository")))
        readme = readme.replace("{{TEMPLATE_REF}}", ref)
        readme_path.write_text(readme, encoding="utf-8", newline="\n")

    _echo_json(
        {
            "ok": True,
            "site": str(dest),
            "files": sorted(
                str(p.relative_to(dest)).replace("\\", "/") for p in dest.rglob("*") if p.is_file()
            ),
        }
    )


@app.command("update")
def cmd_update(
    uid: list[str] | None = typer.Option(None, "--uid", help="Override UID set (repeatable)."),
    config: str = typer.Option("atlas.yaml", "--config", help="Public config file."),
    local_config: str | None = typer.Option(
        None, "--local-config", help="Private local config file."
    ),
    comfyui_root: str | None = typer.Option(None, "--comfyui-root", help="ComfyUI root directory."),
    lora_dir: list[str] | None = typer.Option(
        None, "--lora-dir", help="LoRA directory (repeatable)."
    ),
    output_dir: str | None = typer.Option(
        None, "--output-dir", help="Override public data directory."
    ),
    cache_dir: str | None = typer.Option(None, "--cache-dir", help="Override cache directory."),
    offline: bool = typer.Option(False, "--offline", help="No network at all."),
    skip_fetch: bool = typer.Option(
        False, "--skip-fetch", help="Skip Bilibili fetching and reuse cached data."
    ),
    force: list[str] | None = typer.Option(
        None, "--force", help="Force rebuild stage: metadata/hash/media/export."
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Compute and preview without writing any persistent file."
    ),
    strict: bool = typer.Option(
        False, "--strict", help="Fail on partial/degraded results (for CI)."
    ),
) -> None:
    """Fetch sources, parse workflows, match models and export public data."""
    code, report, preview, error = _run_update(
        config=config,
        local_config=local_config,
        uids=uid,
        comfyui_root=comfyui_root,
        lora_dirs=lora_dir,
        output_dir=output_dir,
        cache_dir=cache_dir,
        offline=offline,
        skip_fetch=skip_fetch,
        force=force,
        dry_run=dry_run,
        strict=True if strict else None,
    )
    if error:
        typer.echo(f"error: {error}", err=True)
    if report:
        _echo_json(report)
    if preview is not None:
        _echo_json({"dry_run": preview})
    raise typer.Exit(code=code)


@app.command("validate")
def cmd_validate(
    config: str = typer.Option("atlas.yaml", "--config", help="Public config file."),
    local_config: str | None = typer.Option(
        None, "--local-config", help="Private local config file."
    ),
) -> None:
    """Validate generated data, schema, references and media files."""
    loaded = _load(config, local_config)
    paths = resolve_paths(loaded.config)
    result = validate_site(paths.output_dir, paths.media_dir)
    _echo_json(result.as_dict())
    raise typer.Exit(code=0 if result.ok else 1)


@app.command("build")
def cmd_build(
    base: str | None = typer.Option(
        None, "--base", help="Override site base path, e.g. /my-site/."
    ),
    config: str = typer.Option("atlas.yaml", "--config", help="Public config file."),
    local_config: str | None = typer.Option(
        None, "--local-config", help="Private local config file."
    ),
    template_dir: str | None = typer.Option(
        None, "--template-dir", help="Template checkout directory."
    ),
) -> None:
    """Build the static site into <site>/dist."""
    result = _run_build(
        config=config,
        local_config=local_config,
        base=base,
        template_dir=template_dir,
    )
    _echo_json(result)
    raise typer.Exit(code=0 if result.get("ok") else 1)


@app.command("privacy-scan")
def cmd_privacy_scan(
    root: Path | None = typer.Option(
        None, "--root", help="Root directory to scan (default: current directory)."
    ),
    config: str | None = typer.Option(
        None, "--config", help="Config file to read forbidden strings from."
    ),
    forbidden: list[str] | None = typer.Option(
        None, "--forbidden", help="Additional forbidden string (repeatable)."
    ),
    extra: list[Path] | None = typer.Option(
        None, "--extra", help="Additional file/dir to scan (repeatable)."
    ),
) -> None:
    """Scan public outputs, build artifacts and site files for privacy leaks."""
    scan_root = (root or Path.cwd()).resolve()
    forbidden_strings: list[str] = list(forbidden or [])
    if config:
        loaded = _load(config)
        forbidden_strings.extend(loaded.config.privacy.forbidden_strings)
    result = scan_tree(
        scan_root,
        forbidden_strings=forbidden_strings,
        env=os.environ,
        extra_paths=extra or (),
    )
    _echo_json(result.as_dict())
    raise typer.Exit(code=0 if result.ok else 1)


@app.command("all")
def cmd_all(
    uid: list[str] | None = typer.Option(None, "--uid", help="Override UID set (repeatable)."),
    config: str = typer.Option("atlas.yaml", "--config"),
    local_config: str | None = typer.Option(None, "--local-config"),
    comfyui_root: str | None = typer.Option(None, "--comfyui-root"),
    lora_dir: list[str] | None = typer.Option(None, "--lora-dir"),
    offline: bool = typer.Option(False, "--offline"),
    skip_fetch: bool = typer.Option(False, "--skip-fetch"),
    force: list[str] | None = typer.Option(None, "--force"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    strict: bool = typer.Option(False, "--strict"),
    base: str | None = typer.Option(None, "--base"),
    template_dir: str | None = typer.Option(None, "--template-dir"),
) -> None:
    """Run update -> validate -> build -> privacy-scan in one command."""
    code, report, preview, error = _run_update(
        config=config,
        local_config=local_config,
        uids=uid,
        comfyui_root=comfyui_root,
        lora_dirs=lora_dir,
        output_dir=None,
        cache_dir=None,
        offline=offline,
        skip_fetch=skip_fetch,
        force=force,
        dry_run=dry_run,
        strict=True if strict else None,
    )
    if error:
        typer.echo(f"error: {error}", err=True)
    if report:
        _echo_json(report)
    if preview is not None:
        _echo_json({"dry_run": preview})
    if code != 0 or dry_run:
        raise typer.Exit(code=code)

    loaded = _load(config, local_config)
    paths = resolve_paths(loaded.config)
    val = validate_site(paths.output_dir, paths.media_dir)
    _echo_json({"validate": val.as_dict()})
    if not val.ok:
        raise typer.Exit(code=1)

    build_result = _run_build(
        config=config,
        local_config=local_config,
        base=base,
        template_dir=template_dir,
    )
    _echo_json({"build": build_result})
    if not build_result.get("ok"):
        raise typer.Exit(code=1)

    scan = scan_tree(
        loaded.site_dir,
        forbidden_strings=loaded.config.privacy.forbidden_strings,
        env=os.environ,
    )
    _echo_json({"privacy_scan": scan.as_dict()})
    raise typer.Exit(code=0 if scan.ok else 1)


@app.command("migrate")
def cmd_migrate(
    target: str = typer.Argument(..., help="Migration target; currently only `legacy`."),
    source: Path = typer.Option(..., "--source", help="Legacy data directory (read-only)."),
    config: str = typer.Option("atlas.yaml", "--config"),
    local_config: str | None = typer.Option(None, "--local-config"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Import legacy JSON/SQLite prototype data into the new schema."""
    if target != "legacy":
        _fail(f"unsupported migration target: {target}")
    loaded = _load(config, local_config)
    paths = resolve_paths(loaded.config)
    outcome = migrate_legacy(
        source_dir=source,
        site_dir=loaded.site_dir,
        paths=paths,
        site_config=loaded.config,
        forbidden_strings=loaded.config.privacy.forbidden_strings,
        dry_run=dry_run,
    )
    _echo_json(outcome.report)
    raise typer.Exit(code=outcome.exit_code)


@app.command("export-schemas")
def cmd_export_schemas(
    out: Path = typer.Option(
        Path("schemas/v1"), "--out", help="Output directory for JSON Schema files."
    ),
) -> None:
    """Export public v1 data models as JSON Schema files."""
    from comfyui_column_atlas.schema import v1

    out.mkdir(parents=True, exist_ok=True)
    mapping = {
        "manifest.schema.json": v1.Manifest,
        "authors.schema.json": v1.AuthorsFile,
        "article-index.schema.json": v1.ArticlesIndexFile,
        "article-detail.schema.json": v1.ArticleDetail,
        "models-index.schema.json": v1.ModelsIndexFile,
        "search.schema.json": v1.SearchFile,
        "report.schema.json": v1.Report,
        "build-info.schema.json": v1.BuildInfo,
    }
    written: list[str] = []
    for filename, model in mapping.items():
        schema = model.model_json_schema()
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        path = out / filename
        path.write_text(
            json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        written.append(filename)
    _echo_json({"ok": True, "out": str(out), "files": written})


def main() -> None:
    app()


if __name__ == "__main__":
    main()
