#!/usr/bin/env bash
# Render contests/rehearsal/problems.html to problems.pdf with headless
# Chromium, in a throwaway Debian container (takes a few minutes: it installs
# Chromium and the fonts every time).  The judge reads the PDF from the
# contests directory, so the new one is served right away.
set -euo pipefail
cd "$(dirname "$0")/.."
docker run --rm -v "$PWD:/work" debian:bookworm-slim sh -c '
  set -e
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
      chromium fonts-texgyre fonts-dejavu-core fonts-liberation2 >/dev/null
  chromium --headless --no-sandbox --disable-gpu --no-pdf-header-footer \
      --print-to-pdf=/tmp/problems.pdf file:///work/problems.html 2>/dev/null
  cp /tmp/problems.pdf /work/problems.pdf
  chown "$(stat -c %u:%g /work/problems.html)" /work/problems.pdf'
echo "wrote contests/rehearsal/problems.pdf"
