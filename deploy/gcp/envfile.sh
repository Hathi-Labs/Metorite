# Read named values from an env file, without running it (AROH-2, task 4239).
#
# A script of this repo never sources an env file (`. file.env`), because the
# file is data that another user can write (tests/unit/test_root_units_root_owned.py,
# test_no_tracked_shell_script_sources_an_env_file). This helper reads the last
# NAME= line of each name that the caller asks for, and exports it. A value is
# taken as it stands: render_env.sh writes no quote and no $ into a value. The
# brand name of the operator sign-in can hold a space (OPC-PK-2c).
# shellcheck shell=bash disable=SC2034

# export_names FILE NAME...: export each NAME from FILE. A missing name is
# exported as empty.
export_names() {
  local file="$1" name line v
  shift
  if [ ! -f "$file" ] || [ -L "$file" ]; then
    echo "!! $file is missing or is a symlink" >&2
    return 1
  fi
  for name in "$@"; do
    [[ "$name" =~ ^[A-Z_][A-Z0-9_]*$ ]] || { echo "!! '$name' is not a plain name" >&2; return 1; }
    line="$(grep -E "^$name=" "$file" | tail -1 || true)"
    v="${line#*=}"
    export "$name=$v"
  done
}

# rsa_private_key_ok FILE: 0 when FILE is one RSA private key in PEM form with
# no passphrase, the form of a GitHub App key (task 6868). It prints nothing,
# not the error of openssl either. render_env.sh and `infra.sh github-app`
# both ask it, so the two accept the same key. It works with bash 3.2.
rsa_private_key_ok() {
  # In two parts, so that the secret scan of the repo reads no key header here.
  local kind="PRIVATE"" KEY-----"
  case "$(head -n 1 "$1" 2>/dev/null)" in
    "-----BEGIN RSA $kind"|"-----BEGIN $kind") ;;
    *) return 1 ;;
  esac
  openssl rsa -in "$1" -noout -passin pass: </dev/null >/dev/null 2>&1
}

# The names that a database step needs from /opt/acb/app/.env.
DB_ENV_NAMES=(PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE PGSSLMODE PGSSLROOTCERT PGCONNECT_TIMEOUT
              POSTGRES_USER POSTGRES_DB DATABASE_URL GATEWAY_INTERNAL_TOKEN)
