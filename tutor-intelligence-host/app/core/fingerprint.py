"""The fingerprint of a secret — what may be shown of a value that must not be.

> Der Wert steht in keiner Logzeile, keinem Fehlerkörper, keiner Antwort — auch
> nicht gekürzt.
>
> — order 45 §5, quoted (the same sentence as order 43 §3 and order 44 §5d)

"Not shortened either" rules out the usual way of showing a key (`sk-…a3f9`):
the last four characters of a secret are a piece of the secret. What the console
shows instead is a **hash**, cut to a length someone can compare by eye — and
whoever holds the value can compute the same twelve digits without showing it to
anyone:

```bash
printf %s "$TIH_AGENT_SECRET" | shasum -a 256 | cut -c1-12
```

One function and one number, here in the shared core: the workshop shows the
fingerprint of the agent secret in effect (order 44), the key store the ones of
the keys it holds (order 45), and two implementations of "the same twelve
digits" would be two that can drift.
"""

from __future__ import annotations

import hashlib
from typing import Final

#: Hex digits of a fingerprint — `shasum -a 256 | cut -c1-12`.
FINGERPRINT_LENGTH: Final = 12


def fingerprint(value: str) -> str:
    """The first twelve hex digits of the SHA-256 of the value's UTF-8 bytes."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:FINGERPRINT_LENGTH]


__all__ = ["FINGERPRINT_LENGTH", "fingerprint"]
