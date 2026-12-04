#!/usr/bin/env python3
"""Check published SIM report-chain evidence; no raw SD image verification.
The artifact's offline SD checks ran in CI before upload. This verifier checks
only the included report bytes, progress, and counters in the retained logs.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import statistics
import zipfile

HEX = re.compile(r'[0-9a-f]{64}')
NONCE = re.compile(r'[0-9a-f]{32}')


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify(path, expected_sha=None):
    with path.open('rb') as stream:
        archive_sha = hashlib.file_digest(stream, 'sha256').hexdigest()
    if expected_sha is not None:
        require(HEX.fullmatch(expected_sha) and archive_sha == expected_sha, 'ZIP SHA-256 mismatch')
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        require(len(names) == len(set(names)) and z.testzip() is None, 'duplicate/corrupt ZIP member')
        data = json.loads(z.read('verified.json'))
        progress = [json.loads(line) for line in z.read('progress.jsonl').splitlines()]
        receipts = data['receipts']
        n = data['expected']
        require(type(n) is int and 1 <= n <= 20, 'unsupported step count')
        require(data['complete'] is True and data['phase'] == 'complete' and
                data['verified_receipts'] == n == len(receipts) == len(progress), 'incomplete run')
        expected = {f'session/artifacts-{i:02d}/RESULT.TXT' for i in range(1, n+1)}
        require(expected == {p for p in names if p.startswith('session/') and p.endswith('/RESULT.TXT')}, 'report file set mismatch')
        nonces = set(); boots = set(); previous = None; times = []; elapsed = 0
        for i, (receipt, row) in enumerate(zip(receipts, progress), 1):
            require(receipt['generation'] == row['generation'] == i, 'generation order mismatch')
            raw = z.read(f'session/artifacts-{i:02d}/RESULT.TXT')
            sha = hashlib.sha256(raw).hexdigest()
            require(sha == receipt['result_sha256'] == row['result_sha256'], f'report digest mismatch: {i}')
            lines = raw.decode('ascii').splitlines()
            require(lines[0] == 'LABKVM-RESULT/1', 'wrong report header')
            pairs = [line.split('=', 1) for line in lines[1:]]
            fields = dict(pairs)
            require(len(pairs) == len(fields), 'duplicate report fields')
            nonce = fields['nonce']
            require(NONCE.fullmatch(nonce) and nonce not in nonces, 'invalid/repeated nonce')
            nonces.add(nonce)
            require(fields['payload'] == 'native' and fields['last_block'] == '0000000000001fff', 'unexpected native geometry')
            if previous is not None:
                require(fields['previous_sha256'] == previous and fields['step'] == str(i), 'feedback chain mismatch')
            previous = sha
            require(NONCE.fullmatch(row['boot_id']), 'invalid boot ID')
            boots.add(row['boot_id'])
            require(HEX.fullmatch(receipt['input_sha256']) and HEX.fullmatch(receipt['output_sha256']), 'invalid recorded SD digest')
            require(row['seconds'] > 0 and row['elapsed'] > elapsed, 'invalid progress times')
            times.append(row['seconds']); elapsed = row['elapsed']
        require(len(boots) == 1, 'boot ID changed')
        serial = z.read('serial.log').decode(errors='replace')
        emu = z.read('emu.log').decode(errors='replace')
        bridge = z.read('bridge.log').decode(errors='replace')
        counts = {'esp_rom_boots': emu.count('ESP-ROM:esp32s3'),
                  'bridge_reported_initial_usb_resets': bridge.count('real attach reset after reclaim'),
                  'bridge_reported_usb_configurations': bridge.count('set config 0 1'),
                  'runner_loads': serial.count('LoadImage status: 0000000000000000'),
                  'runner_success_exits': serial.count('StartImage status: 0000000000000000'),
                  'runner_steps': len(re.findall(r'LabKVM step \d+/\d+', serial)),
                  'ejects': serial.count('LabKVM eject sent;')}
        reported=dict(data['counts'])
        for old,new in [('initial_usb_resets','bridge_reported_initial_usb_resets'),('usb_configurations','bridge_reported_usb_configurations')]:
            if old in reported:
                require(new not in reported,'ambiguous counter schema')
                reported[new]=reported.pop(old)
        require(counts == reported == {'esp_rom_boots':1, 'bridge_reported_initial_usb_resets':2,
                'bridge_reported_usb_configurations':1, 'runner_loads':1, 'runner_success_exits':1,
                'runner_steps':n, 'ejects':n}, 'runtime counter mismatch')
        require('FAIL CLOSED' not in bridge and 'Security Policy Violation' not in serial, 'failure in runtime log')
    return {'pass': True, 'archive_sha256': archive_sha, 'report_count':n,
            'elapsed_s':elapsed, 'median_step_s':statistics.median(times),
            'min_step_s':min(times), 'max_step_s':max(times), 'counts':counts,
            'report_chain_verified':True, 'recorded_sd_digests':2*n,
            'raw_sd_images_reverified':False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive',type=Path);p.add_argument('--sha256');a=p.parse_args()
    print(json.dumps(verify(a.archive,a.sha256),indent=2))


if __name__=='__main__':main()
