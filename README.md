# FHIR IG QA Analyzer

A service which points to a given github branch, retrieves the most recent QA report from that IG and analyzes the output to:
- categorize the issues by FHIR artifact type (StructureDefinition, Example), severity, affected resource type, related project file.
- groups the errors by common patterns
- identifies which errors were suppressed and why
- (future iteration): leverages LLM to recommend how to resolve the error.

