# KenJoe OS — Consolidated Architecture & Specification Notes (Source A: Gemini)

**Author / IP Attribution:** Joe Solares Castaneda Jr.  
**Last Consolidated:** 2026-11-30  
**Purpose:** Baseline reference file representing all consolidated **KenJoe OS** architecture, passkey registry rules, regular user parity (`joey`, `D`), media boundaries (`ULTRAPLAY`, `Whacker 0.1`), and route hierarchy decisions for triangulation against ChatGPT notes (`triangulation/chatgpt-notes.md`).

---

## 1. System Identity & Governance Principles

- **Core Attribution:** KenJoe OS is authored by and attributed to **Joe Solares Castaneda Jr.**
- **Root Authority:** Root governance and administrative authority belong exclusively to **Joe Solares Castaneda Jr.**
- **Decentralized, Policy-Driven Integrity:** System behavior, access control, and subsystem isolation are governed by explicit policy configurations paired with automated audit logging.
- **No Public User Directory:** The system intentionally avoids a public or user-facing searchable directory; identity lookup is handled strictly through cryptographic credential and policy verification.

---

## 2. Passkey Registry & User Role Model

### 2.1 Centralized Passkey Registry
- Authentication is built around a centralized **FIDO2 / WebAuthn** passkey registry.
- Passkey credentials (`credentialId`) are bound strictly to individual account records and verified against single-use, short-lived challenges and exact origin/RP ID rules.
- Registry inspection and policy mutations are restricted to root authority.

### 2.2 Role Tiers (Flat Regular User Parity)
- **Root Authority (`root`):**
  - **Holder:** Joe Solares Castaneda Jr.
  - **Scope:** Full governance over `/root/*` routes, passkey registry administration, role policies, audit logs, and architectural topology.
- **Regular Users (`user`):**
  - **Accounts:** `joey`, `D`, and all other standard users.
  - **Rule:** `joey` and `D` operate strictly as regular user accounts with standard passkey registration and workspace/media access—there is no elevated "Esteemer" or special role tier for them.
  - **Scope:** Self-scoped access to `/workspace/*` (dashboard, own profile/passkeys, own active sessions) and authorized access to `/media/*`.

---

## 3. Decoupled Subsystems & Hard Boundaries

- **Identity vs. Application Separation:** The passkey registry and role policy engine remain strictly decoupled from application-layer views.
- **Media Subsystems (`ULTRAPLAY` & `Whacker 0.1`):**
  - **ULTRAPLAY** (music player) and **Whacker 0.1** (audio visualizer) operate within the isolated `/media/*` layer.
  - **Hard Exclusion:** Both components strictly exclude any monetary ledger integration, wallet state, or financial transaction logic.
  - **Data Isolation:** Media modules cannot read raw passkey registry records or alter role policies.

---

## 4. Webpage & Route Hierarchy

```text
kenjoe-os/
├── /                                   # System Landing & Attribution Overview
├── /auth/
│   ├── /auth/passkey-signin            # FIDO2 / WebAuthn Login Entry
│   └── /auth/passkey-register          # Standard User Passkey Enrollment
├── /workspace/                         # Regular User Layer (joey, D, standard users)
│   ├── /workspace/dashboard            # Personal OS Desktop / App Launcher
│   ├── /workspace/profile              # Account Settings & Passkey Management
│   └── /workspace/sessions             # Active Device & Login History
├── /media/                             # Decoupled Media Layer (Zero Ledger Integration)
│   ├── /media/ultraplay                # ULTRAPLAY Music Player Interface
│   └── /media/whacker                  # Whacker 0.1 Audio Visualizer
└── /root/                              # Root Authority Layer (Joe Solares Castaneda Jr.)
    ├── /root/registry                  # Centralized Passkey & Policy Registry
    ├── /root/policies                  # Role Rules & Subsystem Boundary Configs
    ├── /root/audit-log                 # Automated System & Auth Audit Trail
    └── /root/architecture              # System Topology & IP Attribution Headers
```

### Route Access & Boundary Summary

| Route Group | Allowed Roles | Core Purpose | Guardrail / Boundary |
| :--- | :--- | :--- | :--- |
| `/` & `/auth/*` | Public / Unauthenticated | Landing, attribution display, and passkey verification | Uniform responses; no user directory enumeration |
| `/workspace/*` | Regular Users (`joey`, `D`, standard) & Root | Personal desktop, own passkeys, and own sessions | Server-enforced self-scoping; ignores client role claims |
| `/media/*` | Regular Users (`joey`, `D`, standard) & Root | Runs `ULTRAPLAY` and `Whacker 0.1` | Zero monetary ledger integration; isolated from registry |
| `/root/*` | Root Authority Only (Joe Solares Castaneda Jr.) | Manages passkey registry, policies, audit log, and topology | Protected by server-side root passkey verification and audit logging |

---

## 5. Repository Structure & Triangulation Companion Files

```text
kenjoe-os/
├── docs/
│   ├── architecture/          # Core OS structure, layers, and boundaries
│   ├── identity-passkeys/     # Root authority, regular user passkey rules, and registry
│   ├── web-hierarchy/         # Sitemap, routes, and UI/portal layout
│   └── testing/
│       └── stress-test-checklist.md
├── triangulation/
│   ├── gemini-notes.md        # This file (Source A baseline)
│   ├── chatgpt-notes.md       # Raw or summarized ChatGPT notes (Source B)
│   └── diff-log.md            # Side-by-side comparison and conflict resolution log
└── modules/
    ├── registry/              # Auth/passkey policy specs
    └── media-boundaries/      # ULTRAPLAY / Whacker 0.1 boundary specs
```

---

## 6. Triangulation Checklist for Comparing Against ChatGPT Notes

When comparing this file (`gemini-notes.md`) against `chatgpt-notes.md` inside `diff-log.md`:
1. Verify attribution to **Joe Solares Castaneda Jr.** and exclusive root authority remain consistent.
2. Confirm `joey` and `D` are recorded strictly as regular users with no legacy special-role drift.
3. Confirm `ULTRAPLAY` and `Whacker 0.1` remain decoupled from any monetary ledger or registry mutation.
4. Map any additional routes or modules from ChatGPT into `/`, `/auth/*`, `/workspace/*`, `/media/*`, or `/root/*` before promoting them to `docs/web-hierarchy/sitemap.md`.