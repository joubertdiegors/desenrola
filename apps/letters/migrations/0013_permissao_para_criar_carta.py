"""
Dá a TODA conta existente a permissão de gerar carta convite.

NÃO HÁ ALTERAÇÃO DE MODELO AQUI
-------------------------------
A permissão em si entrou pelo `AlterModelOptions` da migration anterior
(`letters.0012`). Esta é migration de DADOS -- existe só para distribuir
a permissão.

POR QUE A TODO MUNDO, E NÃO SÓ A QUEM JÁ ADMINISTRA
----------------------------------------------------
Toda outra migration deste formato (`content.0006`, `content.0009`,
`content.0011`, `doctemplates.0016`) entrega a permissão nova a quem já
tem `accounts.manage_users` -- porque são permissões ADMINISTRATIVAS,
que só quem administra deveria ter.

`letters.create_letter` é diferente de propósito: é a permissão de
CLIENTE que sempre existiu de fato, sem nome e sem interruptor -- até
aqui, toda conta gerava carta. Esta etapa só dá um NOME e um
INTERRUPTOR a essa capacidade (ver `apps.letters.requisitos` e a tela
de Permissões de cada pessoa, em `backoffice:user_detail`). Sem esta
migration, instalar a novidade trancaria da noite para o dia toda
conta que já existia -- o oposto do que a etapa pretende.

Conta nova recebe a mesma permissão automaticamente, no instante em que
é criada -- por um sinal conectado em `apps.letters.requisitos` e
registrado em `LettersConfig.ready()`, não por esta migration. É por
isso que ela só precisa rodar uma vez, sobre quem já existia.

POR QUE A PERMISSÃO É CRIADA AQUI
----------------------------------
O Django cria as permissões de um modelo no `post_migrate`, isto é,
DEPOIS de todas as migrations rodarem. Num banco novo ela ainda não
existe quando este código roda, e uma migration que só a procurasse não
acharia nada. Por isso é criada explicitamente, com o mesmo `codename` e
o mesmo `name` que o Django geraria -- quando o `post_migrate` chegar,
vai encontrá-la pronta e não fará nada.
"""

from django.db import migrations

CODENAME = "create_letter"
# Exatamente o que `django.contrib.auth.management.create_permissions`
# gera a partir do `codename` declarado em `Letter.Meta.permissions`.
NOME_DA_PERMISSAO = "Pode criar carta convite"


def conceder_a_quem_ja_tem_conta(apps, schema_editor):
    ContentType = apps.get_model("contenttypes", "ContentType")
    Permission = apps.get_model("auth", "Permission")
    User = apps.get_model("accounts", "User")

    tipo, _criado = ContentType.objects.get_or_create(app_label="letters", model="letter")
    permissao, _criada = Permission.objects.get_or_create(
        content_type=tipo, codename=CODENAME, defaults={"name": NOME_DA_PERMISSAO}
    )

    # Banco novo: o loop simplesmente não encontra ninguém para
    # percorrer -- não há caso especial a tratar.
    for usuario in User.objects.all():
        usuario.user_permissions.add(permissao)


def revogar(apps, schema_editor):
    """Tira a permissão de todo mundo; ela própria continua existindo."""
    Permission = apps.get_model("auth", "Permission")
    for permissao in Permission.objects.filter(
        content_type__app_label="letters", codename=CODENAME
    ):
        permissao.user_set.clear()


class Migration(migrations.Migration):

    dependencies = [
        ("letters", "0012_alter_letter_options"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("accounts", "0004_user_birth_date_user_nationality"),
    ]

    operations = [
        migrations.RunPython(conceder_a_quem_ja_tem_conta, revogar),
    ]
