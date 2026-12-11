# Agent Guidelines for `AIsa-team/docs`

This repository hosts AIsa's customer-facing documentation and the upstream OpenAPI sources compiled into AIsa's live API contract and Tool Router search index. Follow these rules whenever you author or edit files here.

## 1. Source-of-Truth Boundaries

- **Editable OpenAPI prose inputs**: `openapi/upstream/*.json` (for `manual` and `pinned` sources) and editorial overlays (`description` / `x-aisa-notes`). `scripts/compose_openapi.py` merges `operation.description`, `parameters[*].description`, and `requestBody` schema property `description` from these inputs into the published API contract.
- **Do not hand-edit generated files**: Never manually edit root `openapi.yaml`, composed runtime mirrors under `openapi/*.json` or `openapi-public/`, generated `api-reference/` / `zh/api-reference/` pages, `llms.txt`, or `discovery/openapi.json`.
- **Do not hand-edit `automatic` upstream files**: Sources with `refresh_policy: "automatic"` are refreshed automatically from upstream; fix their prose via the acquisition/converter pipeline or an approved policy change instead of manual edits that will be overwritten.
- **Runtime vs. Docs ownership**: `operation.summary` (tool title) is owned by `AIsaServices` Runtime, not `openapi/upstream/*.json`. After merging a Docs PR, bumping `docs_ref` in `AIsaServices` (`packages/apicontract/composer-inputs.lock.json`) and deploying is still required for Tool Router to pick up updated descriptions.
- **Keep source-only input PRs strictly scoped**: `scripts/contract_change_scope.py` classifies a PR as `input_candidate=true` only when every changed path is an allowed upstream input, review receipt/context (`docs/current-source-review-*/`, `docs/schema-inputs/`), or top-level regression test (`scripts/tests/test_*.py`). Do not mix unrelated Markdown/MDX docs or non-test scripts into a source-only OpenAPI PR.

## 2. Writing Agent-Friendly OpenAPI `description` Fields (Mandatory)

Every OpenAPI `description` in this repository is read directly by LLM search (Tool Router) and tool-calling agents. Whenever you add a new OpenAPI file or edit an existing one, every `description` must be clear, concrete, and **agent-friendly**:

### Operation `description` (`paths.*.<method>.description`)
- **Never leave empty or restate the title**: A description like `"Get user"` or duplicating `summary` is insufficient.
- **Lead with capability and intent**: State clearly what the endpoint retrieves, searches, creates, updates, or deletes, using natural domain keywords an LLM or user would search for.
- **State key scope, prerequisites, and return data**: Mention notable constraints (e.g., pagination, batch size, required ID type, sync vs. async behavior) and summarize the core fields returned.

### Parameter and Request-Body Field `description`
Applies to `parameters[*].description`, `requestBody` schema properties, and referenced `components.schemas` properties:
- **Never leave empty or tautological**: Do not write bare field-name echoes (e.g., `"The id"`, `"Query string"`) or empty placeholder strings (e.g., `"default"`, `"string"`, `"N/A"`, or unfinished-draft markers).
- **Specify semantics, format, and examples**: Explain what the field controls, its expected wire format with a concrete example when non-obvious (e.g., `YYYY-MM-DD`, ISO-3166-1 alpha-2 country code like `US`, ticker symbol like `AAPL.US`, Unix timestamp in seconds, cursor token), valid ranges or enum meanings, and conditional requirements.

### Language and Purity Rules
- **Idiomatic English in English sources**: All files under `openapi/upstream/*.json` must be in clean English with **zero CJK or mixed-language leftovers**.
- **No upstream pricing, billing, or key noise**: Strip vendor dollar/credit rates, free-tier or trial-plan claims, upstream API-key/signup instructions, and internal review/verification tags (see `scripts/public_vocab_rules.json` for the exact disallowed patterns). Billing semantics belong to AIsa Runtime, not upstream prose.
- **No supplier vocabulary leaks**: Customer-visible text must pass `scripts/vocab_scan.py` and `scripts/public_vocab_rules.json`.

### Structural Invariance & Governance for Prose-Only Edits
- **Do not change the wire contract**: When improving descriptions, never modify paths, HTTP methods, `operationId`, parameter names/locations, data types, `required` lists, `enum` values, defaults, or schema structure.
- **Keep provenance and receipts in sync**: Recompute `info.x-aisa-source.content_hash` (`compose_openapi.digest` over the document without `info.x-aisa-source`) and update the dated review packet under `docs/current-source-review-YYYYMMDD/`, `docs/current-source-review-20261009/merged-source-reviews.json`, `docs/schema-inputs/source-receipts.json`, and `docs/schema-inputs/context.json`.
- **Respect compiled size budgets**: In very large upstream specs (e.g., `tikhub.json`) where `x-aisa-source` is copied onto hundreds of operations during composition, keep `x-aisa-source` flat if nesting `prior_source` would push compiled artifacts toward the 8 MiB file limit, and record reversible prose chains in the review JSON instead.

## 3. Mandatory Self-Check Before Opening or Updating a PR

Before pushing or marking a PR ready for review, **self-audit** every OpenAPI change you authored:

1. **Blind-agent readability check**: Read a representative sample of your new/edited `operation.description`, parameter, and request-body descriptions as an agent choosing a tool with no external docs. Verify that each one answers:
   - *When should an agent choose this endpoint over similar endpoints?*
   - *What exact value/format must be passed for every required and key optional input?*
   - *What core data or side effect does it produce?*
2. **Automated prose completeness & hygiene scan** on every touched `openapi/upstream/*.json`:
   - `0` empty/missing `operation.description`, `parameters[*].description`, or `requestBody` property `description`
   - `0` CJK characters in English upstream files
   - `0` upstream pricing/credit/API-key/placeholder noise strings
   - `0` unintended structural schema diffs (strip `summary`, `description`, and `x-aisa-source.content_hash` and verify byte-identical structure for prose-only PRs)
3. **Run repository verification commands**:
   ```bash
   # Customer-visible vocabulary and internal-note scan
   python scripts/vocab_scan.py <touched-files...>

   # Verify PR scope classification (confirm input_candidate=true for source-only OpenAPI PRs)
   python scripts/contract_change_scope.py --base origin/main --head HEAD

   # Shadow-compile and verify source governance (required for source-only OpenAPI PRs)
   python scripts/check_reviewed_schema_inputs.py \
     --facts-dir <runtime-facts-dir> \
     --base origin/main \
     --output <output-dir>

   # Unit and contract regression suite
   python -m unittest discover -s scripts/tests

   # Navigation and site integrity (when MDX pages, docs.json, or redirects change)
   python scripts/check_nav_integrity.py
   ```

## 4. General Documentation Standards

- Keep English pages and their `zh/` counterparts aligned when editing bilingual docs.
- Never hardcode prices in documentation pages; describe billing semantics only.
- Never commit real API keys, tokens, account identifiers, or production payloads; use `$AISA_API_KEY` in examples.
- Refer to `README.md` for local Mintlify preview (`npx mint dev`) and formal Runtime contract publication workflows.
