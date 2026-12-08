# icpc-team-pc -- virtual ICPC contests on one team PC shared by three people
# (language environment of the ICPC 2026 Yokohama Regional)
#
#   base         Ubuntu 24.04.5 LTS + GCC 13 + Python 3.9.18 (PyPy 7.3.15)
#   vsix         packages the ICPC Keyboard VSCode extension
#   workstation  the team PC: compile/run commands, submit, printfile
#   judge        DOMjudge-compatible mock judge server
#
# The images contain no contest: the judge reads contests/ (problems, judge
# data) from a bind mount, see compose.yaml.  Build context: the repository root.

############################################################ base
FROM ubuntu:24.04 AS base

ENV DEBIAN_FRONTEND=noninteractive \
    TZ=Asia/Tokyo \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
        gcc g++ libc6-dev \
        python3 \
        ca-certificates curl bzip2 tzdata procps \
 && ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone \
 && rm -rf /var/lib/apt/lists/*

# Python 3: Python 3.9.18 implemented using PyPy 7.3.15, at /usr/local/bin/pypy3
ARG PYPY_NAME=pypy3.9-v7.3.15-linux64
ARG PYPY_SHA256=f062be307200bde434817e1620cebc13f563d6ab25309442c5f4d0f0d68f0912
RUN curl -fsSL -o /tmp/pypy.tar.bz2 "https://downloads.python.org/pypy/${PYPY_NAME}.tar.bz2" \
 && echo "${PYPY_SHA256}  /tmp/pypy.tar.bz2" | sha256sum -c - \
 && tar -xjf /tmp/pypy.tar.bz2 -C /opt \
 && rm /tmp/pypy.tar.bz2 \
 && ln -s /opt/${PYPY_NAME}/bin/pypy3 /usr/local/bin/pypy3 \
 && (/usr/local/bin/pypy3 -m compileall -q /opt/${PYPY_NAME}/lib/pypy3.9 >/dev/null 2>&1 || true) \
 && /usr/local/bin/pypy3 --version && g++ --version | head -1

# compileg++ / runcpp / compilepython3 / runpython3
COPY --chmod=755 docker/base/bin/ /usr/local/bin/

############################################################ vsix
FROM base AS vsix
COPY vscode-extension/ /src/
RUN python3 /src/build_vsix.py /icpc-keyboard.vsix

############################################################ workstation
FROM base AS workstation

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
        gdb vim nano less git socat bash-completion \
        python3-requests python3-magic \
 && rm -rf /var/lib/apt/lists/*

# The team account (uid 1000, like the first user on the contest PC).
RUN userdel -r ubuntu >/dev/null 2>&1 || true \
 && useradd -m -u 1000 -s /bin/bash team \
 && echo '. ~/.bash_icpc' >> /home/team/.bashrc

# submit: the official DOMjudge 9.0.1 command-line client, unmodified except
# for the preconfigured base URL (which the client is meant to have set).
COPY --chmod=755 docker/workstation/submit /usr/local/bin/submit
RUN sed -i "s|^baseurl = ''\$|baseurl = 'http://domjudge/'|" /usr/local/bin/submit \
 && grep -q "^baseurl = 'http://domjudge/'\$" /usr/local/bin/submit
COPY --chmod=755 docker/workstation/printfile /usr/local/bin/printfile
COPY --chmod=755 docker/workstation/entrypoint.sh /usr/local/sbin/entrypoint.sh
COPY --chmod=755 docker/workstation/icpc-home-sync /usr/local/sbin/icpc-home-sync

COPY --chown=team:team docker/workstation/home/ /home/team/
RUN chmod 600 /home/team/.netrc \
 && install -d -o team -g team /home/team/samples

COPY --from=vsix /icpc-keyboard.vsix /opt/icpc/icpc-keyboard.vsix

# The container's default user is team, so that `docker exec` and VSCode's
# "Dev Containers: Attach to Running Container" work as team (HOME=/home/team:
# ~/samples, and ~/.netrc for submit), like "Reopen in Container" does.
LABEL devcontainer.metadata='[{"remoteUser":"team"}]'
USER team
WORKDIR /home/team
ENTRYPOINT ["/usr/local/sbin/entrypoint.sh"]
CMD ["sleep", "infinity"]

############################################################ judge
FROM base AS judge

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3-flask python3-waitress \
 && rm -rf /var/lib/apt/lists/*

# Submissions run as this unprivileged user.  The contests (with the judge
# data) are mounted under a root-only directory, /srv/judge/contests, so that
# submissions cannot read them.  The special judges are compiled at start-up
# into the state volume (/var/lib/judge/checkers).
RUN useradd -r -u 2000 -M -d /nonexistent -s /usr/sbin/nologin judgerun \
 && install -d -m 0700 /srv/judge /var/lib/judge \
 && install -d -m 0755 /srv/samples /var/lib/judge-work

COPY docker/judge/app/ /opt/judge/app/
COPY --chmod=755 docker/judge/judgectl /usr/local/bin/judgectl
COPY --chmod=755 docker/judge/fetch.py /opt/judge/fetch.py
COPY --from=vsix /icpc-keyboard.vsix /opt/judge/downloads/icpc-keyboard.vsix

EXPOSE 80
CMD ["python3", "/opt/judge/app/server.py"]
