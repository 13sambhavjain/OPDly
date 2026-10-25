# Changelog

All notable changes to this project are recorded here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Version 1 requirements, first design decisions, roadmap and ideas backlog.
- Tech stack decision (D-0006) and architecture overview.
- Contained local development environment in `./env` (D-0007), with setup scripts and a development guide.
- Prototype slice 1: foundation and queue.
  - Backend (Django + Django Ninja) with clinics, the place hierarchy, clinic settings with defaults, staff logins and roles, patients, queues and visits. Every record carries a clinic ID.
  - Public QR form in Hindi and English, with the day's join code, OPD hours, a rate limit, and a patient status page.
  - Staff queue: walk-ins, match suggestions that a nurse confirms, call, skip, missed, back to queue, cancel, start and finish a visit.
  - Waiting-room screen with the day's QR code and the numbers being called.
  - Web app (React, TypeScript, Vite, Tailwind CSS, shadcn/ui, TanStack Query, React Hook Form, Zod) with types generated from the API schema.
  - API tests against PostgreSQL, and a seed command with made-up demo data.
- Clinic permission settings (D-0008): the lowest role allowed to call a patient, start a visit, or open and close QR joining.
- Staff can open or close QR joining by hand for the day; the next day it follows the OPD hours again.
