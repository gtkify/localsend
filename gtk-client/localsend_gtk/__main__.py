from __future__ import annotations

import logging
import sys

_HIDDEN_FLAGS = ("--hidden", "--background")


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )

    argv = sys.argv
    start_hidden = any(flag in argv for flag in _HIDDEN_FLAGS)
    argv = [arg for arg in argv if arg not in _HIDDEN_FLAGS]

    from .app import LocalSendApplication

    app = LocalSendApplication(start_hidden=start_hidden)
    return app.run(argv)


if __name__ == "__main__":
    sys.exit(main())
