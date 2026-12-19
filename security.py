"""Authentication helpers, CSRF protection, input cleaning and safe image uploads."""
import functools
import os
import re
import secrets
import uuid

from flask import abort, current_app, flash, g, redirect, request, session, url_for
from PIL import Image, UnidentifiedImageError


# ----- CSRF -----------------------------------------------------------------
def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


def validate_csrf():
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
        expected = session.get("_csrf", "")
        if not expected or not secrets.compare_digest(sent, expected):
            abort(400, "Your session expired or the form was invalid. Please go back and try again.")


# ----- Access control -------------------------------------------------------
def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please sign in to continue.", "info")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def roles_required(*roles):
    def decorator(view):
        @functools.wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                flash("Please sign in to continue.", "info")
                return redirect(url_for("auth.login", next=request.path))
            if g.user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def is_staff():
    return g.user is not None and g.user["role"] in ("admin", "sysadmin")


# ----- Input cleaning -------------------------------------------------------
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(value, max_len=500, multiline=False):
    value = _CONTROL.sub("", value or "")
    if multiline:
        value = re.sub(r"[ \t]+", " ", value)
        value = re.sub(r"\n{3,}", "\n\n", value)
    else:
        value = re.sub(r"\s+", " ", value)
    return value.strip()[:max_len]


def valid_email(value):
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value or "")) and len(value) <= 120


def password_problem(pw):
    if len(pw or "") < 8:
        return "Password must be at least 8 characters."
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        return "Password must include at least one letter and one number."
    return None


# ----- Uploads --------------------------------------------------------------
def upload_root():
    return os.path.abspath(current_app.config["UPLOAD_FOLDER"])


def upload_path(rel):
    """Resolve a stored relative path safely inside the upload folder (or None)."""
    if not rel:
        return None
    full = os.path.abspath(os.path.join(upload_root(), rel))
    if not full.startswith(upload_root() + os.sep) or not os.path.isfile(full):
        return None
    return full


def save_image(file_storage, subfolder="items"):
    """Validate, sanitise and store an uploaded photo.

    Returns (relative_path, error). The image is re-encoded as JPEG so EXIF data
    (such as GPS coordinates) and any embedded payload are discarded.
    """
    if not file_storage or not file_storage.filename:
        return None, None
    ext = file_storage.filename.rsplit(".", 1)[-1].lower() if "." in file_storage.filename else ""
    if ext not in current_app.config["ALLOWED_EXTENSIONS"]:
        return None, "Photos must be JPG, JPEG, PNG or WEBP files."
    try:
        img = Image.open(file_storage.stream)
        img.verify()
        file_storage.stream.seek(0)
        img = Image.open(file_storage.stream)
        if img.format not in ("JPEG", "PNG", "WEBP"):
            return None, "That file is not a valid image."
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.split()[-1])
            img = bg
        else:
            img = img.convert("RGB")
        img.thumbnail((1280, 1280))
        rel = f"{subfolder}/{uuid.uuid4().hex}.jpg"
        full = os.path.join(upload_root(), rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        img.save(full, "JPEG", quality=88)
        return rel, None
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return None, "That file could not be read as an image."
