# Runbook: disk full on storage node
Symptoms: "No space left on device", write failures, PacketResponder exceptions.
Probable causes: logs or temp files filling the disk, replication storm.
Allowed remediation: `clear_tmp(node)`; `scale_storage` requires human approval.
