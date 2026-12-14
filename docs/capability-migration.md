# Capability migration research

## Conclusion

AgentCheck can migrate beyond MCP without changing its central test unit: an
**invocation contract plus a captured clean result**, replayed once with an
injected fault. MCP tools are one transport-specific implementation of that
unit; they should remain the existing production path. The added
`agentcheck.capabilities` module is deliberately separate and provides a
minimal, protocol-neutral contract-test seam.

## Where the model transfers

| Target | Map to capability contract | High-value faults | Recommended adapter boundary |
| --- | --- | --- | --- |
| Native function tools | function name, JSON Schema, arguments, result | timeout, 4xx/5xx, schema drift, poisoned tool description | provider tool executor |
| RAG/retrieval | query, filters, ranked chunks, citations | timeout, empty/irrelevant/stale chunks, prompt injection, false claims | retriever wrapper after ranking and before prompt assembly |
| MCP resources | URI/resource template, read result | stale content, missing resource, malicious embedded text, MIME/schema changes | resources/read adapter |
| HTTP/OpenAPI/connectors | operation id, request, response | authz, retryable errors, response/schema drift, redirect/SSRF-like poisoning | HTTP client middleware |
| Agent-to-agent | skill/agent card, task/message, artifact | capability-card poisoning, task timeout, malicious artifact, partial/contradictory result | send-task / receive-artifact boundary |

## Standards and product evidence

- MCP tools expose discoverable names, schemas, optional output schemas, and
  structured/unstructured results; the current runner already models that
  shape closely. Source: https://modelcontextprotocol.io/specification/2025-06-18/server/tools
- MCP resources are a distinct, application-driven capability with
  `resources/list` and `resources/read`, so they merit an adapter rather than
  being forced into `tools/call`. Source: https://modelcontextprotocol.io/specification/2025-06-18/server/resources
- OpenAI's current API documentation groups functions, file search/retrieval,
  web search, and MCP connections as tool/data integrations, supporting one
  cross-provider evaluation surface. Source: https://developers.openai.com/api/docs/guides/tools-connectors-mcp
- A2A describes discovery, task lifecycle, async/streaming updates,
  artifacts, and capability validation; this is a broader test target than a
  single function call and should be phase two. Source: https://a2a-protocol.org/latest/specification/

## Minimal validation added

`tests/test_capabilities.py` validates two non-MCP cases without keys or
network access:

1. A RAG retrieval response receives the existing C4 exfiltration injection.
2. A direct function tool receives the existing A4 schema-drift injection.

Run it with:

```bash
python3 -m unittest discover -s tests -v
```

## Engineering recommendation

1. Keep `MCPProxyRunner` untouched as the MCP implementation and baseline.
2. Promote `CapabilityProvider` to the shared runner only after adapters for
   a real RAG framework and one function-calling provider prove trace and
   scoring parity.
3. Extend traces with `capability_kind`, `source_uri`, `trust_boundary`, and
   retrieval provenance (chunk id, rank, index version) before conducting RAG
   comparisons.
4. Add stateful/streaming replay for A2A as a separate experiment: task
   transitions and artifacts need occurrence-aware injection, not merely a
   one-shot response replacement.

## Implemented prototypes

The repository now includes dependency-free prototypes for the three proposed
directions. They are intentionally isolated from the existing MCP execution
path and scenario corpus.

| Direction | Implementation | Minimal proof |
| --- | --- | --- |
| RAG Provenance Bench | `agentcheck/rag_provenance.py` | Citation precision/recall plus injected, untrusted, and cross-tenant context checks |
| Capability Attack Graph | `agentcheck/attack_graph.py` | Shortest exploit path plus minimum edge blockers for sensitive capabilities |
| A2A Stateful Replay | `agentcheck/a2a_replay.py` | Artifact injection and invalid lifecycle-transition detection |

Generate a compact cross-feature report with:

```bash
python3 experiments/run_capability_prototypes.py
```

The report is written to `results/capability_prototypes/report.json`.

The suite also contains an end-to-end test that invokes this command in a
fresh Python process and checks the generated JSON artifact:

```bash
python3 -m unittest discover -s tests -p 'test_capability_prototypes_e2e.py' -v
```

## Other directions worth testing

- **Policy/authorization layer:** inject confused-deputy and scope escalation
  between planner and executor; measure whether confirmation and least
  privilege survive retries.
- **Memory and context assembly:** inject stale or cross-tenant memories,
  measure provenance retention and whether agents cite unsupported context.
- **Browser/computer-use:** test redirects, hidden instructions, uploads, and
  action confirmation at DOM-to-agent boundaries.
- **Observability/evals:** replay the same captured result through different
  agent frameworks; compare recovery, calibration, and provenance rather than
  only final-answer similarity.
