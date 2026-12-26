"""Keep active Seed guides aligned with the Kit delivered to derived projects."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "packages/mawflow-seed-kit/src/mawflow_seed_kit/template"


def test_onboarding_uses_current_version_and_empty_component_tree():
    guide = (ROOT / "README.md").read_text()
    assert "[TEMPLATE_VERSION](TEMPLATE_VERSION)" in guide
    assert re.fullmatch(r"v\d+\.\d+\.\d+.*", (ROOT / "TEMPLATE_VERSION").read_text().strip())
    assert "当前统一候选版本为" not in guide
    assert "├── code/\n│   └── README.md" in guide
    for root in (ROOT, KIT):
        assert (root / "code/README.md").is_file()
        cli = (root / "MAWFLOW_CLI.md").read_text()
        assert cli.index("mawflow project init --root . --plan") < cli.index("mawflow component add")


def test_derived_guides_share_portable_references_and_review_only_routing():
    instructions = Path("docs/ai-instructions/instructions")
    pages = [instructions / f"{name}.md" for name in (
        "derived-template-drift-upgrade", "keyword-learning-loop",
        "project-memory-loop", "release-component", "configuration-repair",
        "generate-update-notes", "seed-feedback", "stage-standards")]
    assert set(pages) == {p.relative_to(KIT) for p in (KIT / instructions).glob("*.md")}
    pages += [Path("docs/ai-coding/document-source-capture.md"), Path("docs/intake/event-template.json")]
    pages += [path.relative_to(ROOT) for path in (ROOT / "docs/standards").glob("0?-*.md")]
    for page in pages:
        text = (ROOT / page).read_text()
        assert text == (KIT / page).read_text(), page
        for link in re.findall(r"\]\(([^\s)]+\.md|[^\s)]+\.json)\)", text):
            assert (KIT / page.parent / link).is_file(), (page, link)
    drift = (KIT / pages[0]).read_text()
    assert "authorization_granted=false" in drift
    assert "seed_target_mismatch" in drift
    assert "prompts/codex" not in drift
    release = (KIT / pages[3]).read_text()
    assert "artifacts/release-state/<env>/<deployment_target_key>/<app_key>.json" in release
    assert "--successful-component" in release and "--artifact-file" in release


def test_instructions_distinguish_source_only_and_project_provided_files():
    docs = KIT / "docs/ai-instructions/instructions"
    notes = (docs / "generate-update-notes.md").read_text()
    assert (KIT / "ops/scripts/generate-update-notes.py").is_file()
    assert (ROOT / "tests/test_update_notes.py").is_file()
    assert "tests/test_update_notes.py -q` 是 Seed 源仓的维护测试" in notes
    assert "派生项目仅在已有对应测试和依赖时运行" in notes
    release = (docs / "release-component.md").read_text()
    assert "仅当项目启用发布覆盖层时，按项目提供的 `release/rules.yaml`" in release
    assert "已启用却缺少规则时，暂停受影响的组件发布" in release
    assert "所有发布均须检查敏感信息" in release
    public_docs = ROOT / "docs/public-seed"
    assert (public_docs / "prompt-spec.md").is_file()
    assert "Seed 公开仓库的 [Prompt Spec](prompt-spec.md)" in (public_docs / "quickstart.md").read_text()
