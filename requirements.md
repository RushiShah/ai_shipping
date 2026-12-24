# AI Shipping & Logistics Intelligence Platform

## Master Product Requirements Document (PRD)

**Product direction:** Enterprise Logistics Intelligence Platform +
Autonomous AI Logistics Command Center (A + C)\
**Document type:** Master requirements and product blueprint\
**Version:** 1.0\
**Status:** Initial baseline for product discovery, architecture, and
implementation planning\
**Date:** 24 December 2026

------------------------------------------------------------------------

# 1. Executive Summary

The AI Shipping & Logistics Intelligence Platform is an
enterprise-oriented logistics operations platform that combines shipment
lifecycle management, carrier intelligence, document processing, cost
analysis, predictive monitoring, exception management, and AI-powered
workflow automation.

The product will provide a unified operational view of shipping
activities while using specialized AI agents to investigate issues,
explain operational performance, recommend decisions, and execute
approved actions.

The platform is not intended to be only a shipment tracking dashboard or
a chatbot. It is intended to be a connected logistics operations system
with an AI command center at its core.

The product direction combines:

-   **A --- Enterprise Logistics Intelligence Platform:** Core
    operational capabilities for managing shipments, carriers,
    documents, rates, costs, exceptions, and reporting.
-   **C --- Autonomous AI Logistics Platform:** An AI orchestration
    layer that monitors operational data, investigates events,
    coordinates specialized agents, recommends actions, and executes
    permitted actions subject to approval policies.

The initial product should be suitable for a convincing end-to-end
demonstration using realistic seeded and simulated logistics data. Its
architecture should allow real carrier, tracking, mapping, and
enterprise integrations to be added without redesigning the core
platform.

# 2. Product Vision

Create a single platform where logistics teams can manage shipping
operations, understand what is happening, identify what may happen next,
and decide what action should be taken.

The platform should answer four operational questions:

1.  **What is happening?** --- Current shipment, carrier, cost,
    document, and exception status.
2.  **What is going wrong?** --- Delays, missing documents, billing
    discrepancies, carrier performance issues, and unusual patterns.
3.  **What is likely to happen?** --- Delivery risk, estimated delivery
    changes, capacity concerns, and cost trends.
4.  **What should we do?** --- Recommended actions, approval workflows,
    and controlled automation.

## 2.1 Product principles

-   Operational workflows must be connected; modules must not behave as
    isolated demos.
-   AI outputs must be traceable to source data and evidence.
-   AI recommendations must distinguish verified facts, estimates, and
    assumptions.
-   High-impact actions must require authorization and, where
    configured, human approval.
-   All important actions must be auditable.
-   Users must be able to inspect, correct, reject, or override AI
    outputs.
-   The platform must support simulated data initially and real
    integrations later.
-   The system must be multi-tenant and designed for secure
    organization-level data separation.
-   The initial implementation should favor a modular monolith and
    background workers over premature microservices.

# 3. Goals and Non-Goals

## 3.1 Goals

1.  Provide a centralized logistics control tower.
2.  Manage the core shipment lifecycle.
3.  Ingest, classify, extract, and validate shipping documents.
4.  Track shipment events and identify exceptions.
5.  Estimate delivery risk and explain the factors behind predictions.
6.  Compare carriers and shipping options using cost, service, and
    performance data.
7.  Detect potential freight invoice discrepancies.
8.  Provide a central AI Logistics Command Center.
9.  Orchestrate specialized AI agents using controlled tools.
10. Support human approvals and policy-based automation.
11. Provide operational analytics and natural-language reporting.
12. Provide realistic demo workflows with seeded data and simulated
    carrier events.
13. Establish a foundation for production integrations and scaling.

## 3.2 Non-goals for the initial release

The first release is not intended to:

-   Operate a complete warehouse management system.
-   Replace carrier systems or customs authority systems.
-   Guarantee delivery dates or predictive accuracy.
-   Automatically submit legally binding customs declarations.
-   Automatically approve or pay freight invoices.
-   Automatically change carrier bookings without configured
    authorization.
-   Provide a full transportation management system (TMS) covering every
    mode and commercial workflow.
-   Make unsupported claims about live carrier status when only
    simulated data is available.

These may be considered future capabilities.

# 4. Users, Roles, and Permissions

The platform must support organization-level multi-tenancy and
role-based access control (RBAC).

## 4.1 Primary user personas

### Organization Administrator

-   Manages organization settings, users, roles, integrations, and
    policies.
-   Configures approval thresholds and AI automation permissions.
-   Views organization-wide data.

### Logistics / Operations Manager

-   Monitors shipment operations.
-   Reviews delayed and at-risk shipments.
-   Assigns operational work and approves selected actions.
-   Reviews carrier and cost performance.

### Shipment Operator

-   Creates and updates shipments.
-   Uploads documents.
-   Resolves assigned exceptions.
-   Uses AI recommendations within assigned permissions.

### Finance / Accounts User

-   Reviews freight invoices and charges.
-   Investigates discrepancies.
-   Compares invoice amounts with rate agreements.
-   Prepares invoice decisions for authorized approval.

### Compliance User

-   Reviews shipping documentation and compliance flags.
-   Validates required fields and supporting documents.
-   Records review outcomes.

### Analyst / Viewer

-   Views permitted dashboards, reports, and shipment information.
-   Uses read-only AI queries where authorized.
-   Cannot modify operational records or execute actions.

### Platform Administrator

-   Manages platform-level configuration and support functions.
-   Access is separate from customer organization roles and must be
    tightly controlled and audited.

## 4.2 Permission requirements

Permissions must be configurable at minimum by:

-   Organization
-   Role
-   Module
-   Action (view, create, update, delete, approve, execute, export)
-   Data scope, where applicable

The system must enforce authorization in the backend. Hiding a button in
the frontend is not sufficient.

Sensitive operations such as carrier reassignment, shipment
cancellation, invoice approval, and external notifications must have
explicit permission checks.

# 5. Product Scope and Modules

## 5.1 Module 1 --- AI Logistics Control Tower

### Purpose

Provide a unified operational dashboard showing the health and status of
logistics operations.

### Functional requirements

-   Display total shipments and shipment counts by status.
-   Display in-transit, delivered, pending pickup, delayed, at-risk, and
    exception shipments.
-   Display delivery performance and on-time delivery trends.
-   Display shipment volume and shipping cost trends.
-   Display carrier performance summaries.
-   Display unresolved exceptions and pending approvals.
-   Display recent operational events and AI-generated alerts.
-   Provide filters for date range, organization/project, origin,
    destination, carrier, status, and shipping mode.
-   Allow users to navigate from a KPI or chart to the underlying
    records.
-   Provide a map view for shipment locations and routes where location
    data is available.
-   Clearly identify whether information is live, synchronized, seeded,
    or simulated.

### AI capabilities

-   Generate a natural-language summary of current operational health.
-   Identify unusual changes and explain the underlying records.
-   Prioritize issues based on configurable severity and business
    impact.
-   Recommend the next operational action.
-   Summarize changes since the previous reporting period.

### Acceptance criteria

-   Dashboard metrics reconcile with the underlying shipment and event
    records.
-   Filters apply consistently to all relevant widgets.
-   Users can drill down from an alert to the affected shipment or
    record.
-   Simulated data is visibly labeled as simulated.

## 5.2 Module 2 --- Shipment Management

### Purpose

Manage the core shipment lifecycle and maintain a reliable operational
record.

### Functional requirements

-   Create, view, update, search, and filter shipments.
-   Support shipment reference numbers and external tracking numbers.
-   Capture shipper, consignee, pickup, origin, destination, and
    delivery details.
-   Capture shipment mode, service level, package count, weight,
    dimensions, and declared value.
-   Support shipment items and package-level details.
-   Assign a carrier and selected service.
-   Maintain planned pickup, estimated delivery, and actual delivery
    dates.
-   Maintain shipment status and status history.
-   Attach documents to shipments.
-   Record internal notes and operational references.
-   Support CSV import and export with validation and error reporting.
-   Prevent duplicate records using configurable reference checks.
-   Maintain a complete change history.

### Suggested shipment statuses

-   Draft
-   Ready for Dispatch
-   Booked
-   Pickup Scheduled
-   Picked Up
-   In Transit
-   At Facility
-   Customs Hold
-   Out for Delivery
-   Delivery Attempted
-   Delivered
-   Delayed
-   Exception
-   Lost
-   Damaged
-   Cancelled
-   Returned

The implementation must define valid status transitions and must not
allow arbitrary or contradictory transitions.

### Acceptance criteria

-   A user with appropriate permissions can create and update a
    shipment.
-   Every status change creates a timestamped event with its source.
-   Shipment records can be found using shipment reference, tracking
    number, carrier, or relevant filters.
-   Unauthorized users cannot modify shipment records.

## 5.3 Module 3 --- AI Document Intelligence

### Purpose

Extract structured information from logistics documents and identify
missing or inconsistent information.

### Supported document types

-   Commercial Invoice
-   Bill of Lading (BOL)
-   Air Waybill (AWB)
-   Packing List
-   Shipping Label
-   Proof of Delivery (POD)
-   Freight Invoice
-   Purchase Order
-   Customs Declaration
-   Other configurable logistics documents

### Functional requirements

-   Upload PDF, PNG, JPG, and other explicitly supported file formats.
-   Store original files securely in object storage.
-   Classify document type.
-   Extract relevant fields into structured JSON.
-   Store extraction results, confidence information, and processing
    status.
-   Associate documents with a shipment, invoice, or other relevant
    business record.
-   Allow users to review and correct extracted values.
-   Preserve original values and correction history.
-   Flag missing mandatory fields.
-   Compare related documents for inconsistent information.
-   Support retry and failure handling for document processing.
-   Prevent unsupported or malicious file types from being processed.

### Example extraction fields

**Commercial Invoice** - Invoice number and date - Seller / shipper -
Buyer / consignee - Product description - Quantity - Unit price - Total
value - Currency - Country of origin - Declared weight, if present

**Bill of Lading / Air Waybill** - Document number - Shipper -
Consignee - Origin and destination - Carrier - Package count - Gross
weight - Goods description - Shipment references

**Packing List** - Package count - Package identifiers - Item
quantities - Package dimensions - Gross and net weight

**Freight Invoice** - Invoice number - Carrier - Shipment reference -
Base freight - Fuel surcharge - Handling and accessorial charges -
Taxes - Total amount - Currency

### AI validation requirements

-   Compare shipment details across related documents.
-   Identify differences in consignee, origin, destination, quantity,
    package count, weight, and reference numbers.
-   Identify missing or ambiguous information.
-   Explain why a field or document has been flagged.
-   Show the source document and page or location supporting an
    extracted value when available.
-   Do not silently overwrite approved business data.
-   Require user review for low-confidence or high-impact extraction
    results.

### Acceptance criteria

-   Uploading a supported document creates a processing record.
-   The system stores the original document and structured extraction
    output.
-   Users can review and correct extracted fields.
-   Cross-document discrepancies are displayed with evidence.
-   Failed processing is visible and can be retried by an authorized
    user.

## 5.4 Module 4 --- Shipment Tracking and Predictive Intelligence

### Purpose

Maintain shipment event history and estimate delivery risk.

### Functional requirements

-   Ingest tracking events from simulated sources initially.
-   Define an adapter interface for future carrier tracking APIs and
    webhooks.
-   Store event timestamp, received timestamp, event code, description,
    location, source, and raw payload where permitted.
-   Normalize carrier-specific events into common internal event types.
-   Maintain a shipment timeline.
-   Detect shipments with no recent movement.
-   Detect missed milestones and unusual transit durations.
-   Maintain current estimated delivery date and its history.
-   Display the source and timestamp of the latest tracking update.
-   Identify stale tracking data separately from confirmed delays.

### Predictive capabilities

-   Estimate the probability of late delivery.
-   Estimate a revised delivery window where sufficient data exists.
-   Identify risk factors such as missed milestones, route history,
    carrier performance, and event patterns.
-   Explain the factors contributing to a risk score.
-   Display model confidence and data freshness.
-   Allow operations users to provide actual outcomes for model
    evaluation.

### Important requirements

-   A prediction is not a confirmed carrier commitment.
-   Do not present a prediction as a guaranteed delivery date.
-   Initial predictions may use transparent rules or baseline
    statistical models.
-   Machine-learning models should be introduced when sufficient
    representative historical data is available.
-   Predictions must be evaluated against actual outcomes.

### Acceptance criteria

-   Shipment events are stored and displayed in chronological order.
-   Duplicate events are handled idempotently.
-   The system identifies stale tracking data using configurable
    thresholds.
-   Predictions include a timestamp, data basis, confidence or
    uncertainty, and explanation.

## 5.5 Module 5 --- Carrier Management and Performance Intelligence

### Purpose

Maintain carrier information and compare service performance.

### Functional requirements

-   Create and manage carrier records.
-   Maintain supported shipping modes and services.
-   Maintain service regions and coverage information where available.
-   Maintain carrier contacts and integration configuration securely.
-   Store carrier rate cards and service commitments.
-   Store historical shipment performance.
-   Calculate on-time delivery, average transit time, delay rate,
    exception rate, and average cost.
-   Compare carriers by route, mode, service, and date range.
-   Allow users to define business priorities such as cost, speed,
    reliability, or service coverage.

### AI capabilities

-   Explain changes in carrier performance.
-   Identify routes where a carrier is underperforming.
-   Recommend suitable carriers using available rate, coverage,
    commitment, and performance data.
-   Explain the trade-offs behind a recommendation.
-   Identify when data is insufficient for a reliable comparison.

### Acceptance criteria

-   Carrier metrics are calculated from traceable shipment records.
-   Comparisons use equivalent date ranges and service criteria.
-   Recommendations show the data and criteria used.
-   The platform does not claim live carrier rates unless connected to a
    verified live source.

## 5.6 Module 6 --- Shipping Cost and Freight Invoice Intelligence

### Purpose

Analyze shipping costs and identify potential billing discrepancies and
optimization opportunities.

### Functional requirements

-   Maintain carrier rate cards and rate agreements.
-   Store quoted, estimated, and actual shipment costs separately.
-   Store freight invoices and invoice line items.
-   Associate invoices with shipments and carrier agreements.
-   Compare invoice charges against applicable rates and expected
    charges.
-   Identify duplicate invoices and duplicate line items.
-   Identify unexpected or unexplained surcharges.
-   Identify differences in billed weight, dimensional weight, service,
    or destination where source data permits.
-   Support currency and tax fields.
-   Maintain review status and reviewer notes.
-   Export cost analysis and discrepancy reports.

### AI capabilities

-   Explain potential invoice discrepancies.
-   Summarize unusual cost movements.
-   Identify expensive routes and services.
-   Recommend possible carrier or service alternatives.
-   Estimate potential savings with explicit assumptions.

### Controls

-   A discrepancy is a review flag, not proof of fraud or an incorrect
    invoice.
-   Rate calculations must use deterministic business rules.
-   AI may explain and prioritize discrepancies but must not invent
    rates or charges.
-   Invoice approval and payment must remain separate authorized
    workflows.

### Acceptance criteria

-   Each flagged discrepancy links to the source invoice line and
    comparison basis.
-   Users can mark findings as valid, invalid, or requiring more
    information.
-   Calculated amounts can be reproduced from stored inputs and rule
    versions.

## 5.7 Module 7 --- AI Logistics Command Center

### Purpose

Provide a central conversational interface for querying logistics
operations and initiating permitted workflows.

### Functional requirements

-   Accept natural-language questions.
-   Identify the user's intent and relevant organization/data scope.
-   Retrieve relevant structured records through authorized backend
    tools.
-   Query shipment, carrier, cost, document, and exception information.
-   Summarize results with links to underlying records.
-   Generate structured findings and recommendations.
-   Support follow-up questions with relevant conversation context.
-   Display which data sources were used and when they were last
    updated.
-   Allow users to inspect the reasoning summary and evidence behind
    recommendations.
-   Maintain conversation and tool execution audit records according to
    retention policy.

### Example user requests

-   "Show shipments likely to be delayed this week."
-   "Why has shipment SHP-1024 not moved?"
-   "Compare carrier performance for Mumbai to New York."
-   "Find freight invoices with unexpected charges."
-   "Which routes have the highest shipping cost per kilogram?"
-   "Summarize unresolved exceptions for my team."
-   "Find a lower-cost carrier without missing the required delivery
    date."
-   "Prepare a weekly logistics performance report."

### Response requirements

AI responses should distinguish: - Verified facts from source records. -
Calculated values. - Predictions and estimates. - Recommendations. -
Missing or unavailable information.

Responses must include relevant record references and must not claim
that an action has been completed unless the action tool confirms
success.

## 5.8 Module 8 --- Specialized AI Agents and Orchestration

### Purpose

Use specialized agents for bounded logistics tasks coordinated by a
central orchestrator.

### Initial agent definitions

**Document Agent** - Classifies documents. - Extracts fields. - Compares
related documents. - Flags missing and inconsistent information.

**Tracking Agent** - Summarizes shipment history. - Identifies stale or
unusual tracking events. - Retrieves tracking information through
configured adapters.

**Delay Risk Agent** - Calculates or retrieves delay risk. - Explains
contributing factors. - Suggests investigation priorities.

**Carrier Intelligence Agent** - Compares carrier performance. -
Evaluates service suitability. - Explains carrier trade-offs.

**Cost Optimization Agent** - Analyzes rates and shipment costs. -
Identifies possible savings. - Compares service options using explicit
constraints.

**Invoice Audit Agent** - Compares invoice line items against rate
agreements and shipment records. - Flags potential discrepancies. -
Prepares review summaries.

**Exception Resolution Agent** - Investigates operational exceptions. -
Collects relevant evidence. - Proposes corrective actions. - Initiates
permitted actions after approval.

**Reporting Agent** - Generates summaries, tables, and management
reports from authorized data.

### Orchestrator requirements

-   Route requests to the appropriate agent or agents.
-   Support sequential and parallel agent execution where appropriate.
-   Pass only the minimum necessary context to each agent.
-   Enforce user permissions and organization scope for every tool call.
-   Validate tool inputs and outputs.
-   Apply timeouts, retry limits, and failure handling.
-   Prevent uncontrolled agent loops.
-   Record agent, model, tool, execution status, and relevant output
    metadata.
-   Provide a clear execution trace for authorized users.
-   Allow a task to stop, pause, or request human input.

### Architecture principle

Agents must not receive unrestricted database or infrastructure access.
They should use narrowly scoped application tools with validated input
schemas and authorization checks.

## 5.9 Module 9 --- Exception Management and Human Approval

### Purpose

Manage operational problems through a structured investigation and
resolution workflow.

### Exception categories

-   Delivery delay
-   Missed pickup
-   No tracking movement
-   Customs hold
-   Missing document
-   Document mismatch
-   Address issue
-   Failed delivery attempt
-   Damaged shipment
-   Lost shipment
-   Unexpected charge
-   Carrier service failure
-   Other configurable exception

### Functional requirements

-   Create exceptions manually or from system/AI detection.
-   Assign severity, owner, status, and due date.
-   Link exceptions to shipments, documents, invoices, and carrier
    records.
-   Store investigation notes and evidence.
-   Display AI-generated summaries and recommendations.
-   Support assignment, escalation, comments, and resolution.
-   Track resolution time and outcome.
-   Maintain a complete activity history.

### Approval workflow

-   Define action types requiring approval.
-   Define approvers by role and organization policy.
-   Support pending, approved, rejected, expired, and cancelled states.
-   Capture approver, timestamp, comments, and decision.
-   Revalidate the action and permissions before execution.
-   Record execution result after approval.
-   Prevent duplicate execution of the same approved action.

### Example controlled actions

-   Reassign a carrier.
-   Request a pickup change.
-   Send a customer notification.
-   Create a carrier support request.
-   Mark a document as reviewed.
-   Escalate an exception.
-   Prepare an invoice dispute.

The platform should support dry-run mode for demonstrations and testing.

## 5.10 Module 10 --- Customs and Compliance Assistance

### Purpose

Identify missing or inconsistent shipping information and assist users
with documentation readiness.

### Functional requirements

-   Maintain configurable document requirements by shipment type, mode,
    and trade lane.
-   Check whether required documents are present.
-   Identify missing or incomplete fields.
-   Compare declared goods information across documents.
-   Support HS code suggestions as reviewable assistance.
-   Flag potentially restricted or controlled goods for specialist
    review.
-   Record compliance review status and notes.
-   Maintain the source and version of applicable rules.

### Safety and reliability requirements

-   Do not present AI suggestions as official customs determinations.
-   Do not automatically submit declarations in the initial release.
-   Show uncertainty and request expert review where classification or
    regulation is unclear.
-   Regulatory rules must be versioned and sourced from approved
    reference material.

## 5.11 Module 11 --- Warehouse and Fulfillment Visibility (Future / Optional)

### Purpose

Provide basic visibility between order readiness, fulfillment, and
shipment dispatch.

### Potential capabilities

-   Warehouse records and locations.
-   Inventory snapshots.
-   Order fulfillment status.
-   Picking and packing milestones.
-   Dispatch readiness.
-   Stock shortage alerts.
-   Basic warehouse performance metrics.
-   Suggested fulfillment location based on available inventory and
    shipping constraints.

This module should remain optional for the first core release unless the
selected demo scenario requires it.

## 5.12 Module 12 --- Analytics and Report Generation

### Purpose

Provide operational and management reporting across the platform.

### Functional requirements

-   Provide standard shipment, carrier, cost, invoice, and exception
    reports.
-   Support date, carrier, route, mode, and status filters.
-   Display charts, tables, and drill-down records.
-   Generate natural-language summaries.
-   Export authorized reports to CSV, Excel, and PDF.
-   Record report generation metadata and filters.
-   Clearly label estimates and simulated data.

### Example reports

-   Daily shipment operations report.
-   Weekly delayed shipment report.
-   Monthly carrier performance report.
-   Freight cost by route and carrier.
-   Invoice discrepancy report.
-   Exception resolution report.
-   Delivery performance trend.
-   AI-generated executive operations summary.

# 6. Autonomous AI Operating Model

The autonomous capabilities are a core differentiator, but autonomy must
be introduced in controlled levels.

## 6.1 Autonomy levels

**Level 0 --- Observe** - Read authorized data. - Summarize and answer
questions. - No recommendations or changes.

**Level 1 --- Recommend** - Detect issues. - Explain findings. -
Recommend next steps. - No external or operational changes.

**Level 2 --- Prepare** - Prepare a draft action, message, ticket, or
proposed update. - Show the user what would happen. - Require explicit
confirmation before execution.

**Level 3 --- Execute with approval** - Submit an action for approval. -
Execute only after an authorized approval. - Record the approval and
execution result.

**Level 4 --- Policy-based automation** - Execute narrowly defined
low-risk actions automatically when an administrator explicitly enables
a policy. - Apply limits, monitoring, rollback or compensation where
possible, and audit logging. - Provide a kill switch.

The initial release should support Levels 0--3. Level 4 should be
introduced only for carefully selected low-risk actions after testing.

## 6.2 Action safety requirements

-   Read-only tools must be separated from write/action tools.
-   Every action must have a defined input schema and permission
    requirement.
-   High-impact actions must require approval.
-   Actions must be idempotent where possible.
-   External calls must use timeouts and safe retry policies.
-   The system must record requested action, actor, approval, tool
    result, and final status.
-   AI must not bypass approval policies by calling a different tool.
-   A user must be able to cancel a pending action.
-   The system must not claim success before receiving a successful
    execution result.

# 7. Key End-to-End User Journeys

## Journey 1 --- Create a shipment from documents

1.  User uploads a commercial invoice and packing list.
2.  Document processing classifies both files.
3.  AI extracts shipment and package information.
4.  Validation checks required fields and compares documents.
5.  User reviews low-confidence fields and discrepancies.
6.  User confirms the information.
7.  System creates a shipment draft.
8.  User completes missing fields and saves the shipment.
9.  Audit history records the source documents and user confirmation.

## Journey 2 --- Investigate a potentially delayed shipment

1.  Tracking events arrive or are simulated.
2.  Monitoring detects a missed milestone or stale movement.
3.  Delay-risk logic evaluates available evidence.
4.  Tracking and Delay Risk Agents prepare an investigation summary.
5.  Command Center presents the affected shipment, risk factors, and
    recommended actions.
6.  Operations user reviews the recommendation.
7.  User approves or rejects a proposed action.
8.  The system records the decision and monitors the outcome.

## Journey 3 --- Compare carriers and prepare a reassignment

1.  User selects a shipment and required delivery constraints.
2.  System retrieves eligible carrier services and applicable rate data.
3.  Carrier Intelligence Agent compares cost, service commitment, and
    historical performance.
4.  AI explains the trade-offs and data limitations.
5.  User selects a proposed alternative.
6.  System creates an approval request if required.
7.  Authorized approver approves or rejects.
8.  If approved, the configured carrier adapter executes the change or
    the system records a simulated result.
9.  Shipment and audit history are updated only after confirmed
    execution.

## Journey 4 --- Review a freight invoice

1.  User uploads a freight invoice.
2.  AI extracts invoice header and line-item information.
3.  System matches the invoice to shipment and rate agreement records.
4.  Deterministic rules calculate expected charges.
5.  Invoice Audit Agent explains potential discrepancies.
6.  Finance user reviews each finding.
7.  User records a decision or prepares a dispute.
8.  Authorized user approves the final invoice workflow.

## Journey 5 --- Ask the Logistics Command Center for an operational review

1.  User asks a natural-language question.
2.  Orchestrator identifies the intent and required data.
3.  Backend tools retrieve authorized records.
4.  Specialized agents analyze relevant subsets.
5.  Orchestrator combines the results.
6.  Response includes findings, calculations, evidence, limitations, and
    recommended actions.
7.  User can open the referenced records or request an approved
    workflow.

# 8. Core Data Model

The database design should be normalized around the following entities.
Final schema and relationships must be defined during technical design.

## 8.1 Tenant and access entities

-   organizations
-   projects
-   users
-   roles
-   permissions
-   user_roles
-   organization_settings
-   approval_policies
-   integration_connections
-   audit_logs

## 8.2 Shipment entities

-   shipments
-   shipment_parties
-   shipment_addresses
-   shipment_items
-   shipment_packages
-   shipment_events
-   shipment_status_history
-   shipment_notes
-   shipment_assignments

## 8.3 Carrier and pricing entities

-   carriers
-   carrier_services
-   carrier_service_areas
-   carrier_rate_cards
-   carrier_rate_rules
-   carrier_performance_metrics
-   shipment_quotes
-   shipment_costs

## 8.4 Document entities

-   documents
-   document_versions
-   document_extractions
-   document_extracted_fields
-   document_validation_results
-   document_relationships

## 8.5 Invoice entities

-   freight_invoices
-   freight_invoice_lines
-   invoice_matches
-   invoice_discrepancies
-   invoice_reviews

## 8.6 Exception and approval entities

-   shipment_exceptions
-   exception_assignments
-   exception_comments
-   exception_evidence
-   approval_requests
-   approval_decisions
-   action_executions

## 8.7 AI entities

-   ai_conversations
-   ai_messages
-   ai_agent_runs
-   ai_tool_executions
-   ai_predictions
-   ai_recommendations
-   ai_evaluation_results
-   ai_knowledge_sources
-   ai_prompt_versions

## 8.8 Data design requirements

-   Use UUID or another consistent non-guessable identifier strategy for
    externally exposed records.
-   Include organization scoping on tenant-owned data.
-   Use project scoping where project-level separation is required.
-   Define foreign keys and appropriate indexes.
-   Use soft deletion only where business and compliance requirements
    permit it.
-   Store timestamps consistently in UTC and display them in the user's
    configured timezone.
-   Store currency as an explicit ISO currency code.
-   Store units explicitly for weight and dimensions.
-   Preserve raw external event payloads only where permitted and with
    appropriate retention.
-   Use immutable or append-only audit records for critical actions.
-   Apply row-level security or equivalent enforcement where
    appropriate, in addition to application authorization.

# 9. Technical Architecture

## 9.1 Recommended initial stack

  -----------------------------------------------------------------------
  Layer                               Recommended technology
  ----------------------------------- -----------------------------------
  Frontend                            Next.js + TypeScript

  UI components                       Tailwind CSS + shadcn/ui

  Backend                             Python + FastAPI

  Primary database                    PostgreSQL

  Geospatial extensions               PostGIS

  Vector search                       pgvector

  Cache                               Redis

  Background jobs                     Celery or an equivalent worker
                                      system

  Event and queue services            AWS SQS and EventBridge when
                                      deployed on AWS

  Object storage                      AWS S3

  AI orchestration                    LangGraph or a comparable explicit
                                      orchestration framework

  LLM                                 OpenAI API through a provider
                                      abstraction

  Document extraction                 AWS Textract or a replaceable
                                      OCR/document extraction adapter

  Authentication                      Secure session/JWT approach with
                                      RBAC

  Containers                          Docker

  Deployment                          AWS ECS initially

  Monitoring                          CloudWatch plus structured
                                      application telemetry

  CI/CD                               GitHub Actions
  -----------------------------------------------------------------------

Technology choices should be validated against current project
constraints before implementation. Avoid introducing a technology solely
because it is listed here.

## 9.2 Architectural style

Start with a modular monolith:

-   One FastAPI application organized by domain modules.
-   Separate background worker processes for long-running jobs.
-   Clear service and repository boundaries.
-   A shared PostgreSQL database with tenant-aware access controls.
-   S3 for documents and generated files.
-   Redis for cache and short-lived coordination.
-   Queue-based processing for document extraction, event handling,
    reports, and agent jobs.
-   Adapter interfaces for carrier, tracking, mapping, and notification
    integrations.

Extract independent services only when scaling, reliability, or
deployment needs justify doing so.

## 9.3 Logical components

1.  Web application
2.  API application
3.  Authentication and authorization
4.  Shipment domain
5.  Carrier and rate domain
6.  Document processing worker
7.  Tracking/event ingestion worker
8.  Prediction and analytics module
9.  AI orchestration service
10. Approval and action execution service
11. Notification service
12. Reporting service
13. PostgreSQL/PostGIS/pgvector
14. Redis
15. S3
16. External integration adapters

## 9.4 Event-driven processing

Important domain events should be published or queued, including:

-   ShipmentCreated
-   ShipmentUpdated
-   ShipmentBooked
-   TrackingEventReceived
-   ShipmentMilestoneMissed
-   ShipmentRiskChanged
-   DocumentUploaded
-   DocumentExtractionCompleted
-   DocumentDiscrepancyDetected
-   FreightInvoiceUploaded
-   InvoiceDiscrepancyDetected
-   ExceptionCreated
-   ApprovalRequested
-   ApprovalCompleted
-   ActionExecutionCompleted

Event processing must be idempotent and support retries, dead-letter
handling, and observability.

# 10. Integration Strategy

## 10.1 Carrier integrations

Design a common carrier adapter interface supporting capabilities such
as:

-   Rate lookup
-   Shipment booking
-   Label generation
-   Tracking lookup
-   Tracking webhook ingestion
-   Pickup requests
-   Cancellation, where supported
-   Proof-of-delivery retrieval

Not every carrier will support every capability. The platform must
expose capability availability per integration.

Potential future providers include UPS, FedEx, DHL, and regional
carriers. Real integrations require credentials, provider approval where
applicable, and compliance with provider terms.

## 10.2 Other integrations

Potential integrations:

-   Mapping and geocoding provider
-   Email and notification provider
-   ERP/order management systems
-   Accounting systems
-   Warehouse management systems
-   Customs/reference data providers
-   Identity provider / SSO

## 10.3 Integration requirements

-   Store credentials in a secrets manager, never in source code or
    plain database fields.
-   Support sandbox/test and production environments separately.
-   Use webhook signature verification where supported.
-   Apply rate limits and backoff.
-   Record request metadata and sanitized responses.
-   Avoid storing sensitive payload fields unnecessarily.
-   Clearly label simulated integrations.

# 11. AI, RAG, and Knowledge Management

## 11.1 Knowledge sources

The platform may use:

-   Carrier service documentation.
-   Carrier rate agreements.
-   Internal logistics SOPs.
-   Organization-specific operating procedures.
-   Approved shipping and compliance reference documents.
-   Historical operational records, subject to access controls.

## 11.2 Retrieval requirements

-   Ingest approved documents.
-   Extract and chunk content with source metadata.
-   Store embeddings in pgvector or another approved vector store.
-   Filter retrieval by organization and user permissions.
-   Return source references with answers.
-   Support document versioning and re-indexing.
-   Remove or invalidate stale knowledge when source documents change.

## 11.3 AI reliability requirements

-   Use deterministic code for financial calculations and business
    rules.
-   Use LLMs for interpretation, summarization, extraction assistance,
    and reasoning over retrieved evidence.
-   Validate structured model outputs against schemas.
-   Use confidence thresholds and human review for uncertain results.
-   Prevent prompt injection in uploaded documents and retrieved content
    from becoming executable instructions.
-   Treat external content as untrusted data.
-   Never allow an LLM to directly construct unrestricted SQL or execute
    arbitrary code.
-   Maintain prompt and model version metadata.
-   Build evaluation datasets for extraction, classification, prediction
    explanations, and agent task completion.
-   Monitor cost, latency, failure rates, and quality.

# 12. User Interface and Navigation

## 12.1 Proposed primary navigation

1.  Overview / Control Tower
2.  Shipments
3.  Tracking
4.  Documents
5.  Carriers
6.  Rates & Costs
7.  Freight Invoices
8.  Exceptions
9.  AI Command Center
10. Reports & Analytics
11. Integrations
12. Administration

Some modules may be grouped under Operations or Intelligence in the
final design.

## 12.2 Key screens

-   Login and organization selection
-   Control Tower dashboard
-   Shipment list and shipment detail
-   Shipment creation wizard
-   Shipment map and timeline
-   Document inbox
-   Document review and comparison
-   Carrier list and carrier profile
-   Carrier comparison
-   Rate card management
-   Freight invoice list and invoice review
-   Exception queue and exception detail
-   Approval inbox
-   AI Command Center
-   Agent execution detail
-   Reports
-   Integration configuration
-   User, role, and policy administration
-   Audit log viewer

## 12.3 UX requirements

-   Use consistent status and severity indicators.
-   Provide useful empty, loading, success, and failure states.
-   Support responsive layouts, with desktop as the primary operations
    experience.
-   Make AI-generated content visually distinguishable from verified
    source data.
-   Provide direct links from AI findings to underlying records.
-   Show timestamps and data freshness.
-   Avoid presenting simulated data as real-time information.
-   Provide accessible labels, keyboard navigation, and clear error
    messages.

# 13. Non-Functional Requirements

## 13.1 Security

-   Enforce authentication and backend authorization.
-   Enforce tenant isolation on every data access path.
-   Encrypt data in transit and at rest.
-   Secure secrets using a secrets manager.
-   Validate and sanitize all user inputs.
-   Apply upload limits, MIME/type checks, malware scanning where
    available, and safe file handling.
-   Protect against common web application vulnerabilities.
-   Apply rate limiting to sensitive endpoints and AI operations.
-   Maintain audit trails for critical data and actions.
-   Use least-privilege IAM and service permissions.
-   Support secure session management and MFA where configured.

## 13.2 Privacy and data governance

-   Define retention periods for documents, prompts, conversations, and
    event payloads.
-   Avoid sending unnecessary personal or confidential data to external
    AI providers.
-   Redact sensitive fields where appropriate.
-   Define data export and deletion workflows.
-   Record external AI processing dependencies.
-   Provide organization-level configuration for data handling where
    applicable.

## 13.3 Performance and scalability

Initial targets to validate through testing:

-   Standard API reads: p95 under 500 ms for normal indexed queries.
-   Standard API writes: p95 under 800 ms, excluding external provider
    calls.
-   Dashboard initial data: target under 3 seconds for typical
    seeded/demo datasets.
-   Long-running work must be asynchronous.
-   AI responses should stream where supported, with clear timeout and
    failure handling.
-   Support pagination and server-side filtering for large datasets.
-   Use indexes based on observed query patterns.
-   Avoid loading large shipment histories or documents into a single
    API response.

These are initial engineering targets, not guaranteed performance
commitments.

## 13.4 Reliability and observability

-   Structured logs with correlation IDs.
-   Metrics for API, worker, queue, integration, and AI operations.
-   Error tracking and alerting.
-   Retry policies with bounded attempts.
-   Dead-letter queues for failed asynchronous work.
-   Health and readiness endpoints.
-   Backup and restore procedures.
-   Documented recovery procedures.
-   Auditability of AI and external actions.

## 13.5 Maintainability

-   Domain-oriented modular code structure.
-   Type hints and schema validation.
-   Automated unit, integration, and end-to-end tests.
-   API documentation.
-   Database migrations.
-   Environment-specific configuration.
-   Clear developer setup instructions.
-   Architecture Decision Records for important technical decisions.

# 14. Demo Data and Simulation Requirements

The initial demo must work without requiring live carrier credentials.

## 14.1 Seed data

Create realistic synthetic records for:

-   Multiple organizations and users.
-   Multiple carriers and carrier services.
-   Shipments across different routes and modes.
-   Shipment events and status histories.
-   Commercial invoices, BOLs, packing lists, PODs, and freight
    invoices.
-   Rate cards and shipment cost records.
-   Delayed, at-risk, delivered, and exception shipments.
-   Invoice discrepancies.
-   AI recommendations and approval records.

All synthetic records must be clearly identified as demo data.

## 14.2 Simulation engine

Provide controlled simulation for:

-   Tracking event updates.
-   Shipment delays.
-   Missed milestones.
-   Delivery completion.
-   Customs holds.
-   Failed delivery attempts.
-   Carrier service disruptions.
-   Unexpected invoice charges.

The simulator should support repeatable scenarios and reset
functionality.

## 14.3 Required demo scenarios

1.  Upload and validate a commercial invoice and packing list.
2.  Create a shipment from reviewed document data.
3.  Simulate tracking events and a delayed shipment.
4.  Show a delay-risk assessment and supporting evidence.
5.  Compare carrier alternatives using seeded rates and performance.
6.  Prepare a carrier reassignment for approval.
7.  Upload a freight invoice and detect a rate discrepancy.
8.  Ask the AI Command Center for a complete operational summary.
9.  Demonstrate an approved action and its audit trail.

# 15. Testing and Quality Requirements

## 15.1 Backend tests

-   Unit tests for domain logic.
-   API tests for CRUD and validation.
-   Authorization and tenant-isolation tests.
-   Shipment status transition tests.
-   Rate calculation tests.
-   Invoice comparison tests.
-   Event idempotency tests.
-   Approval and action execution tests.
-   Integration adapter contract tests.

## 15.2 AI tests

-   Document classification accuracy.
-   Field extraction accuracy.
-   Cross-document discrepancy detection.
-   Hallucination and unsupported-claim tests.
-   Tool selection and argument validation.
-   Tenant isolation in retrieval and tool use.
-   Agent loop and timeout handling.
-   Recommendation evidence coverage.
-   Prompt injection resistance.
-   Evaluation of model changes against a fixed test dataset.

## 15.3 Frontend tests

-   Component and interaction tests.
-   Form validation tests.
-   Role-based UI behavior.
-   Shipment and document workflow tests.
-   Dashboard filter and drill-down tests.
-   AI Command Center interaction tests.
-   Responsive layout and accessibility tests.

## 15.4 End-to-end tests

Automate the critical user journeys described in Section 7, including
approval and failure paths.

# 16. Delivery Roadmap

The roadmap is capability-based. Final estimates and sequencing should
be confirmed after technical discovery.

## Phase 0 --- Discovery and Foundation

-   Confirm product scope and primary demo journeys.
-   Define domain model and architecture.
-   Set up repository, coding standards, environments, and CI.
-   Implement authentication, organizations, projects, roles, and
    permissions.
-   Implement audit logging and application shell.
-   Create seed-data strategy.

**Exit criteria:** Secure application foundation, documented
architecture, and repeatable local setup.

## Phase 1 --- Core Logistics Platform

-   Control Tower dashboard.
-   Shipment CRUD and lifecycle.
-   Shipment items, packages, parties, and addresses.
-   Carrier and service management.
-   Shipment event timeline.
-   Search, filters, pagination, and exports.
-   Demo data and initial simulator.

**Exit criteria:** Users can manage shipments and understand their
operational status using seeded/simulated data.

## Phase 2 --- Document Intelligence

-   Secure document upload and storage.
-   Document classification and extraction.
-   Structured extraction storage.
-   Review and correction interface.
-   Cross-document validation.
-   Shipment association.
-   Processing retries and failure handling.

**Exit criteria:** A user can upload, review, correct, and use
document-derived data to create a shipment.

## Phase 3 --- Tracking and Predictive Intelligence

-   Tracking adapter interface.
-   Simulated tracking event ingestion.
-   Event normalization and deduplication.
-   Stale tracking and milestone detection.
-   Initial explainable delay-risk rules.
-   Risk dashboard and shipment timeline improvements.

**Exit criteria:** A simulated shipment can become at risk, with an
explainable finding and linked evidence.

## Phase 4 --- Carrier and Cost Intelligence

-   Carrier rate cards.
-   Carrier performance metrics.
-   Carrier comparison.
-   Shipment cost records.
-   Freight invoice extraction and matching.
-   Deterministic invoice discrepancy rules.
-   AI explanation of cost findings.

**Exit criteria:** Users can compare carrier options and investigate
invoice discrepancies using seeded data.

## Phase 5 --- AI Command Center and Agents

-   Conversational interface.
-   Orchestrator and tool registry.
-   Shipment query tools.
-   Document and tracking agents.
-   Delay-risk and carrier intelligence agents.
-   Cost and invoice audit agents.
-   Reporting agent.
-   Evidence references and execution trace.

**Exit criteria:** Users can ask meaningful operational questions and
receive evidence-backed answers from authorized data.

## Phase 6 --- Exception Management and Controlled Autonomy

-   Exception queue and assignment.
-   AI investigation summaries.
-   Recommendation records.
-   Approval policies and approval inbox.
-   Action execution service.
-   Dry-run mode.
-   Audit and failure handling.
-   Controlled external action adapter interfaces.

**Exit criteria:** The system can prepare and execute a permitted
simulated action after approval, with a complete audit trail.

## Phase 7 --- Advanced Capabilities

-   Customs and compliance assistance.
-   Advanced predictive models when sufficient data exists.
-   Warehouse visibility if required.
-   More carrier and enterprise integrations.
-   Advanced reporting.
-   Carefully scoped policy-based automation.

**Exit criteria:** Advanced capabilities are independently tested and
enabled only where reliable data and operational controls exist.

# 17. MVP Definition

The first meaningful end-to-end MVP should include:

1.  Authentication, organization, project, and RBAC.
2.  Control Tower dashboard.
3.  Shipment management and shipment timeline.
4.  Carrier management and seeded rate cards.
5.  Document upload, extraction, review, and validation.
6.  Simulated tracking and explainable delay-risk detection.
7.  Carrier comparison.
8.  Freight invoice discrepancy analysis.
9.  AI Command Center with authorized read tools.
10. At least three specialized agents.
11. Exception management.
12. Human approval workflow for one or more demo actions.
13. Audit trail.
14. Repeatable demo scenarios and seed data.

The MVP should not attempt every future module at production depth. A
smaller number of complete, connected workflows is more valuable than
many disconnected screens.

# 18. Success Metrics

Product success should be measured through functional and operational
indicators.

## Product usage

-   Number of active users.
-   Number of shipments managed.
-   Number of documents processed.
-   Number of AI Command Center queries.
-   Number of exceptions reviewed.
-   Number of reports generated.

## Operational intelligence

-   Percentage of predictions with measurable outcomes.
-   Delay-risk precision and recall when labeled data is available.
-   Document extraction accuracy by field and document type.
-   Percentage of AI findings with supporting evidence.
-   Percentage of recommendations accepted, rejected, or modified.

## Workflow efficiency

-   Time to create a shipment from documents.
-   Time to investigate a shipment exception.
-   Time to review a freight invoice.
-   Average exception resolution time.
-   Number of manual steps reduced in tested workflows.

## Financial analysis

-   Value of identified potential invoice discrepancies.
-   Estimated savings from carrier recommendations.
-   Actual realized savings where verified.

Do not report estimated savings as realized savings.

# 19. Risks and Mitigations

  -----------------------------------------------------------------------
  Risk                                Mitigation
  ----------------------------------- -----------------------------------
  Inaccurate document extraction      Confidence thresholds, evidence,
                                      human review, field-level
                                      evaluation

  Poor prediction quality             Start with explainable rules,
                                      collect outcomes, evaluate models

  Incorrect AI recommendations        Evidence requirements,
                                      deterministic constraints, approval
                                      gates

  Unauthorized actions                Backend RBAC, scoped tools,
                                      approval policies, audit trail

  Carrier API limitations             Adapter architecture, capability
                                      checks, simulation mode

  Unreliable external data            Data freshness indicators, source
                                      attribution, stale-data handling

  Prompt injection                    Treat documents and retrieved
                                      content as untrusted data; restrict
                                      tools

  High AI cost                        Model routing, caching where safe,
                                      bounded context, usage monitoring

  Tenant data leakage                 Tenant-aware queries, database
                                      controls, isolation tests

  Excessive initial scope             Deliver connected workflows in
                                      phases; defer optional modules
  -----------------------------------------------------------------------

# 20. Required Project Documentation

The implementation team should maintain the following documentation:

-   `README.md` --- Product overview and developer setup.
-   `docs/PRODUCT_REQUIREMENTS.md` --- Approved product requirements.
-   `docs/SYSTEM_ARCHITECTURE.md` --- System architecture and component
    boundaries.
-   `docs/DATABASE_DESIGN.md` --- Entities, relationships, indexes, and
    tenant strategy.
-   `docs/API_SPECIFICATION.md` --- API contracts and examples.
-   `docs/AI_AGENT_DESIGN.md` --- Agent responsibilities, tools, and
    orchestration.
-   `docs/AI_GUARDRAILS.md` --- AI safety, evidence, permissions, and
    approval rules.
-   `docs/INTEGRATION_DESIGN.md` --- Carrier and external integration
    adapters.
-   `docs/SECURITY_AND_PRIVACY.md` --- Security and data governance.
-   `docs/TESTING_STRATEGY.md` --- Testing and evaluation.
-   `docs/DEPLOYMENT_GUIDE.md` --- Local, staging, and production
    deployment.
-   `docs/DEMO_SCENARIOS.md` --- Seed data and repeatable demo
    walkthroughs.
-   `docs/ADR/` --- Architecture Decision Records.

Documentation must explain business workflows in clear language as well
as technical implementation details. Existing project documentation must
be inspected before creating or changing files.

# 21. Implementation Instructions for the Engineering / AI Coding Team

Use this document as the master product baseline, not as permission to
implement every module in one pass.

Before coding:

1.  Inspect the existing repository and its documentation.
2.  Identify the current framework, dependencies, conventions, and
    reusable components.
3.  Create a project understanding document and implementation plan.
4.  Identify ambiguities, dependencies, and technical risks.
5.  Propose the domain model and API boundaries.
6.  Propose the phased backlog with acceptance criteria.
7.  Confirm the first end-to-end workflow before implementation.

During implementation:

-   Follow the approved architecture and domain boundaries.
-   Build complete vertical slices rather than disconnected UI screens.
-   Keep business calculations deterministic and testable.
-   Use migrations for schema changes.
-   Add tests with each feature.
-   Keep secrets and credentials out of source code.
-   Use adapters for external providers.
-   Clearly label simulated integrations and data.
-   Ensure AI tools enforce the same permissions as normal APIs.
-   Record important AI decisions and action executions.
-   Do not silently change approved requirements; document proposed
    changes.

At the end of each phase:

-   Run relevant automated tests.
-   Validate acceptance criteria.
-   Update technical and user-facing documentation.
-   Record known limitations.
-   Provide a concise implementation summary and remaining work.

# 22. Open Decisions to Resolve During Discovery

The following decisions should be confirmed before the relevant
implementation phase:

1.  Initial target customer: freight forwarder, shipper, 3PL, or a
    generic logistics operator.
2.  Initial shipping modes: parcel, road freight, air freight, ocean
    freight, or a selected subset.
3.  Primary demo trade lanes and countries.
4.  Whether projects represent customer projects, business units, or
    operational workspaces.
5.  Required shipment and package data fields.
6.  Initial carrier adapters and their available sandbox access.
7.  Mapping/geocoding provider.
8.  Document extraction provider and supported languages.
9.  LLM model selection and data-processing requirements.
10. Initial approval matrix and permitted automated actions.
11. Data retention and audit requirements.
12. Whether warehouse visibility is required in the first release.

Recommended default for the first demo: target a generic logistics
operator, support parcel and freight-style shipment records, use
synthetic multi-country data, simulate carrier events, and keep all
external actions in dry-run or approval-controlled mode.

------------------------------------------------------------------------

# Appendix A --- Definition of Done

A feature is complete only when:

-   Its user story and acceptance criteria are satisfied.
-   Backend authorization and tenant isolation are enforced.
-   Input validation and error handling are implemented.
-   Relevant unit and integration tests pass.
-   UI loading, empty, success, and failure states are handled.
-   Audit requirements are implemented.
-   Documentation is updated.
-   Simulated versus live data is clearly identified.
-   AI outputs include evidence and uncertainty where applicable.
-   Any action execution follows the configured permission and approval
    policy.

# Appendix B --- Product Positioning

**Suggested positioning statement:**

"An AI-powered logistics operations platform that gives businesses one
place to manage shipments, understand carrier and freight performance,
detect risks, investigate exceptions, and automate approved operational
workflows."

**Core differentiator:**

The combination of a connected enterprise logistics platform and an
evidence-driven AI Command Center that can move from operational
question to investigation, recommendation, approval, and controlled
execution.

**Product promise:**

Know what is happening across your shipping operations, understand what
needs attention, and take the right action with AI assistance.
