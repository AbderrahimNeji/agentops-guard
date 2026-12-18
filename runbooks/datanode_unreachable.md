# Runbook: DataNode unreachable / block replication failure
Symptoms: "Exception in receiveBlock", "Connection reset by peer", blocks under-replicated.
Probable causes: DataNode down, network partition, disk full on the DataNode.
Allowed remediation: `restart_service(datanode)` after checking disk; `open_ticket(network)` if several nodes are affected.
