# 0002. Store Ontology objects as JSONB rows in Postgres

- Status: accepted
- Date: 2026-12-18

## Context

The emulator serves nine object types defined in YAML. They need filtered search, aggregation,
link traversal and transactional edits from Actions, and the schema will change as the Ontology does.

## Options

1. One table per object type, generated from the YAML. Fast and typed, but every Ontology change
   needs a migration, and the query layer has to know every table.
2. A graph database. Natural for links, but a second datastore to run, and aggregation is weaker.
3. **One `ontology_objects` table**: `(object_type, primary_key)` key, `properties` JSONB, a
   `source` column (dataset or action), plus an append-only action log.

## Decision

Option 3. The where-filter compiler (`ontology/query.py`) turns OSDK-style filters into JSONB
expressions, casting by the property types in the YAML. Links resolve through foreign-key
properties declared in the YAML. Action edits and their log entry commit in one transaction.

## Consequences

- Adding an object type or property needs no migration: change the YAML and reseed.
- Latency on the demo world is single-digit milliseconds (p95) for search, aggregation and
  traversal (`docs/benchmarks.md`). Larger worlds would need expression indexes on hot properties.
- Objects edited by Actions are marked `source = action`, so reindexing the datasets keeps them.
  This mirrors how Foundry keeps user edits separate from backing datasets.
