#!/usr/bin/env python3
"""Run and independently verify the real LabKVM firmware + OVMF feedback loop.
Linux amd64, Python 3.12+, Debian 13 GNU-EFI ABI by default. No physical USB.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', required=True, type=Path)
    p.add_argument('--artifact', required=True, type=Path)
    p.add_argument('--commit', required=True)
    p.add_argument('--work', required=True, type=Path)
    p.add_argument('--offline', type=Path, help='unpacked pinned ESP acquisition bundle')
    p.add_argument('--qemu', default='qemu-system-x86_64')
    p.add_argument('--ovmf-code', type=Path, default=Path('/usr/share/OVMF/OVMF_CODE_4M.fd'))
    p.add_argument('--ovmf-vars', type=Path, default=Path('/usr/share/OVMF/OVMF_VARS_4M.fd'))
    source=p.add_mutually_exclusive_group(required=True)
    source.add_argument('--efi-artifact',type=Path,help='published same-workflow EFI directory')
    source.add_argument('--rebuild-efi',action='store_true',help='separate GNU-EFI ABI source rebuild')
    p.add_argument('--single', action='store_true', help='one generation instead of feedback')
    a = p.parse_args()
    if not __debug__:
        p.error('assertions must be enabled')
    repo = a.repo.resolve(strict=True)
    artifact = a.artifact.resolve(strict=True)
    work = a.work.resolve()
    code = a.ovmf_code.resolve(strict=True)
    vars_ = a.ovmf_vars.resolve(strict=True)
    result = work / ('results/ovmf-first' if a.single else 'results/ovmf-two')
    if work.exists() or any(c in str(work) for c in ':,') or ',' in str(code):
        p.error('fresh colon/comma-free work directory and comma-free OVMF code path required')
    if len(os.fsencode(result / 'qmp.sock')) > 100:
        p.error('shorter work directory required for QMP Unix socket')
    qemu = shutil.which(a.qemu)
    if qemu is None:
        p.error('QEMU executable not found')
    env = dict(os.environ, ESP_EMU_DISABLE_AUTOUPDATES='1')
    env.pop('PYTHONOPTIMIZE', None)
    env.setdefault('EFI_ABI_FLAGS', '-DGNU_EFI_USE_MS_ABI')

    def run(*cmd, **kw):
        subprocess.run([str(x) for x in cmd], check=True, env=env, **kw)

    run(qemu, '--version')
    run(qemu, '-device', 'usb-redir,help')
    prep = [sys.executable, HERE / 'prepare_ci.py', '--repo', repo,
            '--artifact', artifact, '--commit', a.commit, '--work', work, '--prepare-only']
    if a.offline:
        prep += ['--offline', a.offline.resolve(strict=True)]
    run(*prep)
    # The preparation command links the verified source checkout. Compile in a
    # private copy to avoid touching its build directory or reusing stale ABI flags.
    src = work / 'src'
    if not src.is_symlink() or src.resolve() != repo:
        raise RuntimeError('unexpected prepared source directory')
    src.unlink()
    src.mkdir()
    (src / 'host').symlink_to(repo / 'host', target_is_directory=True)
    shutil.copytree(repo / 'uefi', src / 'uefi', ignore=shutil.ignore_patterns('build', '__pycache__'))
    for name in ('ovmf_bootstrap.c', 'ovmf_first.py', 'usbredir_probe.py', 'verify_ovmf.py', 'verify_media.py'):
        shutil.copyfile(HERE / name, work / name)
    cmd = [sys.executable, work / 'ovmf_first.py', '--work', work, '--qemu', qemu,
           '--ovmf-code', code, '--ovmf-vars', vars_, '--icount', 'shift=0,sleep=on', '--require-device-events']
    if a.efi_artifact:
        cmd += ['--efi-artifact', a.efi_artifact.resolve(strict=True)]
    if not a.single:
        cmd += ['--two']
    run(*cmd)
    # All simulator processes have stopped; this is a read-only offline check.
    with (result / 'verified.json').open('x') as out:
        run(sys.executable, work / 'verify_ovmf.py', result, stdout=out)
    print((result / 'verified.json').read_text(), flush=True)


if __name__ == '__main__':
    main()
