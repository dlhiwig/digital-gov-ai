# Proposed multi-township civic data pilot: Beaver Island, Michigan

Date: 2026-12-20 | **Research concept; no municipal endorsement, partnership or deployment claimed.**

## Purpose
Explore whether two small rural local governments can share a digital public-records and service layer while retaining separate legal authority, finances and decision-making. Peaine Township and St. James Township offer a public-source research example. This extends, not replaces, the existing Elizabethtown pilot described in the roadmap.

## Phase 0 — public sources
- Peaine Township: https://www.peainetwp.org/
- St. James Township: https://www.stjamestwp.org/
- Peaine ordinances and maps: https://www.peainetwp.org/government2/planning_commission/peaine_township_codified_ordinances_and_maps.php
- Michigan public meeting rules: https://legislature.mi.gov/Laws/MCL?objectName=MCL-15-263
- Michigan interlocal cooperation: https://legislature.mi.gov/Laws/MCL?objectName=MCL-124-504 and https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-124-505
- Accessibility guidance: https://www.ada.gov/resources/small-entity-compliance-guide/

Inventory public meeting agendas/minutes, budgets, ordinances, master plans and GIS links. Record source URL, jurisdiction, date, retrieval timestamp, hash, document status and correction/version lineage. Prefer upstream links and permitted public data; do not ingest confidential records or personal profiles.

## Phase 1 — reuse minutes-index architecture
Reuse the Elizabethtown fetch/manifest/OCR/extraction/search pipeline where appropriate. Namespace documents and records by jurisdiction, preserve original source and raw extraction, and validate motion, vote, resolution and financial extraction against the source. Provide citations to page/section or primary URL. Build a read-only searchable index first.

## Phase 2 — public assistant and services
Source-grounded Q&A about government services and public procedures; show uncertainty, dates and links, abstain on unsupported questions. Accessible portal with jurisdiction routing, public calendars and public consultation. Prototype request tracking, public finance dashboards and GIS using public or synthetic data. Do not present speculative information as official guidance.

## Phase 3 — optional approved staff workflows
If participating governments authorize a formal pilot, define interlocal agreement, data ownership, procurement, records retention, FOIA, accessibility, cybersecurity, privacy, cost sharing, exit/export and continuity. Keep jurisdiction-specific identity and authorization, separate budgets, audit logs and human decision approval. AI must not adjudicate permits, enforce law, decide voter eligibility or impersonate officials. Do not connect to election systems or process private identity data in this research demo.

## Acceptance criteria
- Source manifest, reproducible ingestion, jurisdiction tagging and verifiable citations.
- Test suite for source freshness, citation accuracy, conflicting ordinances, draft documents and unsupported answers.
- WCAG-oriented keyboard/mobile usability, human fallback and clear non-official labeling.
- Synthetic fixtures; no production credentials; documented backup and data deletion/export procedures.
- Public officials and residents retain agency and equal access; no partisan persuasion or voter profiling.

## Future research
GIS/digital twin combining aggregate public layers for infrastructure capacity and planning scenarios; shared cybersecurity/continuity; evidence-based decision and budget tracing; reusable rural municipality template. Any operational deployment needs independent legal, security and accessibility review and public approval.
