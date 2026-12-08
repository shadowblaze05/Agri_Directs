# Xendit XenPlatform marketplace: Test Mode

This integration is locked to Xendit Test Mode. It creates seller sub-accounts, creates one GCash Payment Request per seller in a cart, applies the saved commission Split Rule, records payment/split webhooks, and supports simulated seller payouts. Xendit Test Mode uses virtual funds; it does not charge a real wallet or transfer real money.

The admin payment-flow selector also supports **Buyer → Platform** in Test Mode: payment requests are created on the Xendit account associated with the configured API key, without a seller sub-account or split. `XENDIT_MASTER_ACCOUNT_ID` is not required to create this payment request; when configured, it is used to verify the callback account. This confirms only the sandbox payment; automated settlement to sellers is not implemented. See [payment_gateway_client_handoff.md](./payment_gateway_client_handoff.md) for the selector and remaining client work.

## Before setup

1. For **Buyer → Platform**, use an Xendit **Test Mode** secret key that can create Payment Requests. The app rejects keys that do not start with `xnd_development_`.
2. XenPlatform access is needed for seller sub-accounts and related seller payout/split features—not to create a platform Payment Request.
3. `XENDIT_MASTER_ACCOUNT_ID` is used for commission splits and account callbacks, but is not needed to create a platform Payment Request.
4. Do not enter a real GCash wallet number in a sandbox. Use only Xendit's documented Test Mode payout details and scenario values.

Test Mode sub-accounts are immediately returned with status `LIVE`, but that status is not a KYC approval. Test sub-accounts remain Test Mode-only and cannot be promoted to live.
For **Buyer → Seller**, sellers must complete this Test Mode account setup and save their encrypted GCash payout profile before they can create marketplace listings. **Buyer → Platform** does not require seller sub-accounts.

## Configure the app

Set these variables in the private environment file for the app. Do not put secret keys, webhook tokens, or the encryption key in frontend code or commit them:

| Variable | Value |
| --- | --- |
| `XENDIT_SECRET_KEY` | Master account Test Mode secret key (`xnd_development_...`) |
| `XENDIT_MASTER_ACCOUNT_ID` | Optional for Buyer → Platform checkout; used for strict callback verification and required for commission splits/account verification |
| `XENDIT_COUNTRY` | `PH` |
| `XENDIT_CURRENCY` | `PHP` |
| `XENDIT_WEBHOOK_TOKEN` | Callback verification token for payment-request webhooks |
| `XENDIT_SPLIT_WEBHOOK_TOKEN` | Callback verification token for split webhooks |
| `XENDIT_PAYOUT_WEBHOOK_TOKEN` | Callback verification token for payout webhooks |
| `XENDIT_ACCOUNT_WEBHOOK_TOKEN` | Callback verification token for account-verification webhooks |
| `SELLER_PAYOUT_ENCRYPTION_KEY` | A private Fernet key used to encrypt saved payout details |

Generate a Fernet key locally and store it only in the private environment configuration:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Back up this key securely. Losing it makes the saved encrypted payout details unreadable. Do not reuse the example value in `.env.example`.

Apply the current database migrations and initialize the application tables:

```powershell
flask --app app db upgrade
flask --app app init-db
```

For webhooks, set the following URLs in the Xendit Test Mode webhook settings. The app must be reachable over HTTPS; for local testing, use a temporary HTTPS development tunnel:

| Webhook purpose | App URL |
| --- | --- |
| Payment Request status | `https://<your-host>/xendit/webhook` |
| Split Payment status | `https://<your-host>/xendit/split-webhook` |
| Payout status | `https://<your-host>/xendit/payout-webhook` |
| Account verification status | `https://<your-host>/xendit/account-verification-webhook` |

Configure the corresponding callback token in the app environment. Test Mode account creation defaults webhook delivery to the master account. Xendit may not emit account-verification events for Test Mode accounts.

## Test the flow

1. **Create a seller.** Register and verify an Agri-Direct seller account, then open Seller payment onboarding. Submit a shop name and Xendit's sandbox GCash payout test details. The app creates a Test Mode XenPlatform account; no invitation or real payout is sent. The seller can create commodity listings after this setup succeeds.
2. **Set a commission.** As an administrator, open **Marketplace finance** and save a percentage. A Split Rule is created for future checkouts. A 0% commission does not need a Split Rule.
3. **Create a buyer order.** Add a seller's listing to the cart and choose online payment. If the cart contains listings from different sellers, checkout creates a separate payment request for each seller. The requests use GCash (`GCASH`, PHP).
4. **Complete a simulated payment.** Use Xendit's Test Mode checkout/simulation flow. Do not use a real GCash wallet. The payment webhook changes the order once; duplicate notifications do not fulfill it twice.
5. **Check the split.** In Admin > Marketplace finance, verify each payment and split status. The seller's earnings count only after payment success and split completion. The Split Rule sends the commission to the platform account; Xendit processing fees may reduce the seller's actual balance.
6. **Check seller earnings.** Open Seller earnings and compare confirmed earnings with the Xendit Test Mode balance. Cash-out requests are limited by both amounts.
7. **Simulate a payout.** Request a payout using Xendit's documented Test Mode GCash details/scenario values. The payout uses the `WALLET` route and `PH_GCASH` destination. Verify the payout status in Seller earnings and Admin > Marketplace finance.
8. **Test recovery and safety.** Test an expired/failed payment, a failed split, and a duplicate webhook. Do not retry an ambiguous payout submission until it is reconciled; the app holds its amount to avoid duplicate cash-outs.

The seller enters a Philippine GCash mobile number as `09XXXXXXXXX` or `+639XXXXXXXXX`; the server encrypts the number at rest and sends it as the GCash wallet account number and international recipient mobile number. The seller enters payout amounts in PHP with decimals; the server stores cents and sends Xendit's payout API the integer minor-unit amount (for example, PHP 25.50 becomes `2550`). Use Xendit's documented Test Mode scenario values only, never a real GCash wallet.

## Current boundaries

- This integration deliberately refuses Live Mode keys. Do not replace the Test Mode key to go live.
- Test Mode account creation is restricted by Xendit to `CORPORATION` entities in the master account's country. Live onboarding must collect and submit each seller's correct legal entity and KYC information.
- Xendit payment and split status are handled by webhooks. A successful buyer payment with a failed split is not treated as seller earnings and requires reconciliation.
- The commission percentage is snapshotted for each checkout; later admin changes affect only new checkouts.
- Processing fees are not subtracted from the displayed gross-minus-commission earnings estimate. Actual cash-out is capped by the Xendit sub-account balance.
- Payment refunds, chargebacks, live seller-verification gating, and live payment/payout processing are not enabled by this implementation.

## Before considering Live Mode

- Obtain Xendit's approval and activate XenPlatform and the required Philippines payment/payout products on the master account.
- Implement Xendit's live seller onboarding/KYC flow and block seller transactions and payouts until the correct verification status is confirmed. Never treat a Test Mode `LIVE` status as KYC approval.
- Review the legal entity type, identity and GCash-detail collection, payout rail requirements, privacy disclosures, and retention/encryption procedures with Xendit and the relevant compliance owner.
- Confirm GCash live activation, payment-request behavior, split settlement and fee handling, payout coverage, and webhook payloads for the actual master/sub-account setup.
- Add and test refunds, reversals, disputes/chargebacks, failed-split reconciliation, payout reconciliation, and operational alerts.
- Configure production HTTPS webhook URLs and secrets, least-privilege live API keys, production database/backups, monitoring, and an incident/reconciliation runbook.
- Complete a security and accounting review, then perform a controlled end-to-end live test only after explicit approval.

## Official Xendit references

- [XenPlatform overview](https://docs.xendit.co/docs/xenplatform-overview)
- [Test XenPlatform features](https://docs.xendit.co/docs/testing-xenplatform-features)
- [Create sub-accounts (Accounts API v3)](https://docs.xendit.co/apidocs/create-account-v3)
- [Accept payments for sub-accounts](https://docs.xendit.co/docs/accepting-payments-for-sub-accounts)
- [Create a Payment Request](https://docs.xendit.co/apidocs/create-payment-request)
- [Route and split payments](https://docs.xendit.co/docs/split-payments)
- [Split status webhook](https://docs.xendit.co/apidocs/split-payment-status-notification-webhook)
- [GCash](https://docs.xendit.co/docs/gcash)
- [Payouts for sub-accounts](https://docs.xendit.co/docs/payouts-for-sub-accounts)
- [Create a payout](https://docs.xendit.co/apidocs/create-payout-v3)
- [Philippines payout coverage](https://docs.xendit.co/docs/payouts-coverage-philippines)
- [Payout Test Mode scenarios](https://docs.xendit.co/docs/test-scenarios-payouts)
