"""SIM-only assertions over actual authenticated device diagnostics."""
import json
from lab_kvm import control, diagnostics

def capture(args, root, name, boot_id=None):
    meta,events=diagnostics.collect(*args,boot_id=boot_id,timeout=15)
    diagnostics.save(root/(name+".jsonl"),meta,events)
    assert meta["lost"]==0 and events and events[0]["event"]=="boot",meta
    print("DIAGNOSTICS",name,"boot",meta["boot_id"],"events",len(events),
          "heap",meta["heap_free"],"min",meta["heap_min"],flush=True)
    return meta,events

def ordered(events,names,generation=None):
    actual=[e["event"] for e in events if generation is None or e["generation"]==generation]
    pos=0
    for name in actual:
        if pos<len(names) and name==names[pos]:pos+=1
    assert pos==len(names),(generation,names,actual)

def nominal(events,generation,size):
    ordered(events,["storage.uploading","upload.received","stage.write_us",
        "stage.sync_input_us","stage.sync_output_us","stage.hash_input_us","stage.hash_output_us",
        "storage.staged","storage.export-pending","journal.dirty","storage.exported",
        "msc.eject_begin","msc.eject_prepared","msc.eject_complete_cb","journal.clean",
        "storage.returned","storage.downloading","storage.returned","download.complete"],generation)
    selected=[e for e in events if e["generation"]==generation]
    for name in ("upload.received","download.complete"):
        assert any(e["event"]==name and e["value"]==size for e in selected),(name,selected)
    assert not any(e["event"] in ("storage.failed","storage.quarantined","journal.error") for e in selected),selected

def negative_reads(args):
    # Actual TLS endpoint, no credentials in output. Never send a mutation.
    for after,authenticated,expected in [("0",False,401),("01",True,400),
                                        ("18446744073709551616",True,400),
                                        ("18446744073709551615",True,409)]:
        con,token=control.connection(*args,10)
        try:
            headers={"X-LabKVM-After":after,"Connection":"close"}
            if authenticated:headers["Authorization"]="Bearer "+token
            con.request("GET","/v1/logs",headers=headers)
            res=con.getresponse()
            assert res.status==expected,(after,res.status,expected)
            res.read(4097)
        finally:con.close()
    first=diagnostics.page(*args);again=diagnostics.page(*args)
    assert first["boot_id"]==again["boot_id"] and first["events"]==again["events"][:len(first["events"])]
    print("DIAGNOSTICS unauthorized/invalid/ahead cursor and non-destructive read PASS",flush=True)

def trace_check(root):
    rows=[json.loads(line) for line in (root/"host-trace.jsonl").read_text().splitlines()]
    starts={row["id"]:row for row in rows if row["phase"]=="start"}
    ends=[row for row in rows if row["phase"]=="end"]
    assert starts and len(starts)==len(ends) and {e["id"] for e in ends}==set(starts)
    assert all(e["elapsed_us"]>=0 and e["operation"]==starts[e["id"]]["operation"] for e in ends)
    assert all("Authorization" not in row and "token" not in row and "body" not in row for row in rows)
    print("DIAGNOSTICS host trace complete",len(ends),"operations",flush=True)
    return ends
