# SmokerKhata Architecture Guide

## 1. Repository Layout
- `backend/` — Django 5 + DRF modular monolith:
  - `smokerkhata/` — Environment-driven settings (`django-environ`), root URL routing, WSGI/ASGI.
  - `common/` — Shared base models (`UUIDModel`, `TimeStampedModel`), `ShopContextMixin` (tenant isolation & read-only subscription guard), `AdminIPAllowlistMiddleware`, and centralized `api_exception_handler`.
  - Domain apps (`accounts`, `shops`, `inventory`, `ledgers`, `billing`, `cashbook`, `sync`, `audit`, `reports`, `subscriptions`, `health`): each separates `models.py`, `serializers.py`, `services.py` (business logic), `views.py` (HTTP transport), and `urls.py`.
  - `tests/` — Centralized `pytest` suite (`137` tests).
- `frontend/src/` — React 19 + TypeScript + Tailwind + Dexie.js offline-first PWA:
  - `config/env.ts` — Typed `import.meta.env` configuration.
  - `db/index.ts` — Dexie IndexedDB schema (`items`, `customers`, `bills`, `outbox`, `meta` for persistent `device_id`).
  - `services/` — `apiClient.ts` (`apiFetch`, `apiRequest`, `ApiError`, automatic `X-Device-ID` & bearer injection) and domain modules (`auth.ts`, `devices.ts`).
  - `store/AppStoreContext.tsx` — Global state store (`deviceId`, `shopId`, `isOnline`, toast notifications).
  - `shared/components/` — Reusable UI primitives (`ErrorBoundary`, `ConfirmDialog`).
  - `features/` — Domain types & pure business logic separated from page components (e.g. `features/pos/cartMath.ts`, `features/pos/types.ts`).
  - `pages/` & `components/` — Route screens and app shell.

## 2. Error Handling & API Conventions
- **Backend:** `REST_FRAMEWORK['EXCEPTION_HANDLER'] = 'common.exceptions.api_exception_handler'` logs unexpected exceptions and normalizes JSON error envelopes (`{ error, detail?, code? }`).
- **Frontend:** `apiRequest<T>` throws typed `ApiError(message, status, code, data)`, and `ErrorBoundary` catches unhandled React render errors.
