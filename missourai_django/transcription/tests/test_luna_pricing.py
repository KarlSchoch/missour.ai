from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from transcription.services.pricing import (
    complete_token_event, create_pending_usage_event, resolve_pricing,
)
from transcription.services.pricing_administration import readiness


@override_settings(SUMMARY_MODEL="gpt-6-luna", TAGGING_MODEL="gpt-6-luna")
class LunaPricingTests(TestCase):
    def test_both_tasks_are_ready_and_price_cached_tokens_separately(self):
        user = get_user_model().objects.create_user(username="luna-pricing")
        rows = {row["task_type"]: row for row in readiness()}
        for task in ("summary", "tagging"):
            with self.subTest(task=task):
                self.assertTrue(rows[task]["ready"])
                _, old = resolve_pricing(task, "openai", "gpt-4.1-mini")
                event = create_pending_usage_event(user=user, task_type=task, provider="openai",
                                                   model_name="gpt-6-luna", idempotency_key=f"luna-{task}")
                self.assertEqual(event.multiplier, old.multiplier)
                self.assertEqual(event.model_price.input_rate_per_million, Decimal("0.10"))
                self.assertEqual(event.model_price.cached_input_rate_per_million, Decimal("0.01"))
                self.assertEqual(event.model_price.output_rate_per_million, Decimal("0.50"))
                event = complete_token_event(event, input_tokens=10000, cached_input_tokens=2000, output_tokens=1000)
                self.assertEqual(event.base_cost, Decimal("0.00132"))
                self.assertEqual(event.billed_cost, Decimal("0.00132") * old.multiplier)
