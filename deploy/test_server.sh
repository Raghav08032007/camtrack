#!/usr/bin/env bash
# Proves the server kit on a THROWAWAY Ubuntu or Debian machine (GitHub's checks run it): a real install, then good and
# deliberately broken updates, backups, restores and a server that stops answering. Never run it on a server in use; it
# refuses a machine that already has CamTrack.    sudo ./deploy/test_server.sh
set -uo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ "$(id -u)" -eq 0 ] || { echo "Run this as root."; exit 1; }
if [ -e /etc/camtrack-server ] || [ -e /var/lib/camtrack-server ]; then echo "CamTrack is already on this machine. Use a throwaway one."; exit 1; fi

T="$(mktemp -d)"
SITE=https://camtrack.localhost
FAILS=0
export GIT_AUTHOR_NAME=test GIT_AUTHOR_EMAIL=test@example.com GIT_COMMITTER_NAME=test GIT_COMMITTER_EMAIL=test@example.com

title() { printf '\n######## %s\n' "$*"; }
ok()    { if [ "$1" = "$2" ]; then echo "  ok    $3"; else echo "  FAIL  $3: got '$1', expected '$2'"; FAILS=$((FAILS + 1)); fi; }
web()   { curl -sk -m 20 --resolve camtrack.localhost:443:127.0.0.1 "$@"; }
code()  { web -o /dev/null -w '%{http_code}' "$@"; }
get()   { sed -n "s/^$1=//p" /etc/camtrack-server/server.env; }
sql()   { docker exec -e Q="$1" camtrack-server-mysql-1 sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -N -B -e "$Q"' 2>/dev/null; }
owners() { sql "SELECT GROUP_CONCAT(email ORDER BY email) FROM $(get CAMTRACK_DB).users"; }
photo() { docker exec camtrack-server-backend-1 sh -c 'cat "$STORAGE_DIR/test/photo.jpg"' 2>/dev/null; }
join()  { code -H 'Content-Type: application/json' -d "{\"organization_name\":\"Shop\",\"name\":\"Owner\",\"email\":\"$1\",\"password\":\"Throwaway-9\"}" $SITE/api/auth/register; }
publish() { git -C "$T/dev" add -A && git -C "$T/dev" commit -qm "$1" && git -C "$T/dev" push -q origin HEAD:main; }
undo()  { git -C "$T/dev" rm -q --cached "$@" 2>/dev/null; git -C "$T/dev" checkout -q "$GOOD" -- . ; }
same()  { # after an update that must not have worked
  ok "$(get CAMTRACK_VERSION)" "$VERSION" "still the version that worked"
  ok "$(git -C "$T/server" rev-parse HEAD)" "$GOOD" "the folder is back on that version too"
  ok "$(owners)" "$OWNERS" "every account is there"
  ok "$(photo)" "a photo" "photos are there"
  ok "$(sql "SELECT version_num FROM $(get CAMTRACK_DB).alembic_version")" "$REV" "the database is as it was"
  ok "$(code $SITE/api/health) $(code $SITE/)" "200 200" "the site works"
}
migration() { # migration ID AFTER BODY
  cat >"$T/dev/migrations/versions/$1_test.py" <<PY
from alembic import op
revision, down_revision, branch_labels, depends_on = "$1", "$2", None, None
def upgrade():
    op.execute("CREATE TABLE kit_$1 (id INT PRIMARY KEY)")
    $3
def downgrade():
    op.execute("DROP TABLE kit_$1")
PY
}

git clone -q --bare "$SRC" "$T/remote.git" && git -C "$T/remote.git" branch -f main "$(git -C "$SRC" rev-parse HEAD)" 2>/dev/null
git clone -q -b main "$T/remote.git" "$T/server" && git clone -q -b main "$T/remote.git" "$T/dev" || exit 1

title "Install"
"$T/server/deploy/camtrack.sh" install --domain camtrack.localhost
ok $? 0 "install"
[ "$FAILS" = 0 ] || exit 1
ok "$(stat -c %a /etc/camtrack-server/app.env /etc/camtrack-server/server.env | tr '\n' ' ')" "600 600 " "only root can read the settings"
ok "$(docker exec camtrack-server-backend-1 id -u)" 10001 "the server does not run as root"
ok "$(docker exec camtrack-server-backend-1 env | grep -c ROOT_PASSWORD)" 0 "the server does not know the database's root password"
ok "$(ss -Hltn | awk '{print $4}' | grep -E ':(3306|33060|5080)$' | sort -u)" "127.0.0.1:5080" "database and server cannot be reached from outside"
ok "$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' --resolve camtrack.localhost:80:127.0.0.1 http://camtrack.localhost/cameras)" "308 $SITE/cameras" "http goes to https"
ok "$(code $SITE/cameras/new) $(code $SITE/nothing.js) $(code $SITE/api/nothing) $(code $SITE/downloads/CamTrackSetup.exe)" "200 404 404 404" "pages, missing files, missing API"
ok "$(web -D - -o /dev/null $SITE/ | grep -ciE '^(strict-transport-security|content-security-policy|x-frame-options|x-content-type-options|cache-control: no-cache)')" 5 "security headers on pages"
ok "$(join one@example.com)" 201 "an owner can sign up"
for n in $(seq 1 35); do last="$(code -H "X-Forwarded-For: 9.9.9.$n" -H 'Content-Type: application/json' -d '{}' $SITE/api/auth/login)"; done
ok "$last" 429 "made-up addresses do not get around the sign-in limit"
head -c 9000000 /dev/zero >"$T/big"; ok "$(code --data-binary @"$T/big" $SITE/api/edge/events)" 401 "a 9 MB clip upload reaches the server"
truncate -s 80M "$T/big"; ok "$(code --data-binary @"$T/big" $SITE/api/edge/events)" 413 "an 80 MB upload is refused"
docker exec camtrack-server-backend-1 sh -c 'mkdir -p "$STORAGE_DIR/test" && printf "a photo" >"$STORAGE_DIR/test/photo.jpg"'
printf 'MZ test' >"$T/setup.exe"; camtrack installer "$T/setup.exe" >/dev/null; ok "$(web $SITE/downloads/CamTrackSetup.exe)" "MZ test" "the Windows setup file can be downloaded"
KEY="$(camtrack key | tail -n 1)"
"$T/server/deploy/camtrack.sh" install --domain camtrack.localhost >/dev/null; ok "$? $(camtrack key | tail -n 1)" "0 $KEY" "installing again keeps the key"
camtrack status; ok $? 0 "status"
sleep 61   # the sign-in limit was used up above
TOKEN="$(camtrack reset-password one@example.com | sed -n "s|^$SITE/reset-password#||p")"
reset() { code -H 'Content-Type: application/json' -d "{\"token\":\"$TOKEN\",\"password\":\"Throwaway-10\"}" $SITE/api/auth/reset-password; }
ok "$(reset) $(reset)" "200 400" "a password link made on the server works, once"
camtrack reset-password nobody@example.com >/dev/null; ok $? 1 "no link for an unknown address"

title "Searching in alert photos"
camtrack pictures; ok $? 0 "the models are downloaded and checked"
ok "$(camtrack pictures | grep -c 'Already there')" 6 "a second time downloads nothing"
ok "$(docker exec camtrack-server-backend-1 python -c '
import cv2, numpy as np
from backend.app.config import Config
from edge_core.picture_index import PictureModel
m = PictureModel(Config.PICTURE_MODELS_DIR); img = np.full((360, 640, 3), 235, np.uint8)
cv2.putText(img, "FRAGILE", (150, 200), cv2.FONT_HERSHEY_SIMPLEX, 2, (20, 20, 20), 4)
print(m.picture_vectors(img).shape, m.words_vector("a box").shape, [r["text"] for r in m.read_text(img)])' 2>/dev/null)" "(12, 768) (768,) ['FRAGILE']" "the server can look at a photo and read it"
camtrack test-email one@example.com >/dev/null; ok $? 1 "without email settings the test email says so"

title "Backup"
camtrack backup now; ok $? 0 "backup"
camtrack backup drill; ok $? 0 "a trial restore matches"
BACKUP="$(ls /var/backups/camtrack/camtrack-*.zip | tail -n 1)"
join two@example.com >/dev/null; sleep 61; [ "$(owners)" = "one@example.com,two@example.com" ] || join two@example.com >/dev/null
ok "$(owners)" "one@example.com,two@example.com" "a second owner after the backup"

title "An update with a database change"
REV="$(sql "SELECT version_num FROM $(get CAMTRACK_DB).alembic_version")"
OLD="$(get CAMTRACK_VERSION)"
migration good00000001 "$REV" pass; publish "good update"
( while [ -e "$T/dev" ]; do [ "$(code $SITE/api/health)" = 200 ] || echo down; sleep 1; done >"$T/down" ) & POLL=$!
camtrack update; ok $? 0 "update"
kill $POLL; echo "  the site was away for about $(wc -l <"$T/down") seconds"
GOOD="$(git -C "$T/dev" rev-parse HEAD)"; REV=good00000001; VERSION="$(get CAMTRACK_VERSION)"; OWNERS="$(owners)"
ok "$([ "$VERSION" != "$OLD" ] && echo new)" new "a new version runs"
ok "$OWNERS" "one@example.com,two@example.com" "every account is there"
same
camtrack update | tail -n 1; ok "$(get CAMTRACK_VERSION)" "$VERSION" "nothing newer: nothing changes"

title "An update that cannot be built"
echo "RUN false" >>"$T/dev/backend/Dockerfile"; publish "cannot be built"
camtrack update >"$T/log"; ok $? 1 "the update reports failure"; tail -n 1 "$T/log"; same; undo

title "An update whose database change fails half way"
migration bad000000001 good00000001 'raise RuntimeError("broken on purpose")'; publish "broken migration"
camtrack update >"$T/log"; ok $? 1 "the update reports failure"; tail -n 1 "$T/log"; same
ok "$(sql "SHOW TABLES IN $(get CAMTRACK_DB) LIKE 'kit_bad%'")" "" "the half-made table is not in the database in use"
undo migrations/versions/bad000000001_test.py; rm -f "$T"/dev/migrations/versions/bad*

title "An update that changes the database and then does not start"
migration bad000000002 good00000001 pass
printf '\nimport sys\nif "gunicorn" in sys.argv[0]:\n    raise RuntimeError("broken on purpose")\n' >>"$T/dev/backend/wsgi.py"; publish "does not start"
camtrack update >"$T/log"; ok $? 1 "the update reports failure"; tail -n 1 "$T/log"; same
undo migrations/versions/bad000000002_test.py; rm -f "$T"/dev/migrations/versions/bad*

title "Restore"
printf 'not a backup' >"$T/camtrack-20260101-000000.zip"
DB="$(get CAMTRACK_DB)"
camtrack restore "$T/camtrack-20260101-000000.zip" >/dev/null 2>&1; ok "$? $(get CAMTRACK_DB) $(code $SITE/api/health)" "1 $DB 200" "a damaged backup changes nothing"
camtrack restore "$BACKUP"; ok $? 0 "restore"
ok "$(owners)" "one@example.com" "the accounts are those of the backup"
ok "$(photo)" "a photo" "so are the photos"
ok "$(sql "SELECT COUNT(*) FROM $DB.users")" 2 "the data from before is still there"

title "Moving to a new server, which has another key"
mkdir "$T/copied" && cp -R /var/backups/camtrack/. "$T/copied/" && chmod -R go= "$T/copied"
sed -i "s|^FERNET_KEY=.*|FERNET_KEY=$(openssl rand -base64 32 | tr '+/' '-_')|" /etc/camtrack-server/app.env; camtrack restart
BACKUP="$T/copied/$(basename "$BACKUP")"
camtrack restore "$BACKUP" >/dev/null 2>&1; ok $? 1 "without the old key the backup is refused"
printf '%s\n' "$KEY" | camtrack restore "$BACKUP" --other-key; ok $? 0 "with the old key it is restored"
ok "$(owners) $(photo) $(camtrack key | tail -n 1)" "one@example.com a photo $KEY" "accounts, photos and key are the old server's"

title "A server that runs but no longer answers"
started() { docker inspect -f '{{.State.StartedAt}}' camtrack-server-backend-1; }
START="$(started)"
# Every request thread waits for a request that never ends
docker exec -d camtrack-server-backend-1 python -c "
import socket, time
held = []
while True:
    try:
        s = socket.create_connection(('127.0.0.1', 5000), 5); s.sendall(b'GET /api/health HTTP/1.1\r\n'); held.append(s)
    except OSError: pass
    time.sleep(0.02 if len(held) < 200 else 5)"
sleep 10; ok "$(curl -s -o /dev/null -m 5 -w '%{http_code}' http://127.0.0.1:5080/api/health)" 000 "it is stuck"
for _ in $(seq 1 60); do sleep 5; [ "$(started)" = "$START" ] || break; done
ok "$([ "$(started)" != "$START" ] && echo restarted)" restarted "it was restarted by itself"
sleep 15; ok "$(code $SITE/api/health)" 200 "and works again"

title "Result: $FAILS failed"
[ "$FAILS" = 0 ]
