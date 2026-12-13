"""Validate the complete input protocol before forwarding any event."""
import math
import string
import unicodedata

KEYS = (
    {f"Key{c}" for c in string.ascii_uppercase}
    | {f"Digit{c}" for c in string.digits}
    | {f"F{i}" for i in range(1, 13)}
    | set("Enter Escape Tab Space Backspace Delete Home End PageUp PageDown ArrowLeft ArrowRight ArrowUp ArrowDown ShiftLeft ShiftRight ControlLeft ControlRight AltLeft AltRight MetaLeft MetaRight Minus Equal BracketLeft BracketRight Backslash Semicolon Quote Backquote Comma Period Slash".split())
)

def _coord(value):
    return type(value) in (int, float) and 0 <= value <= 1 and math.isfinite(value)

def validate_batch(payload):
    if not isinstance(payload, dict) or set(payload) != {"events"}:
        raise ValueError("invalid batch")
    events = payload["events"]
    if not isinstance(events, list) or not 1 <= len(events) <= 64:
        raise ValueError("batch must contain 1–64 events")
    for e in events:
        if not isinstance(e, dict):
            raise ValueError("invalid event")
        kind = e.get("type")
        if kind == "move":
            valid = set(e) == {"type", "x", "y"} and _coord(e["x"]) and _coord(e["y"])
        elif kind == "button":
            valid = (set(e) == {"type", "x", "y", "button", "down"} and _coord(e["x"])
                     and _coord(e["y"]) and e["button"] in ("left", "right") and type(e["down"]) is bool)
        elif kind == "scroll":
            valid = set(e) == {"type", "dx", "dy"} and all(type(e[k]) is int and -100 <= e[k] <= 100 for k in ("dx", "dy"))
        elif kind == "key":
            valid = set(e) == {"type", "code", "down"} and isinstance(e["code"], str) and e["code"] in KEYS and type(e["down"]) is bool
        elif kind == "text":
            valid = (set(e) == {"type", "text"} and isinstance(e["text"], str)
                     and 1 <= len(e["text"]) <= 256
                     and all(unicodedata.category(c) not in ("Cc", "Cs") for c in e["text"]))
        elif kind == "release":
            valid = set(e) == {"type"}
        else:
            valid = False
        if not valid:
            raise ValueError("unsupported or invalid input event")
    return events
