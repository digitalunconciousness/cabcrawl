# Copyright Greybard Diagnostic and Design. AGPL-3.0 with an attribution term: see NOTICE.
"""The licence: AGPL-3.0 with an attribution term under its section 7(b) (NOTICE), the source
link section 13 asks a network service to offer, and the credit every copy keeps."""
from __future__ import annotations

import hashlib
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

HEADER = "Copyright Greybard Diagnostic and Design. AGPL-3.0 with an attribution term: see NOTICE."
CREDIT = "Cabcrawl by Greybard Diagnostic and Design"
ORIGINAL = "https://github.com/digitalunconciousness/cabcrawl"

# Not Cabcrawl's own source: documents (CC BY 4.0) and old code kept for the record (docs/), the
# agent skills, files vendored from elsewhere, and the files shared byte-for-byte with GATBOX and
# the tech tracker (their copies must stay identical, so they carry no header of their own).
SKIP_DIRS = ("docs/", ".claude/", ".githooks/", ".github/", "contract/", "static/js/vendor/")
SKIP_FILES = {"static/js/chart.min.js", "scripts/privacy_check.sh", "deploy/release.sh"}
SOURCE_EXT = {".py", ".sh", ".js", ".css", ".html"}


def test_the_licence_is_the_unmodified_agpl_v3():
    with open(os.path.join(ROOT, "LICENSE"), "rb") as fh:
        text = fh.read()
    assert hashlib.sha256(text).hexdigest() == (
        "8486a10c4393cee1c25392769ddd3b2d6c242d6ec7928e1414efff7dfb2f07ef")


def test_every_page_links_to_its_source(client):
    html = client.get("/login").get_data(as_text=True)
    assert 'href="https://github.com/digitalunconciousness/cabcrawl"' in html
    assert "AGPL-3.0" in html


def test_a_modified_deployment_can_point_at_its_own_source(app, client):
    app.config["SOURCE_URL"] = "https://example.org/my-fork"
    assert 'href="https://example.org/my-fork"' in client.get("/login").get_data(as_text=True)


def own_sources():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    for rel in out.decode().split("\0"):
        if not rel or rel.startswith(SKIP_DIRS) or rel in SKIP_FILES:
            continue
        path = os.path.join(ROOT, rel)
        if not os.path.isfile(path):
            continue
        ext = os.path.splitext(rel)[1]
        if ext in SOURCE_EXT:
            yield rel
        elif not ext:
            with open(path, "rb") as fh:
                if fh.read(2) == b"#!":
                    yield rel


def test_every_source_file_names_notice_in_its_header():
    files = list(own_sources())
    missing = []
    for rel in files:
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            head = [fh.readline() for _ in range(3)]
        if not any(HEADER in line for line in head):
            missing.append(rel)
    assert len(files) > 300
    assert not missing


def test_notice_carries_the_term_and_names_files_that_exist():
    with open(os.path.join(ROOT, "NOTICE"), encoding="utf-8") as fh:
        notice = fh.read()
    flat = " ".join(notice.split())
    assert "Copyright 2026 Greybard Diagnostic and Design" in notice
    assert "either version 3 of the License, or (at your option) any later version" in flat
    assert "Additional term under section 7(b)" in notice
    assert f'"{CREDIT}"' in flat and ORIGINAL in flat
    for path in ("static/js/chart.min.js", "static/js/vendor/jsQR.js",
                 "static/js/vendor/jsQR.LICENSE.txt", "static/fonts/", "docs/antislop/LICENSE",
                 "templates/layout.html"):
        assert path in notice and os.path.exists(os.path.join(ROOT, path)), path
    for name in os.listdir(os.path.join(ROOT, "static/js/vendor")):
        if name.endswith(".js"):
            assert f"static/js/vendor/{name}" in notice, f"NOTICE should list {name}"


def test_every_page_credits_the_original_whatever_its_source_url(app, client):
    app.config["SOURCE_URL"] = "https://example.org/my-fork"
    html = client.get("/login").get_data(as_text=True)
    assert f'<a href="{ORIGINAL}" rel="noopener">{CREDIT}</a>' in html
    assert 'href="https://example.org/my-fork"' in html
    assert "no warranty" in html
