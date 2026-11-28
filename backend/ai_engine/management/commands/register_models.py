from django.conf import settings
from django.core.management.base import BaseCommand

from ai_engine import registry


class Command(BaseCommand):
    help = "Register the trained models found in AI_MODELS_DIR and check that each one loads."

    def handle(self, *args, **options):
        self.stdout.write(f"Models folder: {settings.AI_MODELS_DIR}")
        for kind, mv, created in registry.register_models():
            if mv is None:
                self.stdout.write(self.style.WARNING(f"  {kind}: file not found, skipped"))
                continue
            registry.get_model(kind)  # fails loudly if the file cannot be loaded
            state = "registered" if created else "unchanged"
            self.stdout.write(self.style.SUCCESS(f"  {kind}: {mv.name} ({state}, loads OK)"))
