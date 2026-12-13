"""Toistuvat yhteysvirheet lokiin harvakseltaan (esim. kentällä ilman verkkoa).

Sama lähde kirjataan ensimmäisellä kerralla ja sen jälkeen enintään tunnin välein; välissä vain
debug-tasolla. Kun lähde toimii taas, kirjataan kerran, että yhteys palautui.
"""
from __future__ import annotations

import logging
import time

EVERY = 3600.0
_state: dict[str, list] = {}     # lähde → [viimeksi kirjattu (monotonic), epäonnistumisia]


def fail(log: logging.Logger, key: str, level: int, msg: str, *args) -> None:
    now = time.monotonic()
    st = _state.get(key)
    if st is None:
        _state[key] = [now, 1]
        log.log(level, msg, *args)
        return
    st[1] += 1
    if now - st[0] >= EVERY:
        st[0] = now
        log.log(level, msg + " (toistunut %d kertaa)", *args, st[1])
    else:
        log.debug(msg, *args)


def ok(log: logging.Logger, key: str) -> None:
    st = _state.pop(key, None)
    if st is not None:
        log.info("%s: yhteys palautui (%d epäonnistunutta yritystä)", key, st[1])


def failing(key: str) -> int:
    st = _state.get(key)
    return st[1] if st else 0
