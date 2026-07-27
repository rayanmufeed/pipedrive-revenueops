#!/usr/bin/env python3
"""Verify and install this source bundle into the local RailCall station."""

import json
import os
import re
import shutil
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "module.json"
HANDLER_PATH = ROOT / "handlers" / "handler.py"
SIGNATURE_PATH = ROOT / "module.sig"


def fail(message):
    raise SystemExit("ERROR: " + message)


if not SIGNATURE_PATH.is_file():
    fail("module.sig is missing; run: python3 scripts/prepare_module.py")

try:
    manifest_text = MANIFEST_PATH.read_text(encoding="utf-8")
    manifest = json.loads(manifest_text)
    handler_bytes = HANDLER_PATH.read_bytes()
    signature_hex = SIGNATURE_PATH.read_text(encoding="utf-8").strip()
    pubkey_hex = str(manifest.get("publisher_pubkey") or "").strip()
    canonical = json.dumps(
        {key: value for key, value in manifest.items() if key != "signature"},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(pubkey_hex)).verify(
        bytes.fromhex(signature_hex), canonical + b"\n" + handler_bytes
    )
except Exception as error:
    fail("signature verification failed: " + str(error))

module_id = str(manifest.get("id") or "")
safe = re.sub(r"[^A-Za-z0-9._-]", "-", module_id)[:120].strip("_-.")
if not safe:
    fail("module id cannot be converted to an install directory")
target = Path.home() / ".railcall" / "station" / "modules" / safe
if target.exists():
    fail(f"refusing to overwrite existing module: {target}")

(target / "handlers").mkdir(parents=True, exist_ok=False)
try:
    shutil.copy2(MANIFEST_PATH, target / "module.json")
    shutil.copy2(HANDLER_PATH, target / "handlers" / "handler.py")
    shutil.copy2(SIGNATURE_PATH, target / "module.sig")
except BaseException:
    shutil.rmtree(target, ignore_errors=True)
    raise

print("INSTALLED: " + str(target))
print("Now run: railcall studio")
print("Then open Modules and confirm 21 commands loaded with 0 rejected.")
