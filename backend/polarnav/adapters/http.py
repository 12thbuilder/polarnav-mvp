"""HTTP helpers for NSIDC's HTTPS file systems (plain Apache/nginx directory listings).

- list_directory(): parses an autoindex page into (filename, last_modified, size).
- download(): retried with exponential backoff, resumes a partial download with a Range
  request, and verifies the byte count against the listing when known.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from ..config import get_settings
from ..logging import log


class SourceUnavailable(RuntimeError):
    """The provider could not be reached or refused the request (network, 4xx/5xx, proxy)."""


@dataclass
class RemoteFile:
    filename: str
    url: str
    last_modified: dt.datetime | None
    size: int | None


# Matches both formats seen on NSIDC servers:
#  <a href="f.nc">f.nc</a>   01-Dec-2026 15:12   399485          (noaadata.apps.nsidc.org)
#  <a href="f.csv">f.csv</a></td><td align="right">2025-08-17 04:40  </td><td align="right">1.7M  (masie_web)
_ROW = re.compile(
    r'<a href="(?P<href>[^"?/.][^"?]*)">[^<]*</a>(?:</td><td[^>]*>)?\s*'
    r'(?P<date>\d{2}-[A-Za-z]{3}-\d{4} \d{2}:\d{2}|\d{4}-\d{2}-\d{2} \d{2}:\d{2})\s*(?:</td><td[^>]*>)?\s*'
    r'(?P<size>[\d.]+[KMG]?|-)')


def _size(tok: str) -> int | None:
    if tok == "-":
        return None
    mult = {"K": 1024, "M": 1024 ** 2, "G": 1024 ** 3}.get(tok[-1])
    return int(float(tok[:-1]) * mult) if mult else int(tok)


def _date(tok: str) -> dt.datetime:
    for f in ("%d-%b-%Y %H:%M", "%Y-%m-%d %H:%M"):
        try:
            return dt.datetime.strptime(tok, f)
        except ValueError:
            pass
    raise ValueError(tok)


def parse_listing(html: str, base_url: str) -> list[RemoteFile]:
    out = []
    for m in _ROW.finditer(html):
        href = m.group("href")
        out.append(RemoteFile(href, base_url.rstrip("/") + "/" + href, _date(m.group("date")), _size(m.group("size"))))
    return out


def _client() -> httpx.Client:
    s = get_settings()
    return httpx.Client(timeout=s.http_timeout_s, follow_redirects=True,
                        headers={"User-Agent": "PolarNav-ingest/0.1 (+decision-support prototype)"})


_retry = retry(reraise=True, stop=stop_after_attempt(get_settings().http_retries),
               wait=wait_exponential(multiplier=2, max=60),
               retry=retry_if_exception_type((httpx.TransportError, httpx.HTTPStatusError)))


@_retry
def _get_text(url: str) -> str:
    with _client() as c:
        r = c.get(url)
        if r.status_code in (403, 404):          # not transient: don't retry
            raise SourceUnavailable(f"{url} -> HTTP {r.status_code}")
        r.raise_for_status()
        return r.text


def list_directory(url: str) -> list[RemoteFile]:
    try:
        return parse_listing(_get_text(url), url)
    except (httpx.HTTPError, SourceUnavailable) as e:
        raise SourceUnavailable(f"cannot list {url}: {e}") from e


@_retry
def _download(url: str, dest: Path, expected_size: int | None) -> None:
    part = dest.with_suffix(dest.suffix + ".part")
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    with _client() as c, c.stream("GET", url, headers=headers) as r:
        if r.status_code in (403, 404):
            raise SourceUnavailable(f"{url} -> HTTP {r.status_code}")
        r.raise_for_status()
        mode = "ab" if r.status_code == 206 else "wb"
        with open(part, mode) as fh:
            for chunk in r.iter_bytes(1 << 16):
                fh.write(chunk)
    got = part.stat().st_size
    if expected_size and abs(got - expected_size) > max(2048, 0.06 * expected_size):
        # listing sizes are rounded for big files ("1.7M"), so compare with tolerance
        part.unlink(missing_ok=True)
        raise httpx.TransportError(f"size mismatch for {url}: got {got}, listing says ~{expected_size}")
    part.replace(dest)


def download(url: str, dest: Path, expected_size: int | None = None) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        _download(url, dest, expected_size)
    except (httpx.HTTPError, SourceUnavailable) as e:
        raise SourceUnavailable(f"download failed {url}: {e}") from e
    log.info("downloaded", url=url, bytes=dest.stat().st_size)
    return dest


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
