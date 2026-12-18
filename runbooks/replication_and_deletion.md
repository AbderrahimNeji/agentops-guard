# Runbook: block re-replication and deletion
Symptoms: "ask to replicate to datanode(s)", "Starting thread to transfer block", "Transmitted block", "Deleting block file", "Received block of size from" after a transfer.
Probable causes: the NameNode found the block under-replicated (a replica was lost or corrupted) and triggered re-replication, then invalidated and deleted the bad replica.
Allowed remediation: `open_ticket(storage)` to inspect the lost replica; `scale_storage` requires human approval.
