#!/usr/bin/env python3
"""Inject the local RailCall publisher pubkey and sign the module bundle."""

import hashlib
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "module.json"
HANDLER_PATH = ROOT / "handlers" / "handler.py"
SIGNATURE_PATH = ROOT / "module.sig"
KEY_PATH = Path.home() / ".railcall" / "marketplace_publisher.json"


def fail(message):
    raise SystemExit("ERROR: " + message)


def atomic_write(path, content, mode=0o644):
    temporary = path.with_name(path.name + ".tmp")
    fd = os.open(temporary, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
    except BaseException:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
    os.replace(temporary, path)
    os.chmod(path, mode)


if not KEY_PATH.is_file():
    fail("publisher key not found; run: railcall market publisher init mufeedcreative")
if KEY_PATH.stat().st_mode & 0o077:
    fail(f"publisher key permissions are too broad; run: chmod 600 {KEY_PATH}")

try:
    key_record = json.loads(KEY_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    handler_bytes = HANDLER_PATH.read_bytes()
except (OSError, ValueError) as error:
    fail(str(error))

seed_hex = str(key_record.get("seed_hex") or "").strip().lower()
pubkey_hex = str(key_record.get("pubkey_hex") or "").strip().lower()
if len(seed_hex) != 64 or len(pubkey_hex) != 64:
    fail("publisher key file does not contain a valid Ed25519 keypair")

try:
    private_key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(seed_hex))
    public_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(pubkey_hex))
except ValueError as error:
    fail("publisher key contains invalid hex: " + str(error))

existing = str(manifest.get("publisher_pubkey") or "")
if existing not in ("PUBLISHER_PUBKEY_HEX", pubkey_hex):
    fail("module.json is already bound to a different publisher key")

manifest["publisher_pubkey"] = pubkey_hex
manifest.pop("signature", None)
canonical = json.dumps(
    manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False
).encode("utf-8")
signed_material = canonical + b"\n" + handler_bytes
signature = private_key.sign(signed_material)
public_key.verify(signature, signed_material)

atomic_write(
    MANIFEST_PATH,
    json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
)
atomic_write(SIGNATURE_PATH, signature.hex() + "\n")

print("READY: module bundle signed and verified")
print("module_id: " + str(manifest.get("id")))
print("publisher_fp: " + pubkey_hex[:16] + "...")
print("bundle_sha256: " + hashlib.sha256(signed_material).hexdigest())
print()
print("Next local QA command:")
print("  python3 scripts/install_local.py")
print("Publish only after the live Pipedrive smoke test:")
print(
    "  railcall market publish . --type=module --category=Revenue "
    "--price=0 --description=DESCRIPTION.md"
)
