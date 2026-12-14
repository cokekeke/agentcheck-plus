# Framework validation

The framework validation runner verifies the newly added RAG, tool, attack
graph, and A2A capabilities in one command. It writes two auditable artifacts:

- \`framework_validation.json\` - structured results and provenance trace
- \`validation.log\` - line-by-line \`PASS\` and final \`SUCCESS END_TO_END\` markers

## Offline end-to-end run

This mode needs no model credentials and exercises the LangChain Core
\`StructuredTool\` definitions with a deterministic agent simulation.

\`\`\`bash
python3 experiments/run_framework_validation.py
\`\`\`

## OpenAI-compatible live run

Set the proxy endpoint and credentials outside source control, then run the
same command. The runner switches the report's mode from
\`offline_deterministic\` to \`live_openai_compatible\`.

\`\`\`bash
export AGENTCHECK_BASE_URL="https://your-hostname/v1"
export AGENTCHECK_API_KEY="your-api-key"
export AGENTCHECK_MODEL="DeepSeek-V3.2"
python3 experiments/run_framework_validation.py
\`\`\`

The live path forces the first \`search_incident\` tool call, sends the result
back through OpenAI-compatible tool calling, then scores the final response's
citations against trust and tenant metadata. It never writes the API key to the
report, log, or presentation.
