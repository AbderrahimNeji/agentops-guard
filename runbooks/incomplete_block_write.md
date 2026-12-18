# Runbook: incomplete block write (block never confirmed)
Symptoms: only "Receiving block" and "allocateBlock" events; no "addStoredBlock: blockMap updated" and no "PacketResponder terminating"; possibly "Receiving empty packet for block".
Probable causes: the client aborted the write or timed out, so the block was allocated but never completed and stored.
Allowed remediation: `open_ticket(client)` to notify the job owner; `throttle_clients` if many writes are aborted at the same time.
