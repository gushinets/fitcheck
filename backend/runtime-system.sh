#!/bin/sh
# Shared API/Worker Debian policy. Keep essential packages and their ABI intact.
set -eu

apt-get update
apt-get upgrade -y --no-install-recommends
# Containers never mount filesystems; Compose performs volume setup on the host.
apt-get purge -y --auto-remove mount
apt-get clean
rm -rf /var/lib/apt/lists/*
# Defense in depth for local privilege escalation paths, including util-linux.
# Production also uses no-new-privileges and drops all capabilities.
find /usr /bin /sbin -xdev -type f -perm /6000 -exec chmod a-s {} +
