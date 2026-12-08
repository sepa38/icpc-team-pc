# Third-party notices

icpc-team-pc itself is licensed under the MIT License (see [LICENSE](LICENSE)),
except for the files listed here.

## DOMjudge submit client

- File: [docker/workstation/submit](docker/workstation/submit)
- The command-line submit client of [DOMjudge](https://www.domjudge.org/) 9.0.1,
  byte-for-byte identical to `submit/submit` of the upstream tag
  [9.0.1](https://github.com/DOMjudge/domjudge/tree/9.0.1). The Docker build
  only fills in its base URL.
- License: GNU General Public License, version 2 or (at your option) any later
  version. Full text: [docker/workstation/submit.COPYING](docker/workstation/submit.COPYING).

## Problem sets (not included)

The problem statements and judge data of the ICPC Asia Yokohama Regional
contests are **not** part of this repository. `./icpc fetch` downloads them
from the official ICPC Japan site ([icpc.jp](https://icpc.jp/)); they remain
the property of their authors and the organizers. The judge data may contain
third-party code under its own license (for example testlib).

## Downloaded at build time

The Docker images are built from Ubuntu 24.04 packages and
[PyPy](https://www.pypy.org/) 7.3.15 (MIT License), downloaded from their
official sources; each keeps its own license.
