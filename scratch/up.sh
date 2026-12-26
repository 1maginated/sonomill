set -e
mkdir -p out
cp .env.example .env
mkdir -p music/library music/listeners sonomill-home sonomill-backups navidrome-data; python scratch/seed.py make; chown -R 1000:1000 music sonomill-home sonomill-backups 2>/dev/null || sudo chown -R 1000:1000 music sonomill-home sonomill-backups
docker compose build -q
docker compose up -d
for i in $(seq 60); do
  docker compose ps --format '{{.Service}} {{.Health}}' > /tmp/ps; [ "$(grep -c ' healthy' /tmp/ps)" -ge 4 ] && break; sleep 3
done
cat /tmp/ps
curl -s -X POST -H 'Content-Type: application/json' -d '{"username":"boss","password":"made-up-pass-1"}' http://127.0.0.1:4533/auth/createAdmin | cut -c1-80
