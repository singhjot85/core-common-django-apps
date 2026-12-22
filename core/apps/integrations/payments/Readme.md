# Integrations Payments (`core.apps.integrations.payments`)

The optional payments app owns the tenant payment log model and gateway
configuration. `charge_payment()` and `refund_payment()` call the payment
service, which selects the configured backend. Passing `log_key` opts into the
generic log task when the payment log model is installed and registered.

| Model | Swappable key |
| :-- | :-- |
| `PaymentLog` | `INTEGRATIONS_PAYMENTS_PAYMENT_LOG_MODEL` |

`CORE_INTEGRATIONS_PAYMENTS_SETTINGS` supplies `BACKEND` and
`DEFAULT_CURRENCY`. Payment logs are registered as `payments.paymentlog`.
