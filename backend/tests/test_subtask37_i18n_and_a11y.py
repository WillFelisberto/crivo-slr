from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_i18n_pt_br_and_en_key_parity_and_non_empty() -> None:
    i18n_path = REPO_ROOT / "frontend" / "src" / "i18n" / "index.ts"
    text = i18n_path.read_text(encoding="utf-8")

    # Extract interface Dictionary keys
    iface_match = re.search(r"export interface Dictionary \{(.*?)\n\}", text, re.DOTALL)
    assert iface_match is not None
    iface_keys = re.findall(r"^\s+([a-zA-Z0-9_]+):\s*string;", iface_match.group(1), re.MULTILINE)
    assert len(iface_keys) > 100

    pt_match = re.search(r"'pt-BR':\s*\{(.*?)\n  \},\s*\n  en:", text, re.DOTALL)
    en_match = re.search(r"\n  en:\s*\{(.*?)\n  \},\s*\n\};", text, re.DOTALL)
    assert pt_match is not None and en_match is not None

    pt_keys = re.findall(r"^\s+([a-zA-Z0-9_]+):", pt_match.group(1), re.MULTILINE)
    en_keys = re.findall(r"^\s+([a-zA-Z0-9_]+):", en_match.group(1), re.MULTILINE)

    assert set(pt_keys) == set(iface_keys)
    assert set(en_keys) == set(iface_keys)


def test_prisma_svg_i18n_and_a11y_landmarks_present() -> None:
    prisma_tab = (REPO_ROOT / "frontend" / "src" / "components" / "PrismaExportTab.tsx").read_text(
        encoding="utf-8"
    )
    assert "t.prismaSvgHeader" in prisma_tab
    assert "t.prismaSvgIncluded" in prisma_tab
    assert "Studies Included in Review" not in prisma_tab
    assert ">\n                Duplicates Removed" not in prisma_tab

    app_tsx = (REPO_ROOT / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")
    assert 'id="main-content"' in app_tsx
    assert "t.skipToContent" in app_tsx
    assert 'role="tablist"' in app_tsx

    audit_tab = (REPO_ROOT / "frontend" / "src" / "components" / "AuditLogTab.tsx").read_text(
        encoding="utf-8"
    )
    assert "auditSearchPlaceholder" in audit_tab
    assert "auditCategoryAll" in audit_tab
