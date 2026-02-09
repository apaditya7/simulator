import os
import sys

import uvicorn


def main() -> None:
    # Ensure project root is on sys.path so 'simulator' is importable
    repo_root = os.path.dirname(os.path.abspath(__file__))
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    uvicorn.run("simulator.backend.app:app", host="127.0.0.1", port=8000, reload=True)


if __name__ == "__main__":
    main()

