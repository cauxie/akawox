# AkawoX — secure digital ajo group savings

Organizers create weekly/monthly contribution groups; contributors join with an
invite code, contribute (Paystack online, or cash/transfer confirmed by the
organizer), request withdrawals against the real group wallet balance, and
every confirmed movement is visible to the group.

## Run locally
    pip install -r requirements.txt
    python manage.py migrate
    DEBUG=1 python manage.py runserver

## Deploy (Render)
Push to GitHub; Render uses render.yaml (build runs collectstatic + migrate).
Set env vars in Render:
- SECRET_KEY (generated)
- PAYSTACK_SECRET_KEY / PAYSTACK_PUBLIC_KEY — from your Paystack dashboard.
  Without them online payment is honestly disabled and cash/transfer
  confirmation still works. Never put the secret key in code.
- DATABASE_URL — add a Render PostgreSQL for production; without it SQLite
  is used and data resets on redeploy.
Paystack webhook URL: https://akawo-x.onrender.com/webhook/paystack/
Callback is handled at /payment/callback/ (server-verified, idempotent).

## Notes
Approved withdrawals are recorded in-app; the organizer sends the bank
transfer to the member's bank details saved in Settings. Automatic Paystack
transfers are not enabled.

## v2 design (2026-12-29)
inDrive-style flat redesign: near-black surfaces, lime CTAs, indigo selected states, side-menu drawer, bottom-sheet hero, category tiles, cartoon SVG savings illustrations (static/img/). Logic and Paystack sandbox unchanged.

## v3 role fix (2026-12-29)
Fixes live 500 `core.views has no attribute select_role_view` (old core/urls.py
mixed with new views). Added select_role_view + role/ route (name select_role)
+ templates/select_role.html. Signup role choice (organizer/contributor),
role change page, and join-by-invite-code are test-covered (13/13).
Phone overwrite (exact): core/views.py, core/urls.py, templates/select_role.html
(new file), core/tests.py (optional). Both views.py AND urls.py must be the v3
versions together — do not mix old/new.
