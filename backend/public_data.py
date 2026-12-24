"""HTTPS to fixed public research services. Never accept a user-supplied URL."""

from __future__ import annotations

import json
import os
import re
import threading
import time
from functools import lru_cache
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

HOSTS = {
    "rest.uniprot.org",
    "alphafold.ebi.ac.uk",
    "www.ebi.ac.uk",
    "eutils.ncbi.nlm.nih.gov",
}
ACCESSION = r"(?:[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})(?:-[1-9][0-9]{0,3})?"
RESIDUE = r"[ACDEFGHIKLMNPQRSTVWY][1-9][0-9]{0,5}"
GENE = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,39}"
ALLOWED = threading.BoundedSemaphore(4)


class LookupFailure(ValueError):
    """Safe diagnostic, free of request details, paths and credentials."""


def enabled():
    return os.getenv("REFINEDTPP_ONLINE_LOOKUPS", "1").strip() == "1"


def check_online():
    if not enabled():
        raise LookupFailure("Online lookups are disabled by REFINEDTPP_ONLINE_LOOKUPS.")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url, service, limit=8_000_000):
    check_online()
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in HOSTS:
        raise LookupFailure("Unknown data service.")
    if not ALLOWED.acquire(timeout=3):
        raise LookupFailure("Lookup queue busy. Try again shortly.")
    try:
        request = Request(
            url,
            headers={
                "User-Agent": "Chat-RefinedTPP/1.0",
                "Accept-Encoding": "identity",
            },
        )
        end = time.monotonic() + 30
        with build_opener(NoRedirect).open(request, timeout=15) as response:
            data = bytearray()
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                if len(data) + len(chunk) > limit:
                    raise LookupFailure(
                        f"{service} response too large. Choose a smaller record."
                    )
                if time.monotonic() > end:
                    raise LookupFailure(f"{service} timed out. Please retry.")
                data.extend(chunk)
            return bytes(data)
    except HTTPError as exc:
        raise LookupFailure(
            f"{service} returned HTTP {exc.code}. Check availability or try another source."
        ) from None
    except LookupFailure:
        raise
    except Exception:
        raise LookupFailure(
            f"Could not reach {service}. Check the network and retry."
        ) from None
    finally:
        ALLOWED.release()


def decode(data, service):
    try:
        return json.loads(data)
    except (ValueError, TypeError):
        raise LookupFailure(f"{service} did not return a readable record.") from None


@lru_cache(maxsize=8)
def _record(url, service, hour):
    return decode(fetch(url, service), service)


def record(url, service):
    check_online()
    return _record(url, service, int(time.time() // 3600))


def validated_site(accession, site):
    accession, site = accession.strip().upper(), site.strip().upper()
    if not re.fullmatch(ACCESSION, accession) or not re.fullmatch(RESIDUE, site):
        raise LookupFailure(
            "Enter a UniProt accession and a one-letter residue with a 1-based position (e.g. P00533, N361)."
        )
    return accession, site
