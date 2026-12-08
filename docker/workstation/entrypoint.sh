#!/bin/sh
# Make the judge's web interface reachable as http://localhost:8022 from inside
# this container too (the same URL as on the host), so that the VSCode
# keyboard extension and Live Share port sharing work no matter on which side
# they run.
socat TCP-LISTEN:8022,bind=127.0.0.1,fork,reuseaddr TCP:domjudge:80 >/dev/null 2>&1 &
# Copy the judge's samples-<problem>.zip into the home directory (contests
# with sample_zips_in_home); errors go to `docker compose logs workstation`.
/usr/local/sbin/icpc-home-sync &
exec "$@"
