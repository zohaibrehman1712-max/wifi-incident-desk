# Wi-Fi Incident Desk
Primary challenge area — Human+AI Collaboration & Trust. Secondary area — Flourishing Cities & Communities.

## Define
In shared accommodation, two residents can describe the same outage in different languages. The technician needs to know whether the complaints share equipment, what evidence supports grouping them, and whether each resident actually recovered.

## Build
The resident can opt into AI assistance per report. A tool-calling agent can retrieve the registered room path, device observations and an existing incident, then suggest a check. Timestamped device evidence drives grouping. The technician can inspect the evidence, claim or split a ticket, and decide when to close it. A private resident link records whether service returned. An unresolved room moves to a linked follow-up.

## Demonstrate
Run the following from the extracted IncidentDesk folder with Python 3.10 or newer:

    python3 -m unittest -v

The end-to-end HTTP test provisions two rooms on different access points sharing one switch. Both residents report an outage. One request is also retried. The database produces two distinct reports attached to one initial incident. Under a one-ticket-per-distinct-report baseline this case would create two initial tickets. The difference is one fewer initial investigation record. After recovery, one resident confirms service and the other reports continued failure. The second report stays active under a linked follow-up even when the technician closes the shared ticket.

This is a controlled workflow result. Technician time savings, field classification accuracy and service availability require pilot measurements. The AI tool-call test uses a controlled provider response. A connected provider run requires credentials and per-report consent.

## Adoption
Pilot one staff accommodation building with its network operator. Register the actual room-to-AP mappings and connect an existing Prometheus health gauge or timestamped monitoring feed. Place room-specific QR codes where residents can use mobile data. Have the on-duty technician review each grouping during the pilot. Compare initial investigation count, technician time to first action, incorrect groupings and resident-confirmed recovery against the same building's previous ticket workflow before expanding.
