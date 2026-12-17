"""Turning a caller-supplied ID into one safe URL path segment."""

from urllib.parse import quote


def segment(value: str, name: str) -> str:
    """Return `value` percent-encoded as a single URL path segment.

    Tool arguments come from the model, so an ID can carry anything a prompt
    put there. tuskr_client joins the action onto the API base with urljoin,
    which resolves `..` and follows `/`: a raw "../../project" would move the
    request to another endpoint under the same token. Encoding with
    safe='' turns every `/` into %2F, so the value stays one segment.

    An empty value and the dot segments `.` and `..` are refused outright:
    they are never a valid ID, and urljoin would still treat a bare `.` or
    `..` as navigation. `name` is the argument's name, used in the error.
    """
    text = str(value)
    if text in ("", ".", ".."):
        raise ValueError(f"{name} must be an ID, got {value!r}.")
    return quote(text, safe="")
