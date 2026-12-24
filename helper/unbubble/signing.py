"""Signing PDFs with a certificate the person already has (a .p12 or .pfx file), using pyHanko.

The signature is added to the end of the file and nothing on the pages changes. The password is used
to open the certificate and is never written anywhere. Nothing is sent over the internet, so the time
in a signature is this computer's, and whether a reader trusts the certificate is up to the reader.
"""

from __future__ import annotations

import logging
import os
import warnings
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .settings import OptionsError
from .windows_support import longpath


@dataclass
class Certificate:
    signer: Any
    subject: str
    issuer: str
    sha256: str
    not_before: datetime
    not_after: datetime
    self_made: bool

    def about(self) -> dict:
        return {"subject": self.subject, "issuer": self.issuer, "certificate_sha256": self.sha256, "self_issued": self.self_made,
                "valid_from": self.not_before.isoformat(), "valid_to": self.not_after.isoformat()}

    @property
    def valid_now(self) -> bool:
        return self.not_before <= datetime.now(timezone.utc) <= self.not_after


def _pyhanko() -> Any:
    for name in ("pyhanko", "pyhanko_certvalidator"):  # they report every certificate without a known issuer, with a traceback
        logging.getLogger(name).setLevel(logging.CRITICAL)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # about algorithms of cryptography that aren't used here
        from pyhanko.sign import signers
    return signers


def open_certificate(path: str, password: str) -> Certificate:
    """The certificate and key in a .p12 or .pfx file. Errors name the setting to correct."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.serialization import pkcs12

    try:
        data = Path(path).expanduser().read_bytes()
    except OSError as e:
        raise OptionsError(f"this certificate can't be read: {e.strerror or e}", "sign_certificate") from None
    secret = password.encode("utf-8") or None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            key, cert, _ = pkcs12.load_key_and_certificates(data, secret)
    except ValueError:
        if data[:1] != b"\x30":  # how every PKCS#12 file begins
            raise OptionsError("this isn't a certificate file of the type .p12 or .pfx", "sign_certificate") from None
        raise OptionsError("this password doesn't open the certificate" if password else "the certificate needs its password",
                           "sign_password") from None
    if key is None or cert is None:
        raise OptionsError("this file has no certificate together with its private key, and signing needs both", "sign_certificate")
    signer = _pyhanko().SimpleSigner.load_pkcs12_data(data, other_certs=[], passphrase=secret)
    if signer is None:
        raise OptionsError("this kind of certificate can't be used to sign PDFs", "sign_certificate")
    return Certificate(signer, cert.subject.rfc4514_string(), cert.issuer.rfc4514_string(), cert.fingerprint(hashes.SHA256()).hex(),
                       cert.not_valid_before_utc, cert.not_valid_after_utc, cert.issuer == cert.subject)


def sign_pdf(path: Path, certificate: Certificate) -> None:
    """Sign one PDF in place. The signature is read back and checked before the signed file replaces
    the unsigned one."""
    signers = _pyhanko()
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import validate_pdf_signature
    from pyhanko_certvalidator import ValidationContext

    partial = path.with_name(path.name + ".part")
    try:
        with open(longpath(path), "rb") as src, open(longpath(partial), "w+b") as out:
            writer = IncrementalPdfFileWriter(src)
            names = {s.field_name for s in writer.prev.embedded_signatures}
            field = next(f"Signature{n}" for n in range(1, len(names) + 2) if f"Signature{n}" not in names)
            signers.sign_pdf(writer, signers.PdfSignatureMetadata(field_name=field, md_algorithm="sha256"),
                             signer=certificate.signer, output=out)
            out.seek(0)
            # No trusted issuers and no fetching: only whether the signature fits the file.
            status = validate_pdf_signature(PdfFileReader(out).embedded_signatures[-1], ValidationContext(trust_roots=[], allow_fetching=False))
            if not (status.intact and status.valid):
                raise ValueError("the signature didn't fit the file")
        os.replace(longpath(partial), longpath(path))
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
