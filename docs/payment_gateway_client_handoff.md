# Payment gateway: client handoff checklist

## What is implemented now

- The Admin > Online payment monitoring page has a separate flow selector for **Buyer → Seller** and **Buyer → Platform**. It affects new checkouts; existing orders retain their recorded flow.
- `PAYMENT_PROVIDER_MODE=xendit` is the default. In this application, that setting uses Xendit **Test Mode only**:
  - **Buyer → Seller:** creates a payment request against each seller's XenPlatform sub-account and applies the configured commission split.
  - **Buyer → Platform:** creates each payment request on the Xendit account associated with the configured Test Mode API key, without a seller sub-account or split. `XENDIT_MASTER_ACCOUNT_ID` is optional for this checkout; when supplied, it is used to verify the callback account. Automatic seller settlement is not implemented.
- `PAYMENT_PROVIDER_MODE=demo` remains an optional local simulation for development/testing. It does not call Xendit. Demo order and payout rows are clearly marked in the app.
- Xendit Test Mode uses virtual test transactions, not real money. A platform Test Mode payment is not a real escrow or proof that production approval/custody/settlement is in place.
- Demo mode is rejected in production configuration. Do not enable it for a live deployment.

## Run a panel demonstration

1. Keep `PAYMENT_PROVIDER_MODE=xendit` and configure the Xendit Test Mode secret key in the private environment file. Do not commit the environment file. The service rejects Live Mode keys. `XENDIT_MASTER_ACCOUNT_ID` is optional for **Buyer → Platform** checkout, but is used for commission splits and strict callback/account verification.
2. Sign in as an administrator and open **Admin > Online payment monitoring**.
3. Turn on online payments, select **Buyer → Seller** or **Buyer → Platform**, and save. Only one route is active for new online checkouts at a time.
4. For **Buyer → Seller**, finish seller XenPlatform Test Mode onboarding and create a listing. For **Buyer → Platform**, sellers can list without XenPlatform sub-accounts; the account associated with the API key must be able to create Test Mode payment requests.
5. Sign in as a buyer and continue to the Xendit-hosted Test Mode checkout. Use only provider-documented sandbox values.
6. To demonstrate the other flow, return to the admin page, select the other route, save, and create another buyer order.
7. Check the buyer order and Admin > Marketplace finance. A successful platform payment is marked as a platform-account payment with seller settlement pending; it does not credit seller earnings or issue a payout.

These sandbox payments use Xendit, but they do not move real money. If Xendit rejects a Test Mode request because the account or product is unavailable, the route cannot be demonstrated through Xendit until the account administrator/provider resolves that access.

## Client decisions and setup still required

Fill in and approve these items before production or real buyer-to-platform processing:

| Item | Client/provider to complete |
| --- | --- |
| Payment provider and products | `[CLIENT: confirm provider, country, currency, and enabled payment methods]` |
| Account approval | `[CLIENT: obtain written provider approval for the platform business model and required products]` |
| Platform merchant account | `[CLIENT: provide the approved production business/account ID and legal entity details]` |
| Seller onboarding | `[CLIENT: define seller KYC, sub-account type, required documents, verification status, and seller eligibility rules]` |
| Funds flow | `[CLIENT + provider + legal/accounting: approve whether buyer funds go directly to sellers or to the platform; define permitted custody and settlement]` |
| Seller settlement | `[CLIENT: specify payout timing, rails, limits, fees, failed payout handling, and reconciliation owner]` |
| Commission | `[CLIENT: approve commission rate, calculation basis, taxes, fee allocation, and refund treatment]` |
| Refunds and disputes | `[CLIENT: approve refund, reversal, chargeback, cancellation, and dispute policies and responsible team]` |
| Webhook configuration | `[CLIENT: configure production HTTPS callback URLs and private callback tokens after endpoints and provider products are approved]` |
| Support and operations | `[CLIENT: provide customer support contact, escalation process, reconciliation schedule, alerts, and incident owner]` |
| Privacy and retention | `[CLIENT: approve data disclosures, retention periods, access controls, and handling of identity/payout information]` |
| Production acceptance | `[CLIENT: complete security/accounting review and signed end-to-end live test plan]` |

Never put provider secret keys, webhook tokens, or encryption keys in frontend code, this document, source control, or support screenshots. Configure secrets through the deployment's private secret store.

## Engineering work before live launch

- Obtain provider approval and production credentials. The current Xendit service deliberately rejects Live Mode keys; do not bypass that guard.
- Obtain approval for the platform business model and the products needed for production collection. The current platform route is Test Mode-only; do not turn it into a live collection route without provider approval, legal review, and accounting design.
- Implement provider-approved seller settlement for platform-collected orders, including ledger entries, reconciliation, refund/reversal handling, and operational controls.
- Implement and verify seller live onboarding/KYC gating. A Test Mode account marked `LIVE` is not a real KYC approval.
- Configure and verify production webhook signatures/tokens, idempotency, retry behavior, and monitoring.
- Implement refunds, disputes/chargebacks, failed-settlement recovery, payout reconciliation, and operator alerts.
- Review balances, ledgers, split/commission behavior, fees, tax reporting, and seller statements with the client/accounting owner.
- Test unauthorized users, duplicate callbacks, altered amounts/currency, cancelled/expired payments, partial multi-seller checkouts, and payout failure scenarios.
- Complete a security and privacy review, production backup/restore test, and controlled live acceptance test after written approval.

## Current Xendit configuration reference

For seller sub-account setup, callbacks, commission splits, and sandbox payouts, see [xendit-test-mode-marketplace.md](./xendit-test-mode-marketplace.md). The platform route uses the configured Xendit master account in Test Mode and does not split or settle to sellers. Neither route establishes production approval or live readiness.
