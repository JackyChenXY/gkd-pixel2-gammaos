#!/usr/bin/env python3
"""Exercise the shipping service on a private QEMU test fixture (no emulated Mali-G31)."""
import argparse,importlib.util,os,re,subprocess,tempfile,time
from pathlib import Path
here=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("policy",here/"boot-policy.py")
policy=importlib.util.module_from_spec(spec);spec.loader.exec_module(policy)
p=argparse.ArgumentParser(description=__doc__)
for n in ("disk","kernel","logs"):p.add_argument("--"+n,type=Path,required=True)
p.add_argument("steps",nargs="*");a=p.parse_args()
steps={"seed":"mesa","unconfirmed":"trial","fallback":"mesa","confirm":"trial","persistent":"kept","return":"mesa"}
default_steps=list(steps)
steps.update({
    "preloaded": "mesa",
    "factory-forced": "forced",
    "factory-confirmed": "kept",
    "factory-interrupted": "kept",
    "factory-fallback": "mesa",
    "factory-restore": "mesa",
})
# Raw marker before selection, after the boot script, and after the guest exits.
factory_records = {
    "factory-confirmed": (0x23, 0x25, 0x23),
    "factory-forced": (0x23, 0x23, 0x23),
    "factory-interrupted": (0x23, 0x25, 0x25),
    "factory-fallback": (0x25, 0x25, 0x25),
    "factory-restore": (0x25, 0x25, 0x21),
}

def read_record(disk):
    with disk.open("rb") as stream:
        stream.seek(policy.SECTOR)
        return stream.read(512)

def check_record(disk, state, step):
    if read_record(disk) != policy.block(state):
        raise ValueError(f"{step} expected driver record {state:#x}")

def has_mesa_override(fat):
    result = subprocess.run(["mdir", "-i", fat, "::/MESA.TXT"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return result.returncode == 0

if not set(a.steps).issubset(steps):
    p.error("Unknown boot step")
if not a.disk.is_file() or a.disk.is_symlink() or a.disk.stat().st_size!=7516192768:p.error("Use the private regular test disk")
a.logs.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(dir=a.logs) as d:
    t=Path(d);fat=str(a.disk)+"@@16777216"
    for name in ("initramfs.cpio.gz","mali.gz"):subprocess.run(["mcopy","-i",fat,"::/"+name,t/name],check=True)
    packed=subprocess.check_output(["mtype","-i",fat,"::/boot.scr"])
    if packed[72:] != policy.script.read_bytes():
        raise ValueError("Factory boot.scr does not contain the boot.cmd being exercised")
    for step in a.steps or default_steps:
        marker = "::/MESA.TXT"
        states = factory_records.get(step)
        if states:
            check_record(a.disk, states[0], step)
        if step == "factory-forced":
            if has_mesa_override(fat):
                raise ValueError("Expected no factory MESA.TXT")
            override = t / "MESA.TXT"
            override.touch()
            subprocess.run(["mcopy", "-i", fat, override, marker], check=True)
        try:
            mode = policy.select(a.disk, forced=has_mesa_override(fat))
        finally:
            if step == "factory-forced":
                subprocess.run(["mdel", "-i", fat, marker], check=True)
        if states:
            check_record(a.disk, states[1], step)
        if steps[step]!=mode:raise ValueError("Boot script returned "+mode+" at "+step)
        serial=a.logs/(step+".log");err=a.logs/(step+"-qemu.log")
        if serial.exists() or err.exists():raise ValueError("Use fresh logs")
        args=["qemu-system-aarch64","-machine","virt,gic-version=2","-cpu","cortex-a53","-smp","4","-m","1024","-display","none","-nic","none","-no-reboot","-monitor","none","-serial","file:"+str(serial),
              "-kernel",str(a.kernel),"-initrd",str(t/("initramfs.cpio.gz" if mode in ("mesa","forced") else "mali.gz")),
              "-append","console=ttyAMA0 loglevel=7 ignore_loglevel initcall_blacklist=rockchip_drm_init,system_heap_create rdinit=/p2-init init=/init rootwait ro loop.max_part=7 firmware_class.path=/vendor/etc/firmware androidboot.hardware=rk30board androidboot.boot_devices=a000000.virtio_mmio androidboot.selinux=permissive buildvariant=userdebug lsm=lockdown,yama,loadpin,integrity,selinux,bpf androidboot.pixel2gpu="+mode+" androidboot.pixel2test="+step,
              "-drive","if=none,id=card,format=raw,file="+str(a.disk)+",cache=writeback,discard=unmap,detect-zeroes=unmap","-device","virtio-blk-device,drive=card,bus=virtio-mmio-bus.0"]
        with err.open("xb") as stream:
            proc=subprocess.Popen(args,stdout=stream,stderr=stream)
            try:
                deadline=time.monotonic()+230
                while time.monotonic()<deadline:
                    s=serial.read_text(errors="replace") if serial.exists() else ""
                    if "P2_GPUTEST FAIL" in s:raise RuntimeError(s[s.index("P2_GPUTEST FAIL"):].splitlines()[0])
                    if "P2_GPUTEST PASS "+step in s:
                        break
                    # Android can restart early services once boot_completed is set on
                    # this headless fixture. Its committed ACK is the observable result.
                    if (step == "factory-confirmed" and "P2_DESKTOP factory-confirmed" in s
                            and read_record(a.disk) == policy.block(0x23)):
                        print("factory-confirmed: Android boot acknowledgment persisted", flush=True)
                        break
                    if proc.poll() is not None:raise OSError("QEMU exited; see "+str(err))
                    time.sleep(1)
                else:raise TimeoutError(str(serial))
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(timeout=6)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
        if states:
            check_record(a.disk, states[2], step)
        print(step, mode, "PASS", flush=True)
