"""Read the project's .env file, so the scripts find their keys without the shell having to parse that file."""
import os


def load(path=None):
    path = path or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    if not os.path.exists(path):
        return
    for line in open(path):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value and not os.environ.get(key.strip()):
            os.environ[key.strip()] = value


def river_key():
    """The River key, once the client library is known to be there. Stops with what to do when either is missing."""
    import importlib.util
    if importlib.util.find_spec("river_client") is None:
        raise SystemExit("The River client library is not installed. It needs Python 3.12 or newer:\n"
                         "  python3 -m pip install -r requirements.txt")
    key = os.environ.get("RIVER_API_KEY")
    if not key:
        raise SystemExit("RIVER_API_KEY is not set. Copy .env.example to .env and put your River key in it.")
    return key
