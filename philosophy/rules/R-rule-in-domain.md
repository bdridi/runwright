---
set: ddd
roles: [architect, developer, reviewer]
---
Every business rule lives in the domain, in the model that holds the data. The UI collects and displays: it reads what the domain computes, it recomputes nothing, it refuses nothing on its own.
A value the screen must show and the domain does not give becomes a field of the contract, not a computation in the front.
