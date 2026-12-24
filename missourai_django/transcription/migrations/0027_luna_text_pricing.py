"""Standard per-million token rates from https://developers.openai.com/api/docs/models/gpt-6-luna."""
from decimal import Decimal

from django.db import migrations
from django.db.models import Q
from django.utils import timezone


def seed_luna(apps, schema_editor):
    db = schema_editor.connection.alias
    prices = apps.get_model("transcription", "ModelPrice").objects.using(db)
    tasks = apps.get_model("transcription", "TaskPricing").objects.using(db)
    now = timezone.now()
    active = Q(effective_from__lte=now) & (Q(effective_to=None) | Q(effective_to__gt=now))
    rates = dict(billing_unit="text_tokens", input_rate_per_million=Decimal("0.10"),
                 cached_input_rate_per_million=Decimal("0.01"), output_rate_per_million=Decimal("0.50"))
    scope = prices.filter(provider="openai", model_name="gpt-6-luna", currency="USD")
    try:
        price = scope.get(active)
    except scope.model.DoesNotExist:
        next_price = scope.filter(effective_from__gt=now).order_by("effective_from").first()
        price = prices.create(provider="openai", model_name="gpt-6-luna", currency="USD",
                              effective_from=now, effective_to=next_price.effective_from if next_price else None,
                              **rates)
    if any(getattr(price, key) != value for key, value in rates.items()):
        raise RuntimeError("Existing GPT-6 Luna pricing differs from the requested rates. Review it before deployment.")

    for task in ("summary", "tagging"):
        target = tasks.filter(task_type=task, model_price=price)
        if target.filter(active).exists():
            continue
        previous = tasks.filter(active, task_type=task, model_price__provider="openai",
                                model_price__model_name="gpt-4.1-mini", model_price__currency="USD").first()
        scheduled = target.filter(effective_from__gt=now).order_by("effective_from").first()
        tasks.create(task_type=task, model_price=price, effective_from=now,
                     effective_to=scheduled.effective_from if scheduled else price.effective_to,
                     multiplier=previous.multiplier if previous else Decimal("4"))


class Migration(migrations.Migration):
    dependencies = [("transcription", "0026_supadata_credit_pricing")]
    # Keep pricing referenced by historical usage, including on a code rollback.
    operations = [migrations.RunPython(seed_luna, migrations.RunPython.noop)]
