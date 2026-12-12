"""The owner's Emails section (/admin/emails): every email the site sends, in the owner's words.

The list groups the emails by who gets them. Each email opens in an editor: its subject, the heading of its
designed version, and its message, with the placeholders it can use beside them. Preview writes the email for a
sample trip, plain and designed, without saving; Save checks the wording and makes it the newest version, which
the next email of that kind uses; "Back to the original wording" returns to data.EMAILS. Each save is kept
(services/email_templates).
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ..db import tx
from ..errors import NotFound
from ..services import email_templates as templates
from ..services import notifications
from .deps import TEMPLATES, clock, require_admin

router = APIRouter(prefix="/admin/emails", tags=["admin"], dependencies=[Depends(require_admin)])
NO_STORE = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "same-origin"}


def _email(key: str) -> templates.Email:
    email = templates.EMAILS.get(key)
    if not email:
        raise NotFound("There's no email by that name.")
    return email


@router.get("", response_class=HTMLResponse)
def emails(request: Request):
    with tx() as conn:
        changed = templates.edited(conn)
        subjects = {k: templates.wording(conn, k)["subject"] for k in templates.EMAILS}
    groups = [(title, [e for e in templates.EMAILS.values() if e.group == g]) for g, title in templates.GROUPS]
    return TEMPLATES.TemplateResponse(request, "admin_emails.html", {
        "groups": groups, "changed": changed, "subjects": subjects, "msg": request.query_params.get("msg"),
    }, headers=NO_STORE)


def _editor(request: Request, email: templates.Email, fields: dict, now: datetime, *,
            preview: Optional[dict] = None, err: Optional[str] = None, status_code: int = 200):
    with tx() as conn:
        saved = templates.latest(conn, email.key)
        sample = preview or notifications.preview(conn, email.key, templates.original(email.key) if err else fields,
                                                  now)
    return TEMPLATES.TemplateResponse(request, "admin_email.html", {
        "email": email, "fields": fields, "preview": preview, "err": err, "saved": saved,
        "edited": bool(saved and saved["fields"]), "is_original": fields == templates.original(email.key),
        "placeholders": [(n, templates.PLACEHOLDERS[n][0], n in templates.OPTIONAL, n in email.required,
                          sample["facts"].get(n, "")) for n in email.names],
        "form_labels": templates.FORM_LABELS, "receipt": templates.RECEIPT_FIELDS,
        "msg": request.query_params.get("msg"),
    }, status_code=status_code, headers=NO_STORE)


@router.get("/{key}", response_class=HTMLResponse)
def editor(request: Request, key: str, now: datetime = Depends(clock)):
    email = _email(key)
    with tx() as conn:
        fields = templates.wording(conn, key)
    return _editor(request, email, fields, now)


@router.post("/{key}", response_class=HTMLResponse)
async def save(request: Request, key: str, now: datetime = Depends(clock)):
    email = _email(key)
    form = await request.form()
    given = {f: str(form.get(f) or "") for f in email.fields}
    try:
        fields = templates.check(email, given)
    except templates.TemplateError as e:
        return _editor(request, email, given, now, err=str(e), status_code=422)
    if form.get("action") != "save":
        with tx() as conn:
            sample = notifications.preview(conn, key, fields, now)
        return _editor(request, email, fields, now, preview=sample)
    with tx() as conn:
        changed = templates.save(conn, key, fields, now)
    msg = (f"Saved. The next “{email.label}” email uses this wording." if changed else
           "No change: this wording is already in use.")
    return RedirectResponse(f"/admin/emails/{key}?msg={quote(msg)}", status_code=303, headers=NO_STORE)


@router.post("/{key}/reset")
def reset(key: str, now: datetime = Depends(clock)):
    email = _email(key)
    with tx() as conn:
        changed = templates.save(conn, key, templates.original(key), now)
    msg = (f"Back to the original wording. The next “{email.label}” email uses it." if changed else
           "This email already has the original wording.")
    return RedirectResponse(f"/admin/emails/{key}?msg={quote(msg)}", status_code=303, headers=NO_STORE)
