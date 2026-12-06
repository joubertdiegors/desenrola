from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class LettersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.letters"
    label = "letters"
    verbose_name = _("Cartas")

    def ready(self):
        # Importar conecta o `post_save` que dá a toda conta nova a
        # permissão `letters.create_letter` -- ver
        # `apps.letters.requisitos`. Precisa rodar uma vez, na subida do
        # app, e não depender de outro módulo importar `requisitos` por
        # acaso antes do primeiro cadastro.
        from apps.letters import requisitos  # noqa: F401
