"""The language model on this server, through Ollama's HTTP API.

One blocking request at a time: the service runs a single model and a single
request, and other users of the machine queue behind us (D-012). Every way
the call can fail (nothing listening, a timeout because someone else's
request is ahead of ours, an error status, an empty answer) is one exception,
:class:`Unavailable`, which the job answers with the template.

Standard library only, so the refresh pass needs nothing installed for this.
"""

from __future__ import annotations

import json
import urllib.request

__all__ = ["OllamaWriter", "Unavailable", "TIMEOUT_S"]

TIMEOUT_S = 120.0
# The settings the benchmark was run with. num_predict caps a runaway answer at about
# twice the longest note the check accepts.
_OPTIONS = {"temperature": 0.4, "num_ctx": 4096, "num_predict": 400}
_KEEP_ALIVE = "2m"                           # loaded across one pass's notes, then released


class Unavailable(Exception):
    """The language model could not be reached or did not answer in time."""


class OllamaWriter:
    def __init__(self, url: str, model: str, *, timeout: float = TIMEOUT_S) -> None:
        self.url = url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def write(self, system: str, prompt: str, *, seed: int) -> str:
        payload = {
            "model": self.model, "stream": False, "think": False, "keep_alive": _KEEP_ALIVE,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": prompt}],
            "options": {**_OPTIONS, "seed": seed},
        }
        request = urllib.request.Request(
            f"{self.url}/api/chat", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        try:
            # Not streamed, so nothing arrives until the answer is complete and the
            # socket timeout bounds the whole generation.
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                text = json.loads(response.read())["message"]["content"]
        except (OSError, ValueError, KeyError, TypeError) as exc:      # URLError is an OSError
            raise Unavailable(f"{type(exc).__name__}: {exc}"[:200]) from exc
        if not text.strip():
            raise Unavailable("empty answer")
        return text
