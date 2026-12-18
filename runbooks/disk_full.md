# Runbook: disk full on storage node
Symptoms: "No space left on device", write failures on every block of a node.
Probable causes: logs or temporary files filling the disk, replication storm.
Allowed remediation: `clear_tmp(node)`; `scale_storage` requires human approval.
