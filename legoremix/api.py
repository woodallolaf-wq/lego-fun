"""Optional: community alternate builds (MOCs) from the Rebrickable API.

Needs a free API key from https://rebrickable.com/api/ (set REBRICKABLE_API_KEY
or pass --api-key)."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

API = "https://rebrickable.com/api/v3/lego"


def api_key(cli_value=None):
    return cli_value or os.environ.get("REBRICKABLE_API_KEY")


def alternates(set_num: str, key: str, limit=60):
    url = f"{API}/sets/{urllib.parse.quote(set_num)}/alternates/?page_size={limit}"
    req = urllib.request.Request(url, headers={"Authorization": f"key {key}", "Accept": "application/json",
                                               "User-Agent": "legoremix/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise RuntimeError("Rebrickable rejected the API key") from e
        if e.code == 404:
            return []
        raise RuntimeError(f"Rebrickable API error {e.code}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Could not reach Rebrickable: {e.reason}") from e
    out = []
    for m in data.get("results", []):
        out.append({k: m.get(k) for k in ("set_num", "name", "year", "num_parts", "moc_img_url",
                                          "moc_url", "designer_name", "designer_url")})
    return out
