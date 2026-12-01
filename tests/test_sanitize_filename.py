"""Runnable check for SEC-12 hardened sanitize_filename (python -m tests.test_sanitize_filename)."""

from app.services.ingest import sanitize_filename as s

# traversal variants must be rejected (anything whose sanitised name still contains "..")
for bad in [
    "..",
    "top..secret.pdf",
]:
    try:
        s(bad)
        raise AssertionError(f"accepted {bad!r}")
    except ValueError:
        pass

# classic traversal inputs collapse to their safe final segment
assert s("../../etc/passwd") == "passwd"
assert s("a/../b.txt") == "b.txt"
assert s("..\\..\\evil.txt") == "evil.txt"

# null byte rejected
try:
    s("evil\x00.txt")
    raise AssertionError("accepted null byte")
except ValueError:
    pass

# benign names still work
assert s("harmless.pdf") == "harmless.pdf"
assert s("  spaced name.md ") == "spaced name.md"
assert s("plain.txt.") == "plain.txt"      # trailing dot stripped (Windows-invalid)
assert s("name . ") == "name"              # trailing dot+space stripped
assert s("...") == "document.txt"          # all dots → falls back to default
assert s("weird$name!@#.doc") == "weird_name___.doc"

print("SEC-12 sanitize_filename hardened and passing")
