"""Use the built app the way a person would, before anybody downloads it.

    python packaging/check_build.py dist/Unbubble/Unbubble.exe

The tests run from the source, where every module and file is at hand. The built app has only what
PyInstaller put into it, so a missing one shows up here: it reads a made-up iPhone's messages, saves
them for every purpose and in every format, signs a PDF, checks its own evidence record, and
serves its window. It uses a folder of its own and never touches the messages of this computer.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tests"))
sys.path.insert(0, str(HERE.parent))

import make_fixture  # noqa: E402

from unbubble import __version__  # noqa: E402
from unbubble.exporters import exporters  # noqa: E402
from unbubble.options import PURPOSES  # noqa: E402

PORTS = (47613, 47614, 47615, 47616)


def certificate(path: Path, password: str) -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12

    key = rsa.generate_private_key(65537, 2048)
    name, now = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Build check")]), datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=2)).sign(key, hashes.SHA256()))
    path.write_bytes(pkcs12.serialize_key_and_certificates(b"check", key, cert, None, serialization.BestAvailableEncryption(password.encode())))


def running() -> Optional[tuple[int, dict]]:
    """(port, what it says about itself) of an Unbubble that answers on this computer."""
    for port in PORTS:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=2) as r:
                answer = json.load(r)
        except (OSError, ValueError):  # nobody there, or another program
            continue
        if isinstance(answer, dict) and answer.get("app") == "Unbubble":
            return port, answer
    return None


def check_window(port: int) -> None:
    """The page, and every script and style that it names. The page itself in place of one of them is a missing file."""
    def get(path: str) -> tuple[str, bytes]:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/{path}", timeout=10) as r:
                return r.headers.get_content_type(), r.read()
        except urllib.error.HTTPError as e:
            raise AssertionError(f"/{path} answers with {e.code}") from None

    page = get("")[1]
    text = page.decode("utf-8")
    assert 'id="unbubble"' in text, text[:500]
    parts = [w.lstrip("./") for w in text.replace("'", '"').split('"') if w.lstrip("./").startswith("assets/")]
    assert {p.rpartition(".")[2] for p in parts} >= {"js", "css"}, f"the page names only {parts}"
    for part in parts:
        kind, body = get(part)
        assert body and body != page and kind != "text/html", f"/{part} is missing: {kind} with {len(body)} bytes came in its place"


def main() -> None:
    app = Path(sys.argv[1]).resolve()
    # A second Unbubble leaves the work to the one that runs, so that one's window would be checked instead.
    assert (other := running()) is None, f"another Unbubble already answers on port {other[0]}. Quit it first"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        env = {**os.environ, "GM_DATA_DIR": str(work / "data")}

        def run(*args: object, expect: int = 0, **extra: str) -> None:
            done = subprocess.run([str(app), *map(str, args)], env={**env, **extra}, capture_output=True, timeout=600)
            said = (done.stdout + done.stderr).decode("utf-8", "replace")[-3000:]
            assert done.returncode == expect, f"{args} ended with {done.returncode}, not {expect}\n{said}"
            print("ok  ", *args[:1], *[a for a in args[2:] if not str(a).startswith(tmp)], flush=True)

        phone = work / "phone"
        make_fixture.build(phone, edge_cases=True)
        run("import-db", phone / "HomeDomain/Library/SMS/sms.db", "--contacts",
            phone / "HomeDomain/Library/AddressBook/AddressBook.sqlitedb", "--media", phone / "MediaDomain")
        (manifest,) = (work / "data/archives").glob("*/manifest.json")
        archive = json.loads(manifest.read_text(encoding="utf-8"))
        assert archive["status"] == "ready" and archive["messages"] > 10, archive

        def exported(name: str, *args: object, **extra: str) -> Path:
            run("export", archive["id"], *args, "--out", work / name, **extra)
            (root,) = [p for p in (work / name).iterdir() if p.is_dir()]
            files = [p for p in root.rglob("*") if p.is_file()]
            assert files and all(p.stat().st_size for p in files if p.suffix in (".pdf", ".xlsx", ".html", ".rsmf", ".csv", ".json")), name
            return root

        for purpose in PURPOSES:
            exported(purpose.name, "--for", purpose.name)
        everything = [x.name for x in exporters().values() if x.available]
        root = exported("everything", "--formats", ",".join(everything))
        for suffix in (".pdf", ".xlsx", ".html", ".rsmf", ".csv", ".json", ".txt"):
            assert any(p.suffix == suffix for p in root.rglob("*")), f"no {suffix} among {everything}"

        certificate(work / "me.p12", "open-sesame")
        signed = exported("signed", "--for", "court", "--set", f"evidence.sign_certificate={work / 'me.p12'}",
                          UNBUBBLE_EVIDENCE_SIGN_PASSWORD="open-sesame")
        assert any(b"/ByteRange" in p.read_bytes() for p in signed.rglob("*.pdf")), "no PDF was signed"

        run("verify", signed)
        victim = next(p for p in signed.rglob("*.pdf"))
        victim.write_bytes(victim.read_bytes() + b" ")
        run("verify", signed, expect=6)
        run("search", archive["id"], "the")

        helper = subprocess.Popen([str(app), "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            found = None
            for _ in range(120):
                found = running()
                assert helper.poll() is None, f"the app ended by itself with {helper.returncode}"
                if found:
                    break
                time.sleep(0.5)
            assert found, "the app never answered"
            port, answer = found
            assert answer["version"] == __version__, answer
            check_window(port)
            print("ok   the window, version", answer["version"])
        finally:
            helper.kill()
            helper.wait(20)


if __name__ == "__main__":
    main()
