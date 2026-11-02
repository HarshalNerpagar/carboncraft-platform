# Preview studio: host deployment note (Part A)

Nothing here has been run. It installs the real-photo lane into the hand-installed design worker. Run as root on the VPS.
`$SRC` is the checkout that holds the merged change (`/opt/carboncraft` after the lead merges, or
`/opt/carboncraft-worktrees/studio` to try it first). `$L=/usr/local/lib/carboncraft-pilot`.

```bash
SRC=/opt/carboncraft-worktrees/studio
L=/usr/local/lib/carboncraft-pilot
```

## 0. Order matters (read first)

1. Deploy the **backend first**. The new worker posts `visual_review.face_changed` and `render_report`; the production
   backend models are `extra='forbid'`, so an old backend answers 422 and the finished preview is lost. The new backend
   accepts both fields as optional, so old worker plus new backend is safe.
2. Then deploy this worker (section 2 to 6). With the flags off nothing changes for customers: no `render` field means `generated`.
3. Then switch the `design_studio` flags on one at a time (`real_photo`, then `likeness_fallback`, then `failure_turn`).

Pick a quiet minute for the restart (section 5): it interrupts a running design job, which the backend lease then retries.
Check first: `journalctl -u carboncraft-pilot-design -n 5 --no-pager` and `ls /var/lib/carboncraft-pilot/design-work` (empty means idle).

## 1. Back up what is installed

```bash
B=/root/backups/carboncraft-pilot-design-$(date +%Y%m%d-%H%M)
install -d -m 0700 $B
cp -a $L/design_worker.py $L/worker.py $L/runtime_health.py $B/
cp -a /etc/systemd/system/carboncraft-pilot-design.service $B/
echo $B
```

## 2. Venv from the pinned requirements

```bash
python3 -m venv $L/studio-venv
$L/studio-venv/bin/pip install --no-cache-dir -r $SRC/customer-pilot/studio/requirements.txt
chown -R root:root $L/studio-venv && chmod -R go-w,a+rX $L/studio-venv
$L/studio-venv/bin/python -c "import cv2, onnxruntime, rembg, numpy, PIL; print('imports ok')"
```

Trial result (2026-11-02): this exact install worked from PyPI in a fresh venv on this box (about 780 MB on disk).

## 3. Models, with sha256 check

The models are root-owned and read-only to the service user. The studio verifies them again against `MODELS.json` on every
call and never downloads anything (network is blocked inside the subprocess).

```bash
M=$L/studio-models
install -d -m 0755 -o root -g root $M
for f in face_detection_yunet_2023mar.onnx u2net_human_seg.onnx LICENSE-yunet-dir.txt LICENSE-U-2-Net.txt; do
  install -m 0644 -o root -g root /root/mira-image-lab/models/$f $M/$f
done
cd $M && sha256sum -c - <<'EOF'
8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4  face_detection_yunet_2023mar.onnx
01eb6a29a5c4d8edb30b56adad9bb3a2a0535338e480724a213e0acfd2d1c73c  u2net_human_seg.onnx
c83b8120c50ccbd4c4f96edf53141bdd566ebb8f8e9227e415326aa1b1aba958  LICENSE-yunet-dir.txt
c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4  LICENSE-U-2-Net.txt
EOF
```

All four lines must print `OK`. Do not copy the lab's other files (`isnet`, `SFace`): they are not used.

## 4. Install the studio package and the worker files

```bash
install -d -m 0755 -o root -g root $L/studio
for f in __init__.py __main__.py geometry.py photo.py cli.py MODELS.json requirements.txt; do
  install -m 0644 -o root -g root $SRC/customer-pilot/studio/$f $L/studio/$f
done
$L/studio-venv/bin/python -m compileall -q $L/studio     # the sandbox cannot write .pyc later
install -m 0644 -o root -g root $SRC/customer-pilot/design_worker.py $L/design_worker.py
# worker.py and runtime_health.py are unchanged by this work; copy them only if your diff shows a change.
```

`design_worker.py` finds `studio/` next to itself, so `$L/studio` is the package directory. `test_studio.py` stays in the repo.

### Check before restarting (as the service user, in the real sandbox)

```bash
install -d -m 0700 -o carboncraft-pilot -g carboncraft-pilot /var/lib/carboncraft-pilot/studio-smoke
runuser -u carboncraft-pilot -- $L/studio-venv/bin/python - <<'EOF'
import skimage.data
from PIL import Image
Image.fromarray(skimage.data.astronaut()).resize((1024, 1024)).save('/var/lib/carboncraft-pilot/studio-smoke/in.jpg', quality=92)
EOF
echo '{"op":"photo","source_path":"/var/lib/carboncraft-pilot/studio-smoke/in.jpg","blank_path":"'$L'/design-assets/CC-BLANK-02.png","finish_id":"CC-BLANK-02","treatment":"colour","out_path":"/var/lib/carboncraft-pilot/studio-smoke/out.png"}' |
systemd-run --wait --pipe --collect -q -p User=carboncraft-pilot -p ProtectSystem=strict -p ProtectHome=true -p PrivateTmp=true \
  -p NoNewPrivileges=true -p MemoryMax=4G -p TasksMax=128 -p ReadWritePaths=/var/lib/carboncraft-pilot \
  -E HOME=/var/lib/carboncraft-pilot -E PYTHONPATH=$L -E STUDIO_MODELS=$L/studio-models -E NUMBA_CACHE_DIR=/var/lib/carboncraft-pilot/studio-cache \
  -p WorkingDirectory=$L $L/studio-venv/bin/python -m studio
# expect one line {"ok":true,"report":{...,"master_intact":true,...}}
rm -rf /var/lib/carboncraft-pilot/studio-smoke
```

The same command with `-p MemoryMax=1G` is killed by the kernel: that is why section 5 raises the limit.

## 5. Unit changes and restart

The in-repo unit already has them (`customer-pilot/carboncraft-pilot-design.service`):

| Change | Why |
|---|---|
| `Environment=STUDIO_PYTHON=$L/studio-venv/bin/python` | studio subprocess interpreter |
| `Environment=STUDIO_MODELS=$L/studio-models` | verified model directory |
| `Environment=CUSTOMER_PILOT_DESIGN_SLOTS=2` | two claim loops (1 to 3; unset means 1 as today) |
| `MemoryMax=1G` to `MemoryMax=4G` | see below |
| `TasksMax=64` to `TasksMax=128` | each render runs about 11 threads, plus Codex |

Memory, measured 2026-11-02 on this box (8 CPUs, `OMP_NUM_THREADS=3`):

| Case | Peak RSS of one studio subprocess |
|---|---|
| 1086x1448 colour photo | 1.28 to 1.31 GB |
| 524x756 sketch-like portrait | 1.12 GB |
| 2000x2000 source (the cap), laser or colour | 1.50 to 1.56 GB |
| `MemoryMax=1G` | the render is OOM-killed, so `design_studio_failed` |

A Codex image run plus its review has never reached 1 GB (`memory.events` for the unit shows `max 0`, `oom_kill 0` since 18 Oct),
so with two slots the worst case is two studio renders at once, 2 x 1.55 GB, plus the worker and some page cache. **Recommended
`MemoryMax=4G`** (about 0.8 GB headroom). With three slots use 6G. The host has 24 GB with about 14 GB available.

```bash
diff -u /etc/systemd/system/carboncraft-pilot-design.service $SRC/customer-pilot/carboncraft-pilot-design.service   # review
install -m 0644 -o root -g root $SRC/customer-pilot/carboncraft-pilot-design.service /etc/systemd/system/carboncraft-pilot-design.service
systemctl daemon-reload
systemctl restart carboncraft-pilot-design
sleep 5; systemctl is-active carboncraft-pilot-design
systemctl show carboncraft-pilot-design -p MemoryMax -p TasksMax -p Environment | tr ' ' '\n' | grep -E "STUDIO|SLOTS|Max"
journalctl -u carboncraft-pilot-design -n 10 --no-pager     # expect {"event": "design_slots", "slots": 2}
```

## 6. After the restart

- With `design_studio.real_photo` off nothing should look different. Watch one normal generated preview complete.
- Turn the flag on, send a test photo order from a staff phone, and look for `design_inference_completed` with `image_count: 0`
  and a `design-previews/<job>/attempt-N/provenance.json` with `"render": "real_photo_..."`.
- A failed attempt leaves `failure.json` (mode 0600) next to the missing preview: error code, event types, redacted stderr tail.
- Watch `memory.current` of the unit for a day: `cat /sys/fs/cgroup/system.slice/carboncraft-pilot-design.service/memory.current`.

## Rollback

1. Turn the flags off first (`design_studio` in `system_settings.customer_pilot`): new jobs become `generated` again.
2. Restore the worker and the unit:
   ```bash
   B=<the backup directory from section 1>
   install -m 0644 -o root -g root $B/design_worker.py $L/design_worker.py
   install -m 0644 -o root -g root $B/carboncraft-pilot-design.service /etc/systemd/system/carboncraft-pilot-design.service
   systemctl daemon-reload && systemctl restart carboncraft-pilot-design
   ```
3. Only after that, if the backend must also go back, roll it back. The old worker never sends the new fields; the new worker
   must never run against the old backend (section 0).
4. `$L/studio`, `$L/studio-venv` and `$L/studio-models` can stay; the old worker ignores them. To remove: `rm -rf` those three.
   A real-photo job already queued and picked up by the old worker is simply drawn by Codex from its brief.
