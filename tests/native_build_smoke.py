#!/usr/bin/env python3
"""Offline native PE/COFF build + actual FAT payload roundtrip on the host OS.
No device access and no EFI execution. A fresh private directory for all outputs.
"""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument('--clang', default='clang')
    p.add_argument('--lld-link', default='lld-link')
    a = p.parse_args()
    if not __debug__:
        p.error('assertions must be enabled')
    repo = a.repo.resolve(strict=True)
    clang, lld = shutil.which(a.clang), shutil.which(a.lld_link)
    if not clang or not lld:
        p.error('clang and lld-link must be installed')
    sys.path.insert(0, str(repo / 'host'))
    sys.path.insert(0, str(repo / 'uefi'))
    from lab_kvm.image import create_image
    from build_native import build, pe_check
    with tempfile.TemporaryDirectory(prefix='labkvm-native-smoke-') as td:
        work = Path(td) / 'payload with space'
        work.mkdir()
        uefi = work / 'uefi'
        shutil.copytree(repo / 'uefi', uefi, ignore=shutil.ignore_patterns('build', '__pycache__'))
        probe = work / 'probe.efi'
        build(repo / 'uefi/probe_native.c', probe, clang, lld)
        pe_check(probe)
        probe_sha = digest(probe)
        try:
            build(repo / 'uefi/probe_native.c', probe, clang, lld)
        except ValueError as e:
            assert 'overwrite' in str(e), e
        else:
            raise AssertionError('overwrote published probe')
        assert digest(probe) == probe_sha
        subprocess.run(['make', '-C', uefi, 'eject', f'CLANG={clang}', f'LLD_LINK={lld}'], check=True, timeout=120)
        eject = uefi / 'build/eject.efi'
        pe_check(eject)
        output = work / 'input.img'
        meta = create_image(probe, output, '0123456789abcdef0123456789abcdef',
                            eject_efi=eject, target_serial='240ac4000001', size_mib=4)
        assert meta['bytes'] == output.stat().st_size == 4194304
        assert meta['efi_sha256'] == probe_sha and meta['eject_sha256'] == digest(eject)
        assert meta['sha256'] == digest(output)
        print(json.dumps({'pass': True, 'os': platform.platform(), 'machine': platform.machine(),
                          'python': platform.python_version(),
                          'clang': subprocess.check_output([clang, '--version'], text=True).splitlines()[0],
                          'lld': subprocess.check_output([lld, '--version'], text=True).strip(),
                          'probe_sha256': probe_sha, 'eject_sha256': meta['eject_sha256'],
                          'image_sha256': meta['sha256'], 'image_bytes': meta['bytes'],
                          'scope': 'BUILD/FAT; no EFI execution'}, indent=2), flush=True)


if __name__ == '__main__':
    main()
