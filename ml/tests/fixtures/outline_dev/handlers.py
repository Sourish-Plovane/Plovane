"""Request handlers with decorators, overloads and nested classes."""

from __future__ import annotations

import functools
from dataclasses import dataclass, field
from typing import Callable, overload


def route(path: str) -> Callable:
    def wrap(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def inner(*args, **kwargs):
            return fn(*args, **kwargs)
        inner.path = path
        return inner
    return wrap


@dataclass(frozen=True)
class Request:
    path: str
    headers: dict[str, str] = field(default_factory=dict)

    class Meta:
        ordering = ("path",)

        class Inner:
            depth = 2

    @property
    def host(self) -> str:
        return self.headers.get("host", "")

    @staticmethod
    def parse(
        raw: str,
        *,
        strict: bool = False,
    ) -> "Request":
        path, _, rest = raw.partition(" ")
        return Request(path)


@overload
def lookup(key: int) -> int: ...
@overload
def lookup(key: str) -> str: ...
def lookup(key):
    return key


@route("/health")
@functools.lru_cache(maxsize=None)
def health() -> dict:
    return {"ok": True}


handlers = {
    "upper": lambda s: s.upper(),
}


async def stream(
    request: Request,
    chunk: int = 1024,
):
    for i in range(0, 10, chunk):
        yield i
