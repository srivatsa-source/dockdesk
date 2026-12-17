"""Stage 10 broken_link false-positive fixes, with near-miss regressions.

Covers the three general causes measured in the round-2 untuned run:
1. Jekyll/Sphinx `.html` links whose `.md` source exists.
2. pymdownx snippet fragments whose relative links resolve against the
   including page.
3. mkdocstrings dotted Python symbol autorefs.
"""

from __future__ import annotations

from pathlib import Path

from dockdesk.discovery import Discovery
from dockdesk.extract.claims import Claim
from dockdesk.facts.index import FactIndex
from dockdesk.verify.engine import verify_claims
from dockdesk.verify.rules.link import verify_link


def _run(root: Path, doc_path: str, target: str):
    disc = Discovery(root).discover()
    index = FactIndex.build(root, disc.code_files)
    claim = Claim.create(
        kind="link",
        doc_path=doc_path,
        line_start=1,
        line_end=1,
        raw_text=f"[x]({target})",
        normalized=target,
    )
    return verify_link(claim, index, disc.all_rel_paths)


def _write(root: Path, rel: str, text: str = "# Doc\n") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_html_link_resolves_to_sibling_markdown(tmp_path: Path) -> None:
    _write(tmp_path, "docs/leaderboards/edit.md")
    finding = _run(tmp_path, "docs/leaderboards/edit.md", "edit.html")
    assert finding.status == "VERIFIED"
    assert "edit.md" in finding.message


def test_html_link_without_markdown_source_still_breaks(tmp_path: Path) -> None:
    _write(tmp_path, "docs/leaderboards/edit.md")
    finding = _run(tmp_path, "docs/leaderboards/edit.md", "missing.html")
    assert finding.status == "BROKEN"
    assert finding.condition == "broken_link"


def test_snippet_link_resolves_by_unique_basename(tmp_path: Path) -> None:
    _write(tmp_path, "docs/snippets/see_also.md")
    _write(tmp_path, "docs/styles/border_align.md")
    finding = _run(tmp_path, "docs/snippets/see_also.md", "./border_align.md")
    assert finding.status == "VERIFIED"
    assert "docs/styles/border_align.md" in finding.message


def test_snippet_link_unresolved_is_unverifiable(tmp_path: Path) -> None:
    _write(tmp_path, "docs/snippets/see_also.md")
    finding = _run(tmp_path, "docs/snippets/see_also.md", "./gone.md")
    assert finding.status == "UNVERIFIABLE"


def test_non_snippet_missing_link_still_breaks(tmp_path: Path) -> None:
    _write(tmp_path, "docs/guide.md")
    finding = _run(tmp_path, "docs/guide.md", "./gone.md")
    assert finding.status == "BROKEN"


def test_mkdocstrings_dotted_symbol_is_unverifiable(tmp_path: Path) -> None:
    _write(tmp_path, "mkdocs.yml", "plugins:\n  - mkdocstrings\n")
    _write(tmp_path, "docs/tutorial.md")
    finding = _run(tmp_path, "docs/tutorial.md", "textual.timer.Timer")
    assert finding.status == "UNVERIFIABLE"
    assert "cross-reference" in finding.message


def test_dotted_symbol_without_mkdocstrings_still_breaks(tmp_path: Path) -> None:
    _write(tmp_path, "docs/tutorial.md")
    finding = _run(tmp_path, "docs/tutorial.md", "textual.timer.Timer")
    assert finding.status == "BROKEN"


def test_vitepress_slug_collapses_dots_and_underscores(tmp_path: Path) -> None:
    _write(tmp_path, "docs/.vitepress/config.ts", "export default {}\n")
    _write(tmp_path, "docs/config/build-options.md", "## build.target\n")
    _write(tmp_path, "docs/config/other.md", "# Other\n")
    finding = _run(tmp_path, "docs/config/other.md", "build-options.md#build-target")
    assert finding.status == "VERIFIED"
    assert finding.message == "link `build-options.md#build-target` is valid"


def test_vitepress_slug_ancestor_is_detected_below_root(tmp_path: Path) -> None:
    _write(tmp_path, "website/.vitepress/config.ts", "export default {}\n")
    env = "website/src/latest/docs/reference/environment.md"
    _write(tmp_path, env, "### TASK_VERBOSE\n")
    _write(tmp_path, "website/src/latest/docs/reference/cli.md", "# CLI\n")
    finding = _run(
        tmp_path, "website/src/latest/docs/reference/cli.md", "environment.md#task-verbose"
    )
    assert finding.status == "VERIFIED"


def test_github_slug_still_used_without_vitepress(tmp_path: Path) -> None:
    _write(tmp_path, "docs/build-options.md", "## build.target\n")
    _write(tmp_path, "docs/other.md", "# Other\n")
    finding = _run(tmp_path, "docs/other.md", "build-options.md#build-target")
    assert finding.status == "BROKEN"
    assert finding.condition == "broken_anchor"


def test_spaced_heading_id_resolves(tmp_path: Path) -> None:
    _write(tmp_path, "docs/dependencies.md", "## In a hurry { #in-a-hurry }\n")
    _write(tmp_path, "docs/dataclasses.md", "# Dataclasses\n")
    finding = _run(tmp_path, "docs/dataclasses.md", "dependencies.md#in-a-hurry")
    assert finding.status == "VERIFIED"


def test_spaced_heading_id_typo_still_breaks(tmp_path: Path) -> None:
    _write(tmp_path, "docs/dependencies.md", "## In a hurry { #in-a-hurry }\n")
    _write(tmp_path, "docs/dataclasses.md", "# Dataclasses\n")
    finding = _run(tmp_path, "docs/dataclasses.md", "dependencies.md#in-a-hurryy")
    assert finding.status == "BROKEN"
    assert finding.condition == "broken_anchor"


def test_sphinx_extensionless_target_resolves_rst(tmp_path: Path) -> None:
    _write(tmp_path, "docs/cli/index.md", "# Commands\n")
    _write(tmp_path, "docs/cli/pip.rst", "pip\n===\n")
    finding = _run(tmp_path, "docs/cli/index.md", "pip")
    assert finding.status == "VERIFIED"


def test_extensionless_target_without_rst_still_breaks(tmp_path: Path) -> None:
    _write(tmp_path, "docs/cli/index.md", "# Commands\n")
    finding = _run(tmp_path, "docs/cli/index.md", "pip")
    assert finding.status == "BROKEN"
    assert finding.condition == "broken_link"


def test_myst_label_target_is_verified(tmp_path: Path) -> None:
    _write(tmp_path, "docs/topics/caching.md", "(wheel-caching)=\n\n# Caching\n")
    _write(tmp_path, "docs/reference/build.md", "# Build\n")
    finding = _run(tmp_path, "docs/reference/build.md", "wheel-caching")
    assert finding.status == "VERIFIED"
    assert "docs/topics/caching.md" in finding.message


def test_missing_myst_label_still_breaks(tmp_path: Path) -> None:
    _write(tmp_path, "docs/topics/caching.md", "# Caching\n")
    _write(tmp_path, "docs/reference/build.md", "# Build\n")
    finding = _run(tmp_path, "docs/reference/build.md", "wheel-caching")
    assert finding.status == "BROKEN"


def test_intersphinx_reference_is_unverifiable(tmp_path: Path) -> None:
    _write(tmp_path, "docs/source/types.rst", "Types\n=====\n")
    finding = _run(tmp_path, "docs/source/types.rst", "python:library/asyncio")
    assert finding.status == "UNVERIFIABLE"
    assert "intersphinx" in finding.message


def test_intersphinx_shaped_link_in_markdown_still_breaks(tmp_path: Path) -> None:
    _write(tmp_path, "docs/source/types.md", "# Types\n")
    finding = _run(tmp_path, "docs/source/types.md", "python:library/asyncio")
    assert finding.status == "BROKEN"


def test_rst_section_reference_is_unverifiable(tmp_path: Path) -> None:
    rst = "CLI\n===\n\nCommand structure\n-----------------\n"
    _write(tmp_path, "docs/architecture/cli.rst", rst)
    finding = _run(tmp_path, "docs/architecture/cli.rst", "Command structure")
    assert finding.status == "UNVERIFIABLE"
    assert "RST section reference" in finding.message


def test_spaced_link_in_markdown_still_breaks(tmp_path: Path) -> None:
    _write(tmp_path, "docs/architecture/cli.md", "# CLI\n")
    finding = _run(tmp_path, "docs/architecture/cli.md", "Command structure")
    assert finding.status == "BROKEN"


def test_build_placeholder_token_is_unverifiable(tmp_path: Path) -> None:
    _write(tmp_path, "docs/de/docs/banner.md", "# Banner\n")
    finding = _run(tmp_path, "docs/de/docs/banner.md", "ENGLISH_VERSION_URL")
    assert finding.status == "UNVERIFIABLE"
    assert "placeholder" in finding.message


def test_plain_caps_path_still_breaks(tmp_path: Path) -> None:
    _write(tmp_path, "docs/guide.md", "# Guide\n")
    finding = _run(tmp_path, "docs/guide.md", "LICENSE")
    assert finding.status == "BROKEN"


def test_gitignored_mkdocs_nav_target_is_unverifiable(tmp_path: Path) -> None:
    _write(tmp_path, ".gitignore", "/docs/reference/cli.md\n")
    _write(tmp_path, "mkdocs.yml", "nav:\n  - reference/cli.md\n")
    _write(tmp_path, "docs/concepts/cert.md", "# Cert\n")
    finding = _run(tmp_path, "docs/concepts/cert.md", "../reference/cli.md#uv")
    assert finding.status == "UNVERIFIABLE"
    assert "generated at build time" in finding.message


def test_gitignored_target_absent_from_nav_still_breaks(tmp_path: Path) -> None:
    _write(tmp_path, ".gitignore", "/docs/reference/cli.md\n")
    _write(tmp_path, "mkdocs.yml", "nav:\n  - guide.md\n")
    _write(tmp_path, "docs/concepts/cert.md", "# Cert\n")
    finding = _run(tmp_path, "docs/concepts/cert.md", "../reference/cli.md#uv")
    assert finding.status == "BROKEN"


def test_nav_target_that_is_not_gitignored_still_breaks(tmp_path: Path) -> None:
    _write(tmp_path, "mkdocs.yml", "nav:\n  - reference/cli.md\n")
    _write(tmp_path, "docs/concepts/cert.md", "# Cert\n")
    finding = _run(tmp_path, "docs/concepts/cert.md", "../reference/cli.md#uv")
    assert finding.status == "BROKEN"


def test_fast_path_link_resolution_public_mkdocs_and_directory_anchor(tmp_path: Path) -> None:
    _write(tmp_path, "mkdocs.yml", "site_name: demo\n")
    _write(tmp_path, "public/assets/logo.png", "png\n")
    _write(tmp_path, "docs/guide/intro.md", "# Intro\n")
    _write(tmp_path, "docs/pkg/README.md", "# Pkg Heading\n")
    _write(
        tmp_path,
        "docs/sub/page.md",
        "[logo](assets/logo.png)\n"
        "[intro](../guide/intro.md#intro)\n"
        "[mk](../../guide/intro.md)\n"
        "[pkg](../pkg#pkg-heading)\n"
        "[bad](../pkg#missing-anchor)\n",
    )
    disc = Discovery(tmp_path).discover()
    idx = FactIndex.build(tmp_path, disc.code_files)
    from dockdesk.extract.markdown import extract_claims_from_file

    claims = extract_claims_from_file(tmp_path / "docs/sub/page.md", tmp_path)
    res = verify_claims(claims, idx, precomputed_paths=disc.all_rel_paths)
    broken = [f.claim.normalized for f in res.findings]
    assert broken == ["../pkg#missing-anchor"]


def test_direct_link_fallbacks_numeric_prefix_public_and_vitepress_include(tmp_path: Path) -> None:
    _write(tmp_path, "mkdocs.yml", "site_name: demo\n")
    _write(tmp_path, "public/banner.png", "png\n")
    _write(tmp_path, "docs/01-intro.md", "# Intro\n")
    _write(tmp_path, "docs/02-guides/index.mdx", "# Guides Index\n")
    _write(tmp_path, "docs/snippets/frag.md", "[unmatched](nope.md)\n")
    _write(tmp_path, "vp/.vitepress/config.ts", "export default {}\n")
    _write(tmp_path, "vp/partials/part.md", "## Partial Section\n")
    _write(
        tmp_path,
        "vp/guide.md",
        "# Top\n<!--@include: ./partials/part.md-->\n",
    )

    assert _run(tmp_path, "docs/sub/page.md", "banner.png").status == "VERIFIED"
    assert _run(tmp_path, "docs/sub/page.md", "../intro").status == "VERIFIED"
    assert _run(tmp_path, "docs/sub/page.md", "../guides").status == "VERIFIED"
    assert _run(tmp_path, "docs/sub/page.md", "../../01-intro.md").status == "VERIFIED"
    assert _run(tmp_path, "docs/snippets/frag.md", "nope.md").status == "UNVERIFIABLE"
    assert _run(tmp_path, "vp/other.md", "guide.md#partial-section").status == "VERIFIED"
    assert _run(tmp_path, "docs/sub/page.md", "/site-route").status == "UNVERIFIABLE"


def test_myst_slash_label_and_missing_slash_label_near_miss(tmp_path: Path) -> None:
    _write(tmp_path, "docs/style/index.md", "(labels/stability-policy)=\n\n# Policy\n")
    _write(tmp_path, "docs/contributing/release.md", "# Release\n")
    assert (
        _run(tmp_path, "docs/contributing/release.md", "labels/stability-policy").status
        == "VERIFIED"
    )
    assert (
        _run(tmp_path, "docs/contributing/release.md", "labels/missing-policy").status
        == "BROKEN"
    )


def test_i18n_locale_dir_fallback_and_broken_translation_near_miss(tmp_path: Path) -> None:
    _write(tmp_path, "docs/en/docs/release-notes.md", "# Release Notes\n")
    _write(tmp_path, "docs/en/docs/newsletter.md", "# Newsletter\n")
    _write(tmp_path, "docs/de/docs/deployment/versions.md", "[RN](../release-notes.md)\n")
    _write(tmp_path, "docs/de/docs/help.md", "[NL](newsletter.md)\n")
    _write(tmp_path, "docs/v1/guide.md", "# Guide\n")

    assert (
        _run(tmp_path, "docs/de/docs/deployment/versions.md", "../release-notes.md").status
        == "VERIFIED"
    )
    assert _run(tmp_path, "docs/de/docs/help.md", "newsletter.md").status == "VERIFIED"
    # Missing even in docs/en/docs/ must stay broken
    assert _run(tmp_path, "docs/de/docs/help.md", "missing-everywhere.md").status == "BROKEN"
    # Non-locale sibling directory without `en/` must stay broken
    assert _run(tmp_path, "docs/v1/guide.md", "newsletter.md").status == "BROKEN"
    # Fast-path verify_claims path also resolves i18n fallback
    disc = Discovery(tmp_path).discover()
    idx = FactIndex.build(tmp_path, disc.code_files)
    from dockdesk.extract.markdown import extract_claims_from_file

    claims = extract_claims_from_file(tmp_path / "docs/de/docs/help.md", tmp_path)
    res = verify_claims(claims, idx, precomputed_paths=disc.all_rel_paths)
    assert res.findings == []
