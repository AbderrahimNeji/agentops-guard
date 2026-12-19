"""Open-world test set: failures that no runbook covers, injected into real normal blocks.

The 35 anomalies of the main evaluation all belong to known runbook families, so
retrieval alone already gets the diagnosis right. This set asks a harder question:
what does the pipeline do with an incident it was never prepared for?

7 families x 5 variants = 35 incidents, written to demo/open_world.jsonl:
- 6 novel families (no runbook, no training data): corrupt replica, DataNode out of
  memory, NameNode safe mode, permission denied, lost heartbeat, lease recovery;
- disk_full: a runbook exists, but the event never occurs in the training data.

Each incident = one held-out NORMAL block from demo/replay.jsonl (different for every
incident) with 1 to 3 failure lines inserted in its second half, in HDFS log format.
The injected lines follow the messages Hadoop prints for these conditions; they are
synthetic, and labelled as such.
"""
import json
import random

from agentops_guard.config import ROOT

FAMILIES = {
    "corrupt_replica": {
        "kind": "novel",
        "cause": "A replica of the block is corrupted on disk: the block scanner found a checksum mismatch. "
                 "The bad replica must be invalidated and the block re-replicated from a healthy copy.",
        "lines": ["WARN dfs.DataBlockScanner: Reporting bad block {blk} to namenode.",
                  "INFO dfs.FSNamesystem: BLOCK* NameSystem.markBlockAsCorrupt: block {blk} on {ip}:50010 marked as corrupt",
                  "WARN dfs.DataNode: ChecksumException: Checksum error: {blk} at offset 1048576 exp: 3270816 got: -11425"],
    },
    "datanode_oom": {
        "kind": "novel",
        "cause": "The DataNode JVM ran out of heap memory while serving block transfers. The process needs more heap "
                 "or fewer concurrent transfers (xceivers).",
        "lines": ["ERROR dfs.DataNode: {ip}:50010:DataXceiver: java.lang.OutOfMemoryError: Java heap space",
                  "WARN dfs.DataNode: {ip}:50010:Got exception while serving {blk} to /{ip2}: java.lang.OutOfMemoryError: Java heap space",
                  "ERROR dfs.DataNode: {ip}:50010:DataXceiver: java.lang.OutOfMemoryError: unable to create new native thread"],
    },
    "namenode_safemode": {
        "kind": "novel",
        "cause": "The NameNode is in safe mode (not enough block reports since its restart), so it refuses new block "
                 "allocations; writes fail until it leaves safe mode.",
        "lines": ["WARN dfs.FSNamesystem: org.apache.hadoop.dfs.SafeModeException: Cannot add block to {path}. Name node is in safe mode.",
                  "INFO dfs.StateChange: STATE* Safe mode ON. The ratio of reported blocks 0.9871 has not reached the threshold 0.9990.",
                  "WARN dfs.FSNamesystem: org.apache.hadoop.dfs.SafeModeException: Cannot complete file {path}. Name node is in safe mode."],
    },
    "permission_denied": {
        "kind": "novel",
        "cause": "The client user lacks write permission on the target directory, so HDFS refuses the operation. "
                 "This is a permissions configuration issue, not a node failure.",
        "lines": ["WARN dfs.FSNamesystem: org.apache.hadoop.fs.permission.AccessControlException: Permission denied: user=mapred, access=WRITE, inode=\"{dir}\":hadoop:supergroup:rwxr-xr-x",
                  "INFO dfs.FSNamesystem: audit: ugi=mapred ip=/{ip} cmd=create src={path} dst=null perm=null allowed=false"],
    },
    "lost_heartbeat": {
        "kind": "novel",
        "cause": "A DataNode stopped sending heartbeats (crash or network partition) and was declared dead; its "
                 "replicas have to be re-created on other nodes.",
        "lines": ["INFO dfs.FSNamesystem: BLOCK* NameSystem.heartbeatCheck: lost heartbeat from {ip}:50010",
                  "INFO dfs.FSNamesystem: Removing a node: /default-rack/{ip}:50010",
                  "WARN dfs.FSNamesystem: Node {ip}:50010 is dead, {n} blocks are under-replicated"],
    },
    "lease_recovery": {
        "kind": "novel",
        "cause": "The writing client died without closing the file; its lease expired and the NameNode is recovering "
                 "the lease to finalize the last block.",
        "lines": ["WARN dfs.LeaseManager: Lease [Lease.  Holder: DFSClient_-1395812331, pendingcreates: 1] has expired hard limit",
                  "INFO dfs.FSNamesystem: Recovering lease=[Lease.  Holder: DFSClient_-1395812331, pendingcreates: 1], src={path}"],
    },
    "disk_full": {
        "kind": "runbook_unseen",
        "cause": "The DataNode's disk is full ('No space left on device'); writes fail until space is freed "
                 "(temporary files) or storage is added.",
        "lines": ["WARN dfs.DataNode: {ip}:50010:DataXceiver: java.io.IOException: No space left on device",
                  "ERROR dfs.DataNode: {ip}:50010:Failed to write {blk} to disk: java.io.IOException: No space left on device"],
    },
}


def ip(rng) -> str:
    return f"10.251.{rng.randint(30, 220)}.{rng.randint(2, 250)}"


def main() -> None:
    rng = random.Random(11)
    normal = [json.loads(l) for l in open(ROOT / "demo/replay.jsonl")]
    normal = [b for b in normal if b["label"] == 0]
    rng.shuffle(normal)
    out, k = [], 0
    for fam, spec in FAMILIES.items():
        for v in range(5):
            base = normal[k]
            k += 1
            lines = list(base["lines"])
            n_inj = 1 + v % len(spec["lines"])  # vary how much evidence there is
            picked = spec["lines"][:n_inj]
            head = lines[len(lines) // 2].split(" ")[:3]  # date, time, pid of a real line
            ctx = {"blk": base["block"], "ip": ip(rng), "ip2": ip(rng), "n": rng.randint(40, 900),
                   "path": f"/user/root/rand/_temporary/_task_200811092030_0001_m_{rng.randint(0, 999):06d}_0/part-{rng.randint(0, 999):05d}",
                   "dir": "/user/root/rand"}
            injected = [" ".join(head) + " " + t.format(**ctx) for t in picked]
            pos = rng.randint(len(lines) // 2, len(lines))
            lines[pos:pos] = injected
            out.append({"id": f"{fam}-{v + 1}", "family": fam, "kind": spec["kind"], "base_block": base["block"],
                        "true_cause": spec["cause"], "injected": injected, "lines": lines})
    with open(ROOT / "demo/open_world.jsonl", "w") as f:
        for r in out:
            f.write(json.dumps(r) + "\n")
    print(f"wrote {len(out)} incidents to demo/open_world.jsonl")
    # one of them becomes a console scenario: an incident no runbook was written for
    path = ROOT / "demo/scenarios.json"
    scenarios = [s for s in json.loads(path.read_text()) if s["id"] != "unknown_failure"]
    pick = next(r for r in out if r["id"] == "namenode_safemode-2")
    scenarios.insert(-1, {"id": "unknown_failure", "title": "Unknown failure (no runbook)", "kind": "unknown",
                          "expected_runbook": None, "lines": pick["lines"]})
    path.write_text(json.dumps(scenarios, indent=1) + "\n")


if __name__ == "__main__":
    main()
