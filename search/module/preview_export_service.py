"""Search-owned public API for cross-link preview exports."""

from search.module.preview_export_service_impl import (  # noqa: F401
    build_preview_docx,
    build_preview_html,
    build_preview_pdf,
    build_preview_xlsx,
)


PREVIEW_BUILDERS = {
    "docx": build_preview_docx,
    "html": build_preview_html,
    "pdf": build_preview_pdf,
    "xlsx": build_preview_xlsx,
}

