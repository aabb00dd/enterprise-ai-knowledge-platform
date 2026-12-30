# Security and publication review

## Boundaries

- The application trusts the configured OpenID Connect issuer and the signed workspace and role claims. Authlib validates the ID token and tracks the authorization code flow with state, nonce, and PKCE. The API rechecks PostgreSQL membership for each authenticated request. The local Keycloak realm provisions new users as employees. Demo sign-in is disabled unless explicitly enabled and uses separate synthetic workspaces.
- Every retrieval path scopes queries by tenant and role before ranking. PostgreSQL supplies authorized active index generations and Qdrant applies those filters before dense scoring. Direct source, document, equipment, conversation and MCP lookups authorize independently of any model output.
- Session IDs are short-lived Redis-backed credentials inside signed HttpOnly cookies. Sign-out revokes the Redis session immediately. Mutating browser requests validate origin, and the app rate-limits API access through Redis. Production origins use HTTPS and Secure cookies.
- Uploads have size, format, page, and complexity bounds. The worker rejects encrypted PDFs, embedded files and common active document features. The browser renders extracted evidence as text. Validated originals are served as attachments.
- Instructions inside documents cannot change tool selection or authorize actions. The assistant uses a deterministic coverage gate, blocks common instruction patterns, accepts bounded model evidence indices, and constructs citation objects against authorized pages. Teams still need independent testing on their own corpus and defense against social engineering presented as ordinary document facts.
- Administrative writes require the administrator role. Equipment and maintenance writes require explicit confirmation. Agent and MCP tools are read-only. SQLAlchemy binds typed inputs rather than interpolating user-controlled SQL.
- Services use generated local credentials, and infrastructure listeners default to loopback. Langfuse observations contain counts, latencies, status, model usage and prompt versions. The application does not send question or passage text to Langfuse. Hosted model mode sends authorized excerpts to the explicitly configured provider, so select that mode only when the provider is approved for the data.
- Redis, PostgreSQL and vector storage should be accessible only to the API and worker in a deployed environment. The local identity realm and stores are development configurations.

## Publication scope

Only independently created application code, synthetic pages and question fixtures, and the attributed adaptation of the coursework reciprocal rank fusion routine are included. Abdalrahman Mohammed confirmed permission from coauthor Casper Aborres to republish adapted team code. The original MIT copyright notice and author acknowledgment are preserved. Course lectures, reports, course evaluation rows, original model output, and unrelated coursework are excluded. Benchmarks and screenshots in this project use the synthetic industrial dataset.

Review changed files and commit history before publishing, run the dependency and secret scans, and confirm the upstream BTH commit independently. Keep any local `.env`, generated identity or observability secrets, provider tokens and service volumes outside Git.

## Operational limitations

The prototype uses application-level tenant scoping. It does not configure a database row-level policy or translate every identity-provider role change into an immediate revocation. Signed role claims are synchronized at login. PDF heuristics cannot substitute for isolation and malware scanning of untrusted submissions. Rate limits and aggregate error monitoring need real traffic validation. Conflicts are recognized when current evidence contains comparable values. Authorization, citation integrity, and semantic answers are measured independently.
