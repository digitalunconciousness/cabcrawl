# Copyright Greybard Diagnostic and Design. AGPL-3.0 with an attribution term: see NOTICE.
"""General-purpose utility functions for the Cabcrawl application."""

from __future__ import annotations

import re
from pathlib import Path

ALLOWED_EXTENSIONS: set[str] = {"png", "jpg", "jpeg", "gif"}


def allowed_file(filename: str) -> bool:
    """Check whether *filename* has an allowed image extension.

    Returns:
        ``True`` when the extension (case-insensitive) is in
        :data:`ALLOWED_EXTENSIONS`, ``False`` otherwise.
    """
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


# The formats an upload may be decoded as. Not "MPO": Pillow opens those through the JPEG
# plugin, and naming it raises KeyError.
UPLOAD_FORMATS = ("JPEG", "PNG", "GIF")
# Largest image decoded, in pixels. A 48 MP phone photo (8064 x 6048) fits; a 200 MP
# "hi-res mode" shot or a crafted file would take most of a gigabyte to decode. Pillow's own
# limit only warns below about 179 MP.
MAX_UPLOAD_PIXELS = 64_000_000


def compress_and_save_image(
    file,
    file_path: str,
    max_size: tuple[int, int] = (1200, 1200),
    quality: int = 85,
) -> bool:
    """Compress and save an uploaded image file.

    Uses Pillow to resize the image so that neither dimension exceeds
    *max_size* and saves it at the given *quality* level. Every upload in the app (machine
    photos, work-order photos, profile pictures) comes through here.

    Only JPEG, PNG and GIF are decoded (Step 5.7): Pillow would otherwise parse any of its ~40
    formats whatever the file is called, and its security advisories live mostly in those
    parsers. Phone cameras' MPO files still open, through the JPEG plugin. The EXIF rotation is
    applied before saving (F-42): phones store portrait photos as landscape pixels plus a flag,
    and the saved JPEG drops the flag, so they used to come out sideways.

    Args:
        file: A file-like object (e.g. ``request.files['photo']``).
        file_path: Destination path on disk.
        max_size: Maximum ``(width, height)`` in pixels.
        quality: JPEG quality (1–100).

    Returns:
        ``True`` on success, ``False`` on error.
    """
    try:
        from PIL import Image, ImageOps

        img = Image.open(file, formats=UPLOAD_FORMATS)
        width, height = img.size          # read from the header; nothing is decoded yet
        if width * height > MAX_UPLOAD_PIXELS:
            return False
        img = ImageOps.exif_transpose(img)

        # Convert RGBA/P modes to RGB for JPEG compatibility
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")

        img.thumbnail(max_size, Image.LANCZOS)
        img.save(file_path, "JPEG", quality=quality, optimize=True)
        return True
    except Exception:
        return False


def get_directory_size(directory: str) -> float:
    """Return the total size of *directory* in megabytes.

    Walks the directory tree and sums file sizes.  Returns ``0.0`` if the
    directory does not exist.
    """
    total_bytes = 0
    dir_path = Path(directory)
    if not dir_path.is_dir():
        return 0.0
    for entry in dir_path.rglob("*"):
        if entry.is_file():
            total_bytes += entry.stat().st_size
    return total_bytes / (1024 * 1024)




def slugify(text: str) -> str:
    """Return a lowercase, hyphenated slug of *text* (a-z, 0-9 and hyphens only)."""
    text = (text or "").lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def generate_unique_barcode(name: str, taken: set[str]) -> str:
    """Build a stable, unique barcode slug from *name*.

    Deterministic from the game name (so a rebuilt DB regenerates the same
    labels), with a numeric suffix only when the base slug is already used by a
    different game (e.g. the video *Batman* vs the pinball *Batman*). The
    chosen slug is added to *taken* so callers can keep it unique across a batch.
    """
    base = (slugify(name) or "game")[:60]
    candidate = base
    n = 2
    while candidate in taken:
        candidate = f"{base}-{n}"
        n += 1
    taken.add(candidate)
    return candidate


def _dedupe(items: list) -> list:
    """Return *items* with duplicates removed, preserving first-seen order."""
    seen: set = set()
    out: list = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _compose_service_notes(entry: dict, platforms: dict) -> str | None:
    """Build a human-readable service block from a roster entry + its platform.

    Merges the platform's shared ``desc``/``faults``/``parts``/``pm`` with the
    entry's own ``risk``/``faults``/``parts``/``notes`` so the recovered record
    carries the maintenance intel, not just the name.
    """
    lines: list[str] = []
    plat = platforms.get(entry.get("platform")) if entry.get("platform") else None

    if plat and plat.get("desc"):
        lines.append(f"Platform: {plat['desc']}")

    risk = entry.get("risk") or []
    if risk:
        lines.append("Risk flags: " + ", ".join(risk))

    faults = _dedupe(
        list(plat.get("faults", []) if plat else []) + list(entry.get("faults") or [])
    )
    if faults:
        lines.append("Known faults: " + "; ".join(faults))

    parts = _dedupe(
        list(plat.get("parts", []) if plat else []) + list(entry.get("parts") or [])
    )
    if parts:
        lines.append("Parts: " + "; ".join(parts))

    if plat and plat.get("pm"):
        lines.append("PM: " + plat["pm"])

    if entry.get("notes"):
        lines.append("Notes: " + entry["notes"])

    return "\n".join(lines) if lines else None


def looks_like_pinball(genre: str | None, name: str | None) -> bool:
    """Whether an existing row is a pinball machine.

    The roster keeps pinball in its own array; the database only has free-text
    ``genre``, which the importer sets to ``"Pinball"``. Both halves of the roster
    work -- this importer and ``scripts/make_roster_map.py`` -- ask the question
    here, so a name that means one machine to one of them cannot mean two to the
    other.
    """
    blob = f"{genre or ''} {name or ''}".lower()
    return "pinball" in blob or "pin-" in blob


def import_games_from_roster(data: dict) -> dict:
    """Import games from a barcade-roster JSON structure into the database.

    Consumes the barcade-roster schema: ``video_games`` / ``pinball`` /
    ``retired`` arrays plus a shared ``meta.platforms`` service dictionary.

    **The roster's own ``slug`` becomes ``Game.barcode``.** This used to generate
    a slug from the name instead, which produced a different identifier from the
    one the roster — and therefore GATBOX, and therefore every QR label — uses:
    ``devil-s-hollow`` against a roster slug of ``devils-hollow``. The two systems
    could not refer to the same machine. An entry with no slug is now an error
    rather than something to invent an answer for.

    Matching is by slug first and name second. Slug is the stable identity: a
    machine entered under a joke name still matches its roster entry once its
    barcode is right, which name matching could never do. Idempotent either way,
    so re-running never duplicates. The caller commits.

    Returns:
        ``{"added": int, "skipped": int, "errors": list[str]}``.
    """
    from app.extensions import db
    from app.models import Game

    platforms = (data.get("meta") or {}).get("platforms") or {}
    result: dict = {"added": 0, "skipped": 0, "errors": []}

    # A name already in the database blocks an import only when it is the *same
    # kind* of machine. The roster really does contain a Batman video game and a
    # Batman pinball, and both have to exist; what the guard is for is the other
    # case -- one machine sitting under a differently-generated barcode, which the
    # mapping script owns and which this importer must not duplicate.
    existing = Game.query.all()
    by_slug = {g.barcode: g for g in existing if g.barcode}
    kinds_by_name: dict[str, set[bool]] = {}
    for g in existing:
        if g.name:
            kinds_by_name.setdefault(g.name.strip().lower(), set()).add(
                looks_like_pinball(g.genre, g.name)
            )

    # (array key, default location, default status, is_pinball)
    sections = [
        ("video_games", "Floor", "Working", False),
        ("pinball", "Floor", "Working", True),
        ("retired", "Warehouse", "Retired", False),
    ]

    for key, default_location, default_status, is_pinball in sections:
        for entry in data.get(key) or []:
            try:
                name = (entry.get("name") or "").strip()
                if not name:
                    result["errors"].append(f"{key}: entry with no name skipped")
                    continue

                slug = (entry.get("slug") or "").strip()
                if not slug:
                    # Never invent one: a made-up slug is a machine GATBOX cannot
                    # find and a label that scans to nothing.
                    result["errors"].append(f"{name}: no slug in the roster entry, skipped")
                    continue

                if slug in by_slug:
                    result["skipped"] += 1
                    continue
                if is_pinball in kinds_by_name.get(name.lower(), set()):
                    # Same name, same kind: one machine carrying a different
                    # barcode. Report it -- the mapping script owns that change,
                    # and silently rewriting identities here would be worse.
                    result["errors"].append(
                        f"{name}: already in the database under a different barcode; "
                        f"roster slug is {slug!r} — map it rather than importing again"
                    )
                    continue

                game = Game(
                    name=name,
                    barcode=slug,
                    manufacturer=(entry.get("mfr") or None),
                    location=default_location,
                    status=default_status,
                    genre="Pinball" if is_pinball else None,
                    notes=_compose_service_notes(entry, platforms),
                )
                db.session.add(game)
                by_slug[slug] = game
                kinds_by_name.setdefault(name.lower(), set()).add(is_pinball)
                result["added"] += 1
            except Exception as exc:  # noqa: BLE001 - report per-entry, keep going
                result["errors"].append(f"{entry.get('name', '?')}: {exc}")

    return result


# Characters a spreadsheet reads as the start of a formula (OWASP's list). Tab and carriage
# return count too: some spreadsheets skip them and then see the "=".
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value):
    """A value for a CSV cell that can't run as a formula when the file opens in a
    spreadsheet (security review, 2026-10-26): text starting like a formula gets a leading
    apostrophe, which spreadsheets show as plain text. Numbers, and every other value,
    are left exactly as they are."""
    if isinstance(value, str) and value.startswith(FORMULA_START):
        return "'" + value
    return value
