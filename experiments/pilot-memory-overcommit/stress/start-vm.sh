#!/usr/bin/env bash
set -euo pipefail
[[ $(hostname) == x86-e2b-pilot ]]
prefix=e2b-memory-pilot-20261127
work="$HOME/.${prefix}"
[[ -d "$work" && -c /dev/kvm ]]
[[ $(cat /sys/module/kvm_amd/parameters/nested) == 1 ]]
free_mb=$(awk '$1=="MemAvailable:" {print int($2/1024)}' /proc/meminfo)
[[ $free_mb -gt 434176 ]]
cd "$HOME"
sha256sum --strict -c <<'SUMS'
04e8f2461a16a44e78a370284471f29616cdd9baf1893df25807b71f985b6c94  e2b-memory-pilot-20261127-noble.img
d3550bb23c171f518c7621c7455a8f292e521351be8af7e33a54db70c72e8ca9  e2b-memory-pilot-20261127-seed.iso
1b2405dd3b784ee12fb5d37bab8b7f5e8ae40f75867d5037201b3f4c6eb7018d  e2b-memory-pilot-20261127-qemu.tar.zst
SUMS
tar --zstd -xf "$HOME/${prefix}-qemu.tar.zst" -C "$work"
export LD_LIBRARY_PATH="$work/qemu/lib"
if [[ ! -e "$work/vm.qcow2" ]]; then
  "$work/qemu/bin/qemu-img" create -f qcow2 -F qcow2 -b "$HOME/${prefix}-noble.img" "$work/vm.qcow2" 48G
fi
[[ $(systemctl is-active e2b-memory-pilot-20261127 || true) == inactive ]]
[[ $(systemctl is-active e2b-pilot-pressure-20261129 || true) == inactive ]]
"$work/qemu/bin/qemu-img" resize "$work/vm.qcow2" 256G
remaining=$(python3 -c 'import json,time; print(json.load(open("/var/lib/e2b-pilot-pressure/scope.json"))["runtime_deadline_unix"]-int(time.time()))')
[[ $remaining -gt 7200 ]]
sudo -n systemctl reset-failed e2b-pilot-pressure-20261129 2>/dev/null || true
sudo -n systemd-run --unit=e2b-pilot-pressure-20261129 --uid="$(id -u)" --gid="$(id -g)" \
  --property=SupplementaryGroups=kvm --property=CPUQuota=12800% --property=MemoryMax=416G \
  --property=TasksMax=1024 --property=LimitCORE=0 --property=RuntimeMaxSec="$remaining" \
  --setenv="LD_LIBRARY_PATH=$LD_LIBRARY_PATH" \
  "$work/qemu/bin/qemu-system-x86_64" -name e2b-memory-pilot -machine q35,accel=kvm \
  -cpu host,+svm -smp 128 -m 400G -L "$work/qemu/share" -display none -no-reboot \
  -drive "file=$work/vm.qcow2,if=virtio,format=qcow2,cache=none,aio=native" \
  -drive "file=$HOME/${prefix}-seed.iso,media=cdrom,readonly=on,format=raw" \
  -netdev user,id=pilot,hostfwd=tcp:127.0.0.1:22391-:22 \
  -device virtio-net-pci,netdev=pilot,romfile= -serial "file:$work/console.log" -monitor none
sudo -n systemctl show e2b-pilot-pressure-20261129 -p ActiveState -p MainPID
