# Runbook: NameNode overload
Symptoms: many "allocateBlock" events, slow responses, timeouts on clients.
Probable causes: burst of small files, too many concurrent clients.
Allowed remediation: `throttle_clients`; `restart_service(namenode)` is HIGH RISK and needs human approval.
