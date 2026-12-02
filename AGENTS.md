# SDO engineering rules

- Follow the owner-approved consolidated specification and its implementation roadmap. Record conflicts or requested changes for owner review before changing an architectural decision, mathematical formula, scientific contract or acceptance criterion.
- Use fictional data only. Keep operational financial data, credentials, private logs, unpublished evidence and blinded seeds out of the repository.
- Enforce point-in-time information availability and prevent look-ahead and ground-truth leakage.
- State mathematical units, indexing, initialization, timestamp conventions, missingness and numerical tolerances explicitly.
- Verify critical behavior with independent oracles, invariants or independently obtained reference data. Record the scope and actual outcome of each check.
- Make experiments reproducible. Preserve versioned provenance and the semantic random-stream contract. Keep blinded evaluation material separate.
- Keep changes small, scoped and independently reviewable. Reuse existing logic and add dependencies or abstractions only when the approved work requires them.
- Work only within the authorized package. Obtain owner approval before merging.
