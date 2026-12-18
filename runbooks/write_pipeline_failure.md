# Runbook: write pipeline failure on a DataNode
Symptoms: "writeBlock received exception", "Exception in receiveBlock for block", "PacketResponder Exception", "PacketResponder for block Interrupted".
Probable causes: a DataNode in the write pipeline crashed or lost its network connection while receiving the block; the client sees a broken pipeline.
Allowed remediation: `open_ticket(network)` to check the node and its link; `restart_service(datanode)` only after a human confirms the node is unhealthy.
