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
from comfyui_column_atlas.collector import (
    collect_archive,
    collect_bilibili,
    run_sync,
)
from comfyui_column_atlas.config import (
    config_overrides_from_cli,
    load_config,
    resolve_paths,
)
from comfyui_column_atlas.parser import (
    ModelResolver,
    ParseError,
    fill_column,
    parse_standalone,
)
from comfyui_column_atlas.privacy.redact import configure_logging
from comfyui_column_atlas.privacy.scan import scan_tree
from comfyui_column_atlas.schema.validate import validate_site
from comfyui_column_atlas.site.publish import PublishOptions, publish_site
from comfyui_column_atlas.site.store import ColumnStore
from comfyui_column_atlas.storage import OriginalStore

app = typer.Typer(
    name="atlas",
    help="ComfyUI Column Atlas: collector, parser and static site layers kept separate.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)
parse_app = typer.Typer(
    help="Parser layer: parse images and fill parsed data into a site column database record.",
    no_args_is_help=True,
)
app.add_typer(parse_app, name="parse")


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
    base: str | None = None,
):
    overrides = config_overrides_from_cli(
        uids=uids,
        comfyui_root=comfyui_root,
        lora_dirs=lora_dirs,
        output_dir=output_dir,
        cache_dir=cache_dir,
        base=base,
    )
    try:
        return load_config(config, local_config_path=local_config, overrides=overrides)
    except FileNotFoundError as exc:
        _fail(str(exc))
    except Exception as exc:  # pydantic validation / YAML errors
        _fail(f"invalid configuration: {exc}")


def _setup_logging(loaded: Any, *, enabled: bool = True) -> None:
    if not enabled:
        return
    paths = resolve_paths(loaded.config)
    configure_logging(
        paths.logs_dir / "atlas.log",
        forbidden_strings=loaded.config.privacy.forbidden_strings,
        env=os.environ,
    )


def _parse_column_ref(column: str) -> tuple[str, str]:
    text = str(column).strip()
    if "/" in text:
        uid, article_id = text.split("/", 1)
    elif ":" in text:
        uid, article_id = text.split(":", 1)
    else:
        raise ValueError("column reference must look like UID/ARTICLE_ID, e.g. 1454195719/53151660")
    uid, article_id = uid.strip(), article_id.strip()
    if not uid or not article_id:
        raise ValueError("column reference must look like UID/ARTICLE_ID")
    return uid, article_id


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
        return {
            "ok": False,
            "error": "data/manifest.json not found; run `atlas publish` (or `atlas all`) first",
        }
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
    from comfyui_column_atlas.site.changelog import fetch_changelog

    changelog_cache = paths.cache_dir / "github-changelog.json"
    fetch_changelog(site_dir, cache_path=changelog_cache, env=env)
    env["ATLAS_CHANGELOG_FILE"] = str(changelog_cache)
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


@app.command("version")
def cmd_version() -> None:
    """Print the CLI version and public schema version."""
    _echo_json({"template_version": __version__, "schema_version": SCHEMA_VERSION})


@app.command("init-site")
def cmd_init_site(
    destination: Path = typer.Argument(..., help="Directory for the new site repository."),
    title: str = typer.Option("My ComfyUI Atlas", "--title", help="Public site title."),
    comfyui_root: str | None = typer.Option(
        None, "--comfyui-root", help="ComfyUI root written to ignored atlas.local.yaml."
    ),
    template_repo: str | None = typer.Option(
        None, "--template-repo", help="owner/repo written to template.lock.json."
    ),
    ref: str = typer.Option(
        "v2.1.1", "--ref", help="Template tag or commit SHA written to template.lock.json."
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


# --------------------------------------------------------------------- layer 3
@app.command("collect")
def cmd_collect(
    config: str = typer.Option("atlas.yaml", "--config", help="Public config file."),
    local_config: str | None = typer.Option(
        None, "--local-config", help="Private local config file."
    ),
    uid: list[str] | None = typer.Option(None, "--uid", help="Override Bilibili UID(s)."),
    archive_root: Path | None = typer.Option(
        None, "--archive-root", help="Import a pre-downloaded local archive instead of Bilibili."
    ),
    refresh: bool = typer.Option(
        False, "--refresh", help="Re-fetch cached article detail JSON from Bilibili."
    ),
) -> None:
    """Layer 3: fetch the account's columns and download originals into the local store."""
    loaded = _load(config, local_config, uids=uid)
    cfg = loaded.config
    paths = resolve_paths(cfg)
    _setup_logging(loaded)
    store = ColumnStore(paths.output_dir)
    originals = OriginalStore(paths.cache_dir, paths.originals_dir)
    for warning in loaded.warnings:
        typer.echo(f"warning: {warning}", err=True)

    if archive_root is not None:
        report = collect_archive(root=archive_root, store=store, originals=originals)
        _echo_json({"source": "archive", **report.to_dict()})
        raise typer.Exit(code=0 if not report.errors else 1)

    cookie = os.environ.get(cfg.sources.bilibili.cookie_env) or None
    report = collect_bilibili(
        config=cfg.sources.bilibili,
        paths=paths,
        store=store,
        originals=originals,
        uids=uid,
        cookie=cookie,
        refresh=refresh,
    )
    _echo_json({"source": "bilibili", **report.to_dict()})
    raise typer.Exit(code=0 if not report.errors else 1)


# --------------------------------------------------------------------- layer 2
@parse_app.command("image")
def cmd_parse_image(
    paths_in: list[Path] = typer.Argument(..., help="Image files to parse."),
    config: str | None = typer.Option(
        None, "--config", help="Config file; defaults to ./atlas.yaml when present."
    ),
    local_config: str | None = typer.Option(None, "--local-config"),
    comfyui_root: str | None = typer.Option(None, "--comfyui-root"),
    lora_dir: list[str] | None = typer.Option(None, "--lora-dir"),
) -> None:
    """Parse arbitrary images and print the result JSON (does not touch any database)."""
    from types import SimpleNamespace

    from comfyui_column_atlas.config.models import AppConfig

    if config is None and not Path("atlas.yaml").is_file() and local_config is None:
        base = Path.cwd().resolve()
        raw = AppConfig().model_dump()
        raw["paths"] = {
            "output_dir": str(base / "data"),
            "media_dir": str(base / "public" / "media"),
            "cache_dir": str(base / ".cache"),
            "originals_dir": str(base / ".originals"),
            "logs_dir": str(base / "logs"),
        }
        if comfyui_root:
            raw["models"]["comfyui_root"] = str(Path(comfyui_root).expanduser().resolve())
        if lora_dir:
            raw["models"]["lora_dirs"] = [str(Path(p).expanduser().resolve()) for p in lora_dir]
        loaded = SimpleNamespace(
            config=AppConfig.model_validate(raw), config_path=base / "atlas.yaml"
        )
    else:
        loaded = _load(
            config or "atlas.yaml",
            local_config,
            comfyui_root=comfyui_root,
            lora_dirs=lora_dir,
        )
    cfg = loaded.config
    paths = resolve_paths(cfg)
    resolver = ModelResolver(config=cfg, paths=paths)
    results = parse_standalone(list(paths_in), resolver=resolver)
    resolver.save()
    if resolver.diagnostics:
        for item in resolver.diagnostics:
            typer.echo(f"diagnostic: {json.dumps(item, ensure_ascii=False)}", err=True)
    _echo_json({"images": results})
    raise typer.Exit(code=0)


def _fill_one(
    *,
    loaded: Any,
    uid: str,
    article_id: str,
    image_files: list[Path] | None,
    force: bool,
    resolver: ModelResolver,
) -> dict[str, Any]:
    paths = resolve_paths(loaded.config)
    store = ColumnStore(paths.output_dir)
    outcome = fill_column(
        store=store,
        uid=uid,
        article_id=article_id,
        config=loaded.config,
        paths=paths,
        image_files=image_files,
        force=force,
        resolver=resolver,
    )
    for diagnostic in outcome.images:
        if diagnostic.error:
            typer.echo(
                f"parse error: {uid}/{article_id} image#{diagnostic.ordinal + 1} "
                f"({diagnostic.image_id}): {diagnostic.error}"
                + (f" [{', '.join(diagnostic.warnings)}]" if diagnostic.warnings else ""),
                err=True,
            )
    return outcome.to_dict()


@parse_app.command("column")
def cmd_parse_column(
    column: str = typer.Argument(
        ..., help="Column reference UID/ARTICLE_ID, e.g. 1454195719/53151660."
    ),
    image: list[Path] | None = typer.Option(
        None,
        "--image",
        help="Image file for each image of the column, in ordinal order (repeatable). "
        "Omit to use locally stored originals matched by original_url.",
    ),
    force: bool = typer.Option(False, "--force", help="Ignore the parse cache and re-parse."),
    config: str = typer.Option("atlas.yaml", "--config"),
    local_config: str | None = typer.Option(None, "--local-config"),
    comfyui_root: str | None = typer.Option(None, "--comfyui-root"),
    lora_dir: list[str] | None = typer.Option(None, "--lora-dir"),
) -> None:
    """Parse images and write the result into one column record of the site database."""
    try:
        uid, article_id = _parse_column_ref(column)
    except ValueError as exc:
        _fail(str(exc))
    loaded = _load(config, local_config, comfyui_root=comfyui_root, lora_dirs=lora_dir)
    _setup_logging(loaded)
    cfg = loaded.config
    paths = resolve_paths(cfg)
    resolver = ModelResolver(config=cfg, paths=paths)
    try:
        payload = _fill_one(
            loaded=loaded,
            uid=uid,
            article_id=article_id,
            image_files=image or None,
            force=force,
            resolver=resolver,
        )
    except ParseError as exc:
        _fail(str(exc))
    resolver.save()
    if resolver.diagnostics:
        for item in resolver.diagnostics:
            typer.echo(f"diagnostic: {json.dumps(item, ensure_ascii=False)}", err=True)
    _echo_json(payload)
    raise typer.Exit(code=0)


@parse_app.command("all")
def cmd_parse_all(
    force: bool = typer.Option(False, "--force", help="Ignore the parse cache and re-parse."),
    config: str = typer.Option("atlas.yaml", "--config"),
    local_config: str | None = typer.Option(None, "--local-config"),
    comfyui_root: str | None = typer.Option(None, "--comfyui-root"),
    lora_dir: list[str] | None = typer.Option(None, "--lora-dir"),
) -> None:
    """Parse every column record in the site database using locally stored originals."""
    loaded = _load(config, local_config, comfyui_root=comfyui_root, lora_dirs=lora_dir)
    _setup_logging(loaded)
    cfg = loaded.config
    paths = resolve_paths(cfg)
    store = ColumnStore(paths.output_dir)
    resolver = ModelResolver(config=cfg, paths=paths)
    results: list[dict[str, Any]] = []
    for uid, article_id in store.list_column_refs():
        try:
            results.append(
                _fill_one(
                    loaded=loaded,
                    uid=uid,
                    article_id=article_id,
                    image_files=None,
                    force=force,
                    resolver=resolver,
                )
            )
        except Exception as exc:
            typer.echo(f"parse error: {uid}/{article_id}: {exc}", err=True)
            results.append({"uid": uid, "article_id": article_id, "error": str(exc)})
    resolver.save()
    if resolver.diagnostics:
        for item in resolver.diagnostics:
            typer.echo(f"diagnostic: {json.dumps(item, ensure_ascii=False)}", err=True)
    error_count = sum(1 for r in results if r.get("error") or int(r.get("error_count", 0) or 0) > 0)
    _echo_json({"columns": results, "columns_with_errors": error_count})
    raise typer.Exit(code=0)


# --------------------------------------------------------------------- layer 1
@app.command("publish")
def cmd_publish(
    config: str = typer.Option("atlas.yaml", "--config"),
    local_config: str | None = typer.Option(None, "--local-config"),
    no_media: bool = typer.Option(False, "--no-media", help="Do not render WebP derivatives."),
    force_media: bool = typer.Option(
        False, "--force-media", help="Re-render all WebP derivatives."
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview changes without writing files."),
) -> None:
    """Layer 1: derive indexes/search/manifest and media from the column database."""
    loaded = _load(config, local_config)
    cfg = loaded.config
    paths = resolve_paths(cfg)
    _setup_logging(loaded, enabled=not dry_run)
    outcome = publish_site(
        config=cfg,
        paths=paths,
        site_dir=loaded.site_dir,
        env=os.environ,
        options=PublishOptions(render_media=not no_media, force_media=force_media, dry_run=dry_run),
    )
    if outcome.error:
        typer.echo(f"error: {outcome.error}", err=True)
    if outcome.report:
        _echo_json(outcome.report)
    if outcome.preview is not None:
        _echo_json({"dry_run": outcome.preview})
    raise typer.Exit(code=outcome.exit_code)


@app.command("validate")
def cmd_validate(
    config: str = typer.Option("atlas.yaml", "--config"),
    local_config: str | None = typer.Option(None, "--local-config"),
) -> None:
    """Validate generated site data, schema, references and media files."""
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
    config: str = typer.Option("atlas.yaml", "--config"),
    local_config: str | None = typer.Option(None, "--local-config"),
    template_dir: str | None = typer.Option(None, "--template-dir"),
) -> None:
    """Build the static site into <site>/dist from the published data."""
    result = _run_build(
        config=config, local_config=local_config, base=base, template_dir=template_dir
    )
    _echo_json(result)
    raise typer.Exit(code=0 if result.get("ok") else 1)


@app.command("privacy-scan")
def cmd_privacy_scan(
    root: Path | None = typer.Option(
        None, "--root", help="Root directory to scan (default: current directory)."
    ),
    config: str | None = typer.Option(None, "--config", help="Config file for forbidden strings."),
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


@app.command("sync")
def cmd_sync(
    uid: list[str] | None = typer.Option(None, "--uid", help="Override Bilibili UID(s)."),
    config: str = typer.Option("atlas.yaml", "--config"),
    local_config: str | None = typer.Option(None, "--local-config"),
    comfyui_root: str | None = typer.Option(None, "--comfyui-root"),
    lora_dir: list[str] | None = typer.Option(None, "--lora-dir"),
    refresh: bool = typer.Option(False, "--refresh", help="Re-fetch cached article details."),
    force_parse: bool = typer.Option(False, "--force-parse", help="Re-parse every column."),
    force_media: bool = typer.Option(False, "--force-media", help="Re-render all derivatives."),
    no_publish: bool = typer.Option(False, "--no-publish", help="Stop after parsing."),
) -> None:
    """Manually triggered local pipeline: download Bilibili columns -> parse -> publish.

    Run by hand on the maintainer's computer; never invoked by GitHub Actions.
    """
    loaded = _load(config, local_config, uids=uid, comfyui_root=comfyui_root, lora_dirs=lora_dir)
    cfg = loaded.config
    paths = resolve_paths(cfg)
    _setup_logging(loaded)
    for warning in loaded.warnings:
        typer.echo(f"warning: {warning}", err=True)
    cookie = os.environ.get(cfg.sources.bilibili.cookie_env) or None
    result = run_sync(
        config=cfg,
        paths=paths,
        site_dir=loaded.site_dir,
        env=os.environ,
        uids=uid,
        cookie=cookie,
        refresh=refresh,
        force_parse=force_parse,
        force_media=force_media,
        publish=not no_publish,
    )
    if result.error:
        typer.echo(f"error: {result.error}", err=True)
    _echo_json(result.to_dict())
    raise typer.Exit(code=result.exit_code)


@app.command("all")
def cmd_all(
    config: str = typer.Option("atlas.yaml", "--config"),
    local_config: str | None = typer.Option(None, "--local-config"),
    force_media: bool = typer.Option(False, "--force-media"),
    base: str | None = typer.Option(None, "--base"),
    template_dir: str | None = typer.Option(None, "--template-dir"),
) -> None:
    """Run publish -> validate -> build -> privacy-scan in one command."""
    loaded = _load(config, local_config, base=base)
    cfg = loaded.config
    paths = resolve_paths(cfg)
    _setup_logging(loaded)
    pub = publish_site(
        config=cfg,
        paths=paths,
        site_dir=loaded.site_dir,
        env=os.environ,
        options=PublishOptions(render_media=True, force_media=force_media),
    )
    if pub.error:
        typer.echo(f"error: {pub.error}", err=True)
    _echo_json({"publish": pub.report})
    if pub.exit_code != 0:
        raise typer.Exit(code=pub.exit_code)

    val = validate_site(paths.output_dir, paths.media_dir)
    _echo_json({"validate": val.as_dict()})
    if not val.ok:
        raise typer.Exit(code=1)

    build_result = _run_build(
        config=config, local_config=local_config, base=base, template_dir=template_dir
    )
    _echo_json({"build": build_result})
    if not build_result.get("ok"):
        raise typer.Exit(code=1)

    scan = scan_tree(
        loaded.site_dir,
        forbidden_strings=cfg.privacy.forbidden_strings,
        env=os.environ,
    )
    _echo_json({"privacy_scan": scan.as_dict()})
    raise typer.Exit(code=0 if scan.ok else 1)


@app.command("export-schemas")
def cmd_export_schemas(
    out: Path = typer.Option(
        Path("schemas/v2"), "--out", help="Output directory for JSON Schema files."
    ),
) -> None:
    """Export public v2 data models as JSON Schema files."""
    from comfyui_column_atlas.schema import v2

    out.mkdir(parents=True, exist_ok=True)
    mapping = {
        "manifest.schema.json": v2.Manifest,
        "authors.schema.json": v2.AuthorsFile,
        "article-index.schema.json": v2.ArticlesIndexFile,
        "article-detail.schema.json": v2.ArticleDetail,
        "models-index.schema.json": v2.ModelsIndexFile,
        "search.schema.json": v2.SearchFile,
        "build-info.schema.json": v2.BuildInfo,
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
