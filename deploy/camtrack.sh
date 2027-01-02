#!/usr/bin/env bash
# CamTrack on a public server: installs it, keeps it running, updates it and brings it back from a backup.
# For a fresh Ubuntu 22.04+ or Debian 12+ server with 2 GB of memory or more. See docs/SERVER.md.
#
#   sudo ./deploy/camtrack.sh install     first set-up; asks for the web address. Safe to run again.
#   sudo camtrack status                  is everything working?
#   sudo camtrack update                  newest version; goes back by itself if the new one does not work
#   sudo camtrack update --rebuild        same version with the newest security fixes of what it is built on
#   sudo camtrack backup [now|status|check|drill]
#   sudo camtrack restore FILE            use the data of a backup; the present data is kept beside it
#   sudo camtrack installer FILE          offer this CamTrackSetup.exe to shops on the Add cameras page
#   sudo camtrack pictures                add searching in alert photos (needs 4 GB of memory; downloads 420 MB)
#   sudo camtrack reset-password EMAIL    a link for someone who forgot their password and cannot get email
#   sudo camtrack test-email ADDRESS      send a test email with the SMTP settings in app.env
#   sudo camtrack key                     show the encryption key, to save it in a password manager
#   sudo camtrack start | stop | restart | logs [backend|web|mysql]
set -uo pipefail

SELF="$(readlink -f "${BASH_SOURCE[0]}")"
REPO="$(cd "$(dirname "$SELF")/.." && pwd)"
ETC=/etc/camtrack-server
LIB=/var/lib/camtrack-server
APP_USER=10001
PORT=5080

say()  { printf '%s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
die()  { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }

# --- settings: server.env is for Docker (web address, database logins, version), app.env for CamTrack (keys, email...)
get() { sed -n "s/^$1=//p" "$ETC/server.env" 2>/dev/null | tail -n 1; }

put() { # put FILE NAME VALUE: replaces one line; never leaves half a file
  local tmp
  tmp="$(mktemp "$ETC/.new.XXXXXX")" || return 1
  { grep -v "^$2=" "$ETC/$1" 2>/dev/null; printf '%s=%s\n' "$2" "$3"; } >"$tmp"
  chmod 600 "$tmp" && mv -f "$tmp" "$ETC/$1"
}

default() { grep -q "^$2=" "$ETC/$1" 2>/dev/null || put "$1" "$2" "$3"; }
random()  { openssl rand -hex 24; }
key_b64() { openssl rand -base64 32 | tr '+/' '-_' | tr -d '\n'; }

dc() { docker compose --env-file "$ETC/server.env" -f "$REPO/deploy/compose.yml" "$@"; }

need_install() { [ -n "$(get CAMTRACK_VERSION)" ] || die "CamTrack is not installed yet. Run: sudo $SELF install"; }

one_at_a_time() {
  exec 9>/run/camtrack-server.lock
  flock -n 9 || die "Another install, update or restore is running."
}

# --- is it working? ---------------------------------------------------------------------------------------------
local_name() { case "$1" in localhost|*.localhost|*.internal) return 0 ;; *) return 1 ;; esac; }

backend_works() { # answers, and reaches its database: a made-up shop PC key is looked up and refused, not an error
  local code
  for _ in $(seq 1 "${1:-45}"); do
    code="$(curl -s -o /dev/null -m 10 -w '%{http_code}' -H 'X-API-Key: camtrack-self-check' "http://127.0.0.1:$PORT/api/edge/config")"
    [ "$code" = 401 ] && return 0
    sleep 2
  done
  return 1
}

has() { [[ "$(cat)" == *"$1"* ]]; }

web_works() { # the pages and the server behind them, over https, on this machine
  local d
  d="$(get CAMTRACK_DOMAIN)"
  for _ in $(seq 1 "${1:-45}"); do
    if curl -sk -m 10 --resolve "$d:443:127.0.0.1" "https://$d/" | has 'id="root"' &&
       curl -sk -m 10 --resolve "$d:443:127.0.0.1" "https://$d/api/health" | has '"ok"'; then
      return 0
    fi
    sleep 2
  done
  return 1
}

certificate_ok() {
  local d
  d="$(get CAMTRACK_DOMAIN)"
  local_name "$d" || curl -s -o /dev/null -m 10 --resolve "$d:443:127.0.0.1" "https://$d/api/health"
}

# --- database ---------------------------------------------------------------------------------------------------
sql() { printf '%s\n' "$1" | dc exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot -N -B'; }

revision() { sql "SELECT version_num FROM \`$(get CAMTRACK_DB)\`.alembic_version" 2>/dev/null; }

new_database() { sql "CREATE DATABASE \`$1\`; GRANT ALL ON \`$1\`.* TO 'camtrack'@'%';"; }

migrate() { dc run --rm --no-deps -T -e ENABLE_SCHEDULER=false backend flask --app backend.wsgi:app db upgrade; }

backup_tool() { dc run --rm --no-deps -T backend python scripts/backup.py "$@"; }

# restore_into FILE DATABASE STORAGE: with the key in FERNET_KEY if that variable is set. Runs as root in the container so
# that it can read a backup copied here by any user, then hands the files to CamTrack.
restore_into() {
  local dir file url keyarg=()
  dir="$(cd "$(dirname "$1")" && pwd)"; file="$(basename "$1")"
  url="mysql+pymysql://camtrack:$(get CAMTRACK_DB_PASSWORD)@mysql:3306/$2"
  [ -n "${FERNET_KEY:-}" ] && keyarg=(-e FERNET_KEY)
  RESTORE_DATABASE_URL="$url" dc run --rm --no-deps -T --user 0 "${keyarg[@]}" -e RESTORE_DATABASE_URL -v "$dir:/restore:ro" backend \
    sh -c 'python scripts/backup.py restore "/restore/$1" --storage "$2" && mkdir -p "$2" && chown -R "$3" "$2"' \
    sh "$file" "/app/storage/$3" "$APP_USER"
}

# --- install ----------------------------------------------------------------------------------------------------
check_machine() {
  local mem free
  [ -r /etc/os-release ] || die "This needs Ubuntu 22.04+ or Debian 12+."
  # shellcheck disable=SC1091
  . /etc/os-release
  case "${ID:-}" in ubuntu|debian) ;; *) die "This needs Ubuntu 22.04+ or Debian 12+, not ${PRETTY_NAME:-this system}." ;; esac
  mem=$(( $(awk '/^(MemTotal|SwapTotal):/ {s += $2} END {print s}' /proc/meminfo) / 1024 ))
  [ "$mem" -ge 1800 ] || die "This server has $mem MB of memory. CamTrack needs 2 GB or more."
  free=$(( $(df -Pk /var/lib | awk 'NR==2 {print $4}') / 1024 / 1024 ))
  [ "$free" -ge 8 ] || die "This server has $free GB of free disk. CamTrack needs 8 GB or more to install."
}

install_docker() {
  if docker compose version >/dev/null 2>&1; then return; fi
  step "Installing Docker (from Docker's own package source)"
  # shellcheck disable=SC1091
  . /etc/os-release
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q && apt-get install -y -q ca-certificates curl || die "Could not install packages. Is the server online?"
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL "https://download.docker.com/linux/$ID/gpg" -o /etc/apt/keyrings/docker.asc || die "Could not reach download.docker.com."
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/$ID $VERSION_CODENAME stable" \
    >/etc/apt/sources.list.d/docker.list
  apt-get update -q && apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin ||
    die "Docker could not be installed."
  systemctl enable --now docker || die "Docker does not start. See: journalctl -u docker"
}

valid_domain() {
  local_name "$1" && return 0
  [[ "$1" =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$ ]]
}

do_install() {
  local domain="" first=0 port version other
  while [ $# -gt 0 ]; do
    case "$1" in
      --domain) domain="${2:-}"; shift 2 || die "--domain needs an address" ;;
      *) die "Unknown option: $1" ;;
    esac
  done
  one_at_a_time
  check_machine
  [ -f "$ETC/server.env" ] || first=1
  if ! command -v curl >/dev/null || ! command -v openssl >/dev/null || ! command -v git >/dev/null || ! command -v ss >/dev/null; then
    apt-get update -q && apt-get install -y -q curl openssl git ca-certificates iproute2 || die "Could not install packages. Is the server online?"
  fi
  if [ -z "$domain" ]; then domain="$(get CAMTRACK_DOMAIN)"; fi
  if [ -z "$domain" ]; then
    [ -t 0 ] || die "Give the web address: install --domain app.example.com"
    read -rp "Web address for CamTrack (for example app.yourname.in): " domain
  fi
  domain="$(printf '%s' "$domain" | tr '[:upper:]' '[:lower:]' | sed -e 's#^https\?://##' -e 's#/.*$##')"
  valid_domain "$domain" || die "'$domain' is not a web address like app.yourname.in. An IP address cannot be used: phones and CamTrackSetup.exe need https."
  if ! local_name "$domain" && ! getent ahosts "$domain" >/dev/null; then
    die "$domain does not lead anywhere yet. At your domain company, add an A record from $domain to this server's IP address, wait a few minutes and run this again."
  fi
  if [ -z "$(get CAMTRACK_VERSION)" ]; then
    for port in 80 443 "$PORT"; do
      if [ -n "$(ss -Hltn "sport = :$port")" ]; then
        other="$(ss -Hltnp "sport = :$port" | sed -n 's/.*users:(("\([^"]*\)".*/\1/p' | sort -u | tr '\n' ' ')"
        die "Another program on this server uses port $port${other:+: ${other% }}. Use a server only for CamTrack, or stop that program."
      fi
    done
  fi
  install_docker
  if [ "$first" = 1 ] && docker volume inspect camtrack-server_mysql_data >/dev/null 2>&1; then
    die "This server still holds a CamTrack database, but its settings in $ETC are gone. Put the folder $ETC back. Nothing was changed."
  fi

  step "Settings"
  install -d -m 700 "$ETC"
  install -d -m 755 "$LIB" "$LIB/downloads"
  default server.env CAMTRACK_ETC "$ETC"
  default server.env CAMTRACK_DOWNLOADS "$LIB/downloads"
  default server.env CAMTRACK_BACKUPS /var/backups/camtrack
  default server.env CAMTRACK_DB camtrack
  default server.env CAMTRACK_STORAGE main
  default server.env CAMTRACK_DB_PASSWORD "$(random)"
  default server.env CAMTRACK_DB_ROOT_PASSWORD "$(random)"
  default server.env CAMTRACK_BRANCH "$(git -C "$REPO" symbolic-ref -q --short HEAD || echo main)"
  put server.env CAMTRACK_DOMAIN "$domain"
  if [ ! -f "$ETC/app.env" ]; then
    (umask 077; cat >"$ETC/app.env") <<TXT
# CamTrack's own settings. After a change run: sudo camtrack restart
# Put a value that contains \$ or # between single quotes. Every setting is described in .env.example in the CamTrack folder.
#
# Email: with SMTP_HOST and SMTP_FROM filled in, CamTrack confirms the address of new owners, lets people choose a new
# password when they forgot it, and can send alerts by email. Then try: sudo camtrack test-email you@example.com
SMTP_HOST=
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_FROM=
BACKUP_KEEP_DAYS=14
WINDOWS_INSTALLER_URL=
TXT
  fi
  default app.env FERNET_KEY "$(key_b64)"
  default app.env JWT_SECRET_KEY "$(random)$(random)"
  default app.env VAPID_PRIVATE_KEY "$(key_b64 | tr -d '=')"   # alerts on phones; needs https, which this server has
  put app.env VAPID_SUBJECT "https://$domain"
  if grep -q '^WINDOWS_INSTALLER_URL=.' "$ETC/app.env"; then put app.env WINDOWS_INSTALLER_URL "https://$domain/downloads/CamTrackSetup.exe"; fi
  install -d -m 700 -o "$APP_USER" "$(get CAMTRACK_BACKUPS)"
  ln -sfn "$REPO/deploy/camtrack.sh" /usr/local/bin/camtrack
  if command -v ufw >/dev/null && ufw status | has 'Status: active'; then
    ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null; ufw allow 443/udp >/dev/null
    say "Opened ports 80 and 443 in this server's firewall."
  fi

  version="$(get CAMTRACK_VERSION)"
  if [ -z "$version" ]; then
    step "Building CamTrack (5 to 15 minutes the first time)"
    version="$(new_version)"
    CAMTRACK_VERSION="$version" dc build --pull || die "The build failed. Nothing is running yet; run install again after fixing the problem above."
    step "Preparing the database"
    CAMTRACK_VERSION="$version" dc up -d --wait mysql || die "The database does not start. See: docker logs camtrack-server-mysql-1"
    CAMTRACK_VERSION="$version" migrate || die "The database could not be prepared. Run install again after fixing the problem above."
    put server.env CAMTRACK_VERSION "$version"
  fi
  step "Starting"
  dc up -d || die "CamTrack does not start. See the message above."
  backend_works || die "The server does not answer. See: sudo camtrack logs backend"
  if ! web_works 60 || ! certificate_ok; then
    say "CamTrack runs, but https://$domain is not secure yet. Usual reasons:"
    say "  - $domain leads to $(getent ahosts "$domain" | awk '{print $1; exit}'), which must be this server's public address"
    say "  - ports 80 and 443 are closed in the firewall page of your server company"
    say "It keeps trying by itself. Look again with: sudo camtrack status"
    exit 1
  fi
  step "CamTrack is running: https://$domain"
  local_name "$domain" && say "This is a test address: browsers warn about its certificate."
  say "Do these now:"
  say "  1. sudo camtrack key     and save the key in a password manager. Without it no backup can be restored."
  say "  2. Copy $(get CAMTRACK_BACKUPS) to another place regularly (docs/SERVER.md). It is on this server's own disk."
}

# --- update -----------------------------------------------------------------------------------------------------
new_version() { printf '%s-%s' "$(git -C "$REPO" rev-parse --short=10 HEAD)" "$(date -u +%Y%m%d%H%M%S)"; }

free_gb() { echo $(( $(df -Pk "$1" | awk 'NR==2 {print $4}') / 1024 / 1024 )); }

update_in_background() { # a dropped connection must not stop an update half way
  local log pid
  log="$LIB/update.log"
  : >"$log"
  setsid "$SELF" _update "$@" >"$log" 2>&1 </dev/null &
  pid=$!
  trap 'printf "\nThe update goes on without you. Its messages: %s\n" "$log"; exit 0' INT
  tail -n +1 -f --pid="$pid" "$log"
  wait "$pid"
}

go_back() { # go_back COMMIT VERSION [BACKUP]: the version, and the data if the update had touched it
  local commit="$1" version="$2" backup="${3:-}" db
  step "Going back to the version that worked"
  dc stop web backend
  git -C "$REPO" checkout -q --detach "$commit"
  put server.env CAMTRACK_VERSION "$version"
  if [ -n "$backup" ]; then
    db="camtrack_$(date -u +%Y%m%d%H%M%S)"
    new_database "$db" && restore_into "$backup" "$db" "$(get CAMTRACK_STORAGE)" ||
      die "The data from before the update could not be put back by itself. CamTrack is stopped. The backup is $backup and is complete; get help before changing anything."
    put server.env CAMTRACK_DB "$db"
  fi
  dc up -d && backend_works && web_works || die "The earlier version does not start either. See: sudo camtrack logs backend"
  die "The update did not work, so CamTrack is running the earlier version again with all its data. The reason is further up (log: $LIB/update.log)."
}

do_update() {
  local ref="" rebuild=0 old_commit old_version new_commit version before backup tag
  while [ $# -gt 0 ]; do
    case "$1" in --rebuild) rebuild=1 ;; -*) die "Unknown option: $1" ;; *) ref="$1" ;; esac
    shift
  done
  one_at_a_time
  old_commit="$(git -C "$REPO" rev-parse HEAD)" || die "The CamTrack folder $REPO is not a git copy."
  old_version="$(get CAMTRACK_VERSION)"
  step "Looking for a new version"
  [ -z "$(git -C "$REPO" status --porcelain --untracked-files=no)" ] || die "Files in $REPO were changed by hand. Undo those changes first (git -C $REPO status shows them)."
  git -C "$REPO" fetch -q origin "${ref:-$(get CAMTRACK_BRANCH)}" || die "Could not download the new version. Nothing was changed."
  new_commit="$(git -C "$REPO" rev-parse 'FETCH_HEAD^{commit}')"
  if [ "$new_commit" = "$old_commit" ] && [ "$rebuild" = 0 ]; then say "This is the newest version already."; return; fi
  if [ "$new_commit" != "$old_commit" ] && git -C "$REPO" merge-base --is-ancestor "$new_commit" "$old_commit"; then
    die "That version is older than the one running. Going back to an older version is not done here, because its database is older too."
  fi
  git -C "$REPO" log --oneline --no-decorate "$old_commit..$new_commit" | head -n 20
  [ "$(free_gb /var/lib)" -ge 4 ] || die "Less than 4 GB of disk is free. Nothing was changed."

  step "Building it (CamTrack stays online)"
  git -C "$REPO" checkout -q --detach "$new_commit" || die "Could not switch to the new version. Nothing was changed."
  version="$(new_version)"
  if ! CAMTRACK_VERSION="$version" dc build --pull; then
    git -C "$REPO" checkout -q --detach "$old_commit"
    die "The new version could not be built. CamTrack was not touched and is still running."
  fi

  step "Backup (CamTrack stays online)"
  if ! backup_tool now; then
    git -C "$REPO" checkout -q --detach "$old_commit"
    die "No backup could be made, so nothing was changed. CamTrack is still running."
  fi

  step "Switching over (shop PCs keep their alerts and send them afterwards)"
  dc stop web backend
  before="$(revision)"
  # Once more with nobody writing: this one holds everything. Photos were copied above, so it is quick.
  backup="$(backup_tool now | sed -n 's/^Backup made and checked: //p')"
  if [ -z "$backup" ] || [ -z "$before" ]; then go_back "$old_commit" "$old_version"; fi
  backup="$(get CAMTRACK_BACKUPS)/$(basename "$backup")"
  put server.env CAMTRACK_VERSION "$version"
  dc up -d --wait mysql || go_back "$old_commit" "$old_version"
  migrate || go_back "$old_commit" "$old_version" "$backup"
  [ "$(revision)" = "$before" ] && backup=""   # the database did not change, so there is nothing to put back
  # Visitors and shop PCs are let in only after the new version works, so going back never loses anything they sent
  dc up -d backend && backend_works || go_back "$old_commit" "$old_version" "$backup"
  dc up -d web && web_works || go_back "$old_commit" "$old_version" "$backup"

  for tag in $(docker image ls --format '{{.Repository}}:{{.Tag}}' | grep '^camtrack-server-'); do
    case "$tag" in *":$version"|*":$old_version") ;; *) docker image rm "$tag" >/dev/null 2>&1 ;; esac
  done
  docker image prune -f >/dev/null
  docker builder prune -f --filter until=336h >/dev/null 2>&1
  step "Updated. CamTrack is running: https://$(get CAMTRACK_DOMAIN)"
}

# --- restore ----------------------------------------------------------------------------------------------------
do_restore() {
  local file="" ask=0 stamp old_db old_storage old_key="" new_key=""
  while [ $# -gt 0 ]; do
    case "$1" in --other-key) ask=1 ;; -*) die "Unknown option: $1" ;; *) file="$1" ;; esac
    shift
  done
  [ -f "$file" ] || die "Give the backup file, for example: camtrack restore /var/backups/camtrack/camtrack-20270101-030000.zip"
  one_at_a_time
  if [ "$ask" = 1 ]; then
    if [ -t 0 ]; then read -rsp "Paste the FERNET_KEY of the server that made this backup (it is not shown): " new_key; echo; else read -r new_key; fi
    [ "${#new_key}" = 44 ] || die "That is not a FERNET_KEY (44 characters). Nothing was changed."
  fi
  stamp="$(date -u +%Y%m%d%H%M%S)"
  old_db="$(get CAMTRACK_DB)"; old_storage="$(get CAMTRACK_STORAGE)"
  step "Reading the backup into a new database (CamTrack stays online)"
  dc up -d --wait mysql || die "The database does not start."
  new_database "camtrack_$stamp" || die "Could not create a new database. Nothing was changed."
  if ! FERNET_KEY="$new_key" restore_into "$file" "camtrack_$stamp" "r$stamp"; then
    sql "DROP DATABASE \`camtrack_$stamp\`"   # the empty one made above
    say "If the backup comes from another server, add --other-key and paste that server's key."
    die "The backup was not used. CamTrack was not touched."
  fi
  step "Switching to it"
  dc stop web backend
  if [ -n "$new_key" ]; then
    old_key="$(sed -n 's/^FERNET_KEY=//p' "$ETC/app.env")"
    (umask 077; printf '%s\n' "$old_key" >"$ETC/fernet_key.before-$stamp")
    put app.env FERNET_KEY "$new_key"
  fi
  put server.env CAMTRACK_DB "camtrack_$stamp"
  put server.env CAMTRACK_STORAGE "r$stamp"
  if migrate && dc up -d && backend_works && web_works; then
    step "CamTrack now uses the backup: https://$(get CAMTRACK_DOMAIN)"
    say "The data from before is still here: database $old_db, photos and clips folder $old_storage."
    [ -z "$new_key" ] || say "Its key is in $ETC/fernet_key.before-$stamp."
    return
  fi
  put server.env CAMTRACK_DB "$old_db"
  put server.env CAMTRACK_STORAGE "$old_storage"
  [ -z "$new_key" ] || put app.env FERNET_KEY "$old_key"
  dc up -d && backend_works && web_works
  die "CamTrack did not start with the backup, so it uses the data from before again."
}

# --- email and accounts ----------------------------------------------------------------------------------------
email_set() { grep -Eq "^SMTP_HOST=['\"]?[^'\"]" "$ETC/app.env" && grep -Eq "^SMTP_FROM=['\"]?[^'\"]" "$ETC/app.env"; }

account() { # account ACTION ADDRESS
  [ -n "${2:-}" ] || die "Give the email address."
  dc exec -T backend python scripts/account.py "$1" -- "$2"
}

# --- everyday ---------------------------------------------------------------------------------------------------
do_status() {
  local bad=0 d name state
  d="$(get CAMTRACK_DOMAIN)"
  say "CamTrack $(get CAMTRACK_VERSION) at https://$d"
  for name in mysql backend web; do
    state="$(docker inspect -f '{{.State.Status}}, started {{.State.StartedAt}}, restarted by itself {{.RestartCount}} times' "camtrack-server-$name-1" 2>/dev/null)" || state="missing"
    case "$state" in running*) ;; *) bad=1 ;; esac
    say "  $name: $state"
  done
  if backend_works 1; then say "  Server and database: working"; else say "  Server and database: NOT WORKING (sudo camtrack logs backend)"; bad=1; fi
  if web_works 1; then say "  Web pages: working"; else say "  Web pages: NOT WORKING (sudo camtrack logs web)"; bad=1; fi
  if local_name "$d"; then say "  Certificate: test address, browsers warn"
  elif certificate_ok; then say "  Certificate: valid until $(echo | openssl s_client -connect 127.0.0.1:443 -servername "$d" 2>/dev/null | openssl x509 -noout -enddate | cut -d= -f2)"
  else say "  Certificate: NOT VALID (sudo camtrack logs web)"; bad=1; fi
  say "  Free disk: $(free_gb /var/lib) GB"
  [ "$(free_gb /var/lib)" -ge 4 ] || { say "  The disk is nearly full."; bad=1; }
  if email_set; then say "  Email: set up (try it: sudo camtrack test-email ADDRESS)"
  else say "  Email: not set up. New owners' addresses are not checked, and a forgotten password needs: sudo camtrack reset-password EMAIL"; fi
  say "Backups:"
  dc exec -T backend python scripts/backup.py status | sed "s/^/  /;s#/app/backups#$(get CAMTRACK_BACKUPS)#" || bad=1
  return "$bad"
}

do_backup() {
  case "${1:-now}" in
    now|status|check) dc exec -T backend python scripts/backup.py "${1:-now}" | sed "s#/app/backups#$(get CAMTRACK_BACKUPS)#" ;;
    drill) # needs a login that may create a database, which CamTrack's own may not
      DATABASE_URL="mysql+pymysql://root:$(get CAMTRACK_DB_ROOT_PASSWORD)@mysql:3306/$(get CAMTRACK_DB)" \
        dc run --rm --no-deps -T -e DATABASE_URL backend python scripts/backup.py drill ;;
    *) die "camtrack backup now | status | check | drill" ;;
  esac
}

do_installer() {
  local url
  [ -f "${1:-}" ] || die "Give the file: camtrack installer /root/CamTrackSetup.exe"
  [ "$(head -c 2 "$1")" = MZ ] || die "$1 is not a Windows program."
  install -m 644 "$1" "$LIB/downloads/CamTrackSetup.exe.part" && mv -f "$LIB/downloads/CamTrackSetup.exe.part" "$LIB/downloads/CamTrackSetup.exe" || die "Could not copy the file."
  url="https://$(get CAMTRACK_DOMAIN)/downloads/CamTrackSetup.exe"
  put app.env WINDOWS_INSTALLER_URL "$url"
  dc up -d backend && backend_works || die "The server does not answer. See: sudo camtrack logs backend"
  say "Shops can now download it on the Add cameras page: $url"
}

do_pictures() {
  local mem
  mem=$(( $(awk '/^(MemTotal|SwapTotal):/ {s += $2} END {print s}' /proc/meminfo) / 1024 ))
  [ "$mem" -ge 3500 ] || die "This server has $mem MB of memory. Searching in alert photos needs 4 GB. Nothing was changed."
  [ "$(free_gb /var/lib)" -ge 5 ] || die "Less than 5 GB of disk is free. Nothing was changed."
  dc exec -T backend python scripts/download_models.py --pictures || die "CamTrack works as before, without searching in photos."
  say "Each owner can now turn it on under Alerts & Clips."
}

main() {
  local cmd="${1:-help}"
  [ $# -eq 0 ] || shift
  case "$cmd" in help|-h|--help) sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p}' "$SELF"; return ;; esac
  [ "$(id -u)" -eq 0 ] || die "Run this with sudo."
  case "$cmd" in install) do_install "$@"; return ;; esac
  need_install
  case "$cmd" in
    status) do_status ;;
    update) update_in_background "$@" ;;
    _update) do_update "$@" ;;
    backup) do_backup "$@" ;;
    restore) do_restore "$@" ;;
    installer) do_installer "$@" ;;
    pictures) do_pictures ;;
    reset-password) account reset-link "$@" ;;
    test-email) account test-email "$@" ;;
    key) say "Save this in a password manager. Anyone who has it can read your backups:"; sed -n 's/^FERNET_KEY=//p' "$ETC/app.env" ;;
    start|restart) one_at_a_time; dc up -d && backend_works && web_works && say "CamTrack is running." || die "CamTrack does not answer. See: sudo camtrack logs backend" ;;
    stop) one_at_a_time; dc stop && say "CamTrack is stopped, also after a restart of the server, until: sudo camtrack start" ;;
    logs) dc logs --tail 200 "$@" ;;
    *) die "Unknown command: $cmd. See: camtrack help" ;;
  esac
}

# On one line, so that an update may replace this file while it runs
main "$@"; exit $?
