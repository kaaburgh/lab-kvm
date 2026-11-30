"""Real UEFI application under OVMF/QEMU; never touch a physical drive."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import re

from lab_kvm import image

ROOT = Path(__file__).resolve().parents[1]


def main():
    code = Path("/usr/share/OVMF/OVMF_CODE_4M.fd")
    vars_template = Path("/usr/share/OVMF/OVMF_VARS_4M.fd")
    if not code.is_file() or not vars_template.is_file():
        raise RuntimeError("Expected Ubuntu OVMF 4M firmware")
    with tempfile.TemporaryDirectory(prefix="labkvm-ovmf-") as td:
        d = Path(td)
        for i,size in enumerate(image.IMAGE_SIZES_MIB):
            nonce = f"{i+1:032x}"
            disk = d / "disk.img"
            image.create_image(ROOT / "uefi/build/probe-sim.efi", disk, nonce,size_mib=size)
            # Only the disposable CI image has a fallback boot path.
            image._tool(["mmd", "-i", "disk.img", "::/EFI", "::/EFI/BOOT"], d)
            shutil.copyfile(ROOT / "uefi/build/probe-sim.efi", d / "BOOTX64.EFI")
            image._tool(["mcopy", "-i", "disk.img", "BOOTX64.EFI", "::/EFI/BOOT/BOOTX64.EFI"], d)
            shutil.copyfile(vars_template, d / "vars.fd")
            subprocess.run(["qemu-system-x86_64", "-machine", "q35,accel=tcg", "-m", "256",
                            "-nodefaults", "-display", "none", "-serial", "none", "-monitor", "none",
                            "-no-reboot", "-net", "none",
                            "-drive", f"if=pflash,format=raw,readonly=on,file={code}",
                            "-drive", "if=pflash,format=raw,file=vars.fd",
                            "-device", "qemu-xhci", "-drive", "if=none,id=stick,format=raw,file=disk.img,cache=writeback",
                            "-device", "usb-storage,drive=stick,removable=on,bootindex=1"],
                           cwd=d, check=True, timeout=90)
            extracted=d/f"artifacts-{i}"
            report=image.read_report(disk,nonce,artifact_names=["RESULT.TXT"],artifact_dir=extracted)
            data=(extracted/"RESULT.TXT").read_text("ascii")
            assert re.fullmatch(r"LABKVM-RESULT/1\nnonce="+nonce+r"\nuefi_revision=[0-9a-f]{8}\nfirmware_revision=[0-9a-f]{8}\nblock_size=00000200\nlast_block="+f"{size*1024*1024//512-1:016x}"+r"\n",data), data
            print({"size_mib":size,**report,"actual_result":data},flush=True)
            disk.unlink()
            (d / "vars.fd").unlink()


if __name__ == "__main__":
    main()
