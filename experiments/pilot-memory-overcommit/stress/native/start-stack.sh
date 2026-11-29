#!/usr/bin/env bash
set -euo pipefail
[[ $EUID == 0 && $(hostname -s) == x86-e2b-pilot && -c /dev/kvm ]]
work=/opt/e2b-pilot-native-pressure
cd "$work"
umask 077
sha256sum --strict -c SHA256SUMS
mkdir -p logs pgroot redisroot storage/{templates,build-cache} orchester/{build,build-templates,sandbox,template} sandboxes
modprobe nbd nbds_max=256 max_part=0
modprobe tun
[[ $(cat /proc/sys/net/ipv4/ip_forward) -eq 1 ]]
[[ $(cat /proc/sys/vm/nr_hugepages) -eq 0 ]]
[[ $(awk '$1=="HugePages_Total:"{print $2}' /proc/meminfo) -eq 0 ]]
[[ $(awk '$1=="SwapTotal:"{print $2}' /proc/meminfo) -eq 0 ]]
[[ $(cat /sys/module/nbd/parameters/nbds_max) -ge 256 ]]
install -D -m 0755 firecracker fc-versions/v1.17-0.4.1/amd64/firecracker
install -D -m 0644 vmlinux.bin fc-kernels/vmlinux-6.1.177_5008931/amd64/vmlinux.bin
install -D -m 0755 busybox fc-busybox/1.36.1/amd64/busybox
if [[ ! -f pgroot/usr/local/bin/postgres ]]; then tar --zstd -xf postgres-root.tar.zst -C pgroot; fi
if [[ ! -f redisroot/usr/local/bin/redis-server ]]; then tar --zstd -xf redis-root.tar.zst -C redisroot; fi
mkdir -p pgroot/data pgroot/dev
chmod 0755 pgroot pgroot/dev
if [[ ! -c pgroot/dev/null ]]; then mknod -m 666 pgroot/dev/null c 1 3; fi
if [[ ! -c pgroot/dev/urandom ]]; then mknod -m 666 pgroot/dev/urandom c 1 9; fi
chown 70:70 pgroot/data
if [[ ! -f pgroot/data/PG_VERSION ]]; then
  chroot --userspec=70:70 pgroot /usr/local/bin/initdb -D /data -A trust > logs/postgres-init.log 2>&1
fi
chroot --userspec=70:70 pgroot /usr/local/bin/pg_ctl -D /data -l /data/postgres.log -o '-h 127.0.0.1 -p 15432 -k /data -c fsync=off' -w start
chroot redisroot /usr/local/bin/redis-server --bind 127.0.0.1 --port 16379 --protected-mode yes --save '' --appendonly no > logs/redis.log 2>&1 &
export POSTGRES_CONNECTION_STRING='postgres://postgres@127.0.0.1:15432/postgres?sslmode=disable'
./migrate > logs/migrate.log 2>&1
SEED_TEAM_API_KEY=random SEED_TEAM_API_KEY_FILE="$work/team.key" ./seed-local > logs/seed.log 2>&1
chroot --userspec=70:70 pgroot /usr/local/bin/psql -h 127.0.0.1 -p 15432 -U postgres -d postgres -v ON_ERROR_STOP=1 < local-limits.sql
export E2B_MEMORY_BACKING=ordinary E2B_MEMORY_BUDGET_MIB=466944 E2B_MEMORY_PRESSURE_PERCENT=85 E2B_MEMORY_REPORT_FREE_PAGES=true E2B_MEMORY_TRIM_GUEST_CACHE=true E2B_MEMORY_DEMAND_ONLY=true
export ENVIRONMENT=local REDIS_URL=127.0.0.1:16379 DEFAULT_KERNEL_VERSION=vmlinux-6.1.177_5008931 DEFAULT_FIRECRACKER_VERSION=v1.17-0.4.1
export PPROF_PORT=6061 NODE_IP=127.0.0.1 NODE_ID=e2b-pilot-native-pressure ORCHESTRATOR_SERVICES=orchestrator,template-manager
export TEMPLATE_STORAGE_URL="file://$work/storage/templates" BUILD_CACHE_STORAGE_URL="file://$work/storage/build-cache"
export ARTIFACTS_REGISTRY_PROVIDER=Local LOCAL_UPLOAD_BASE_URL=http://127.0.0.1:5008
export FIRECRACKER_VERSIONS_DIR="$work/fc-versions" HOST_KERNELS_DIR="$work/fc-kernels" HOST_BUSYBOX_DIR="$work/fc-busybox" BUSYBOX_VERSION=1.36.1
export HOST_ENVD_PATH="$work/envd" ORCHESTRATOR_BASE_PATH="$work/orchester" SANDBOX_DIR="$work/sandboxes"
export NETWORK_VETH_PREFIX=ps- NETWORK_VERSION=1 MAX_SANDBOXES_PER_NODE=256 MAX_STARTING_INSTANCES_PER_NODE=8 NETWORK_REUSED_SLOTS_POOL_SIZE=256 NBD_POOL_SIZE=256
export CREATE_HUGEPAGE_ADMISSION=false CREATE_MEMORY_REFUSAL=true PAUSE_ADMISSION_DISK_HEADROOM_MIB=1024
GOGC=10 GOMEMLIMIT=2GiB ./orchestrator-overcommit > logs/orchestrator.log 2>&1 &
for attempt in {1..40}; do curl -fsS http://127.0.0.1:5008/health >/dev/null 2>&1 && break; sleep 1; done
curl -fsS http://127.0.0.1:5008/health >/dev/null
export PPROF_PORT=6060 NODE_ID=e2b-pilot-native-pressure-api SERVICE_DISCOVERY_PROVIDER=local LOCAL_ORCHESTRATOR_ADDRESS=127.0.0.1:5008
export LOKI_URL=http://127.0.0.1:3100 AUTH_PROVIDER_CONFIG='{"jwt":[]}' VOLUME_TOKEN_ENABLED=false PAUSE_REFUSAL_RESTORE=true
export ADMIN_TOKEN="$(openssl rand -hex 32)" SANDBOX_ACCESS_TOKEN_HASH_SEED="$(openssl rand -hex 32)"
printf '%s' "$ADMIN_TOKEN" > admin.key
./api-overcommit -port 3000 > logs/api.log 2>&1 &
for attempt in {1..40}; do curl -fsS http://127.0.0.1:3000/health >/dev/null 2>&1 && break; sleep 1; done
curl -fsS http://127.0.0.1:3000/health >/dev/null
NODE_ID=e2b-pilot-native-pressure-client-proxy PPROF_PORT=6062 PROXY_PORT=3002 HEALTH_PORT=3003 API_INTERNAL_GRPC_ADDRESS=127.0.0.1:5009 ./client-proxy > logs/client-proxy.log 2>&1 &
printf 'PILOT_STACK_READY\n'
wait -n
