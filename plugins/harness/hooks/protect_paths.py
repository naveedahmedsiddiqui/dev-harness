"""Illustrative file-tool guardrail, not an OS or production security boundary."""
import json
from pathlib import Path
import sys

def protected(raw):
    path = Path(raw)
    return any(p == "secrets" or p == ".env" or p.startswith(".env.") for p in path.parts)

def main():
    try:
        payload = json.load(sys.stdin)
        path = payload.get("tool_input", {}).get("file_path", "")
        if not isinstance(path, str):
            raise ValueError("file_path must be a string")
    except (ValueError, AttributeError):
        print("Invalid hook payload; edit blocked.", file=sys.stderr)
        return 2
    if protected(path):
        print("Protected secret path. Use an approved secret manager.", file=sys.stderr)
        return 2
    return 0

if __name__ == "__main__":
    sys.exit(main())
