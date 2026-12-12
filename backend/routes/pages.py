"""HTML page serving routes preserving all existing frontend templates."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["pages"])

PAGE_MAP = {
    "home": "landing_home",
    "analyse": "upload_capture",
    "history": "history",
    "dashboard": "analytics_dashboard",
    "about": "about_help",
}
ALLOWED_PAGES = set(PAGE_MAP.values()) | {"result_page_batch_td_2041"}


def _render_template(request: Request, page_name: str) -> HTMLResponse:
    if page_name not in ALLOWED_PAGES:
        raise HTTPException(status_code=404, detail="Page not found")

    templates_dir = request.app.state.settings.base_dir / "templates"
    template_path = templates_dir / f"{page_name}.html"
    if not template_path.is_file():
        raise HTTPException(status_code=404, detail="Template not found")

    html = template_path.read_text(encoding="utf-8")
    for key, target in PAGE_MAP.items():
        html = html.replace(f'href="#{key}"', f'href="/{target}.html"')

    if '<script src="/static/app.js"></script>' not in html:
        html = html.replace("</body>", '<script src="/static/app.js"></script></body>')
    return HTMLResponse(content=html)


@router.get("/", response_class=HTMLResponse)
def landing_page(request: Request) -> HTMLResponse:
    """Serve the landing home page."""
    return _render_template(request, "landing_home")


@router.get("/{page_name}.html", response_class=HTMLResponse)
def named_page(page_name: str, request: Request) -> HTMLResponse:
    """Serve any of the six existing frontend HTML pages."""
    return _render_template(request, page_name)
