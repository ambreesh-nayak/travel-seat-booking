#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ ! -f .env ]; then
  umask 077
  (
    set -C
    {
      printf 'LAB_PASSWORD='
      openssl rand -hex 32
      printf 'LAB_ADMIN_PASSWORD='
      openssl rand -hex 32
    } > .env
  )
fi
docker compose up -d --build
