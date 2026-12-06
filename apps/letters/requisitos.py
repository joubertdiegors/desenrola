"""
Quem pode gerar uma Carta Convite -- a pergunta, num lugar só.

A REGRA
-------
O Backoffice (Wizzard › Validação para gerar carta convite) escolhe uma
de três políticas, gravadas em `letters.LetterPolicy`:

  NENHUMA            qualquer conta gera -- o comportamento de sempre;
  EMAIL              é preciso ter o e-mail confirmado;
  EMAIL_E_TELEFONE   é preciso ter e-mail e telefone confirmados.

O padrão é `NENHUMA`: ligar a barreira é uma decisão explícita de quem
administra, e até lá nada muda para ninguém.

UM LUGAR SÓ, TRÊS CONSUMIDORES
------------------------------
A mesma resposta serve ao servidor (`exige_requisitos_para_gerar`, que
tranca as rotas do assistente), à interface (a etiqueta de template
`{% requisitos_de_geracao %}`, que desabilita o botão e mostra o aviso) e
aos testes. Repetir `if user.email_confirmado` por view e por template
seria a mesma regra em cinco lugares, envelhecendo em cinco direções.

O QUE ESTA REGRA NÃO FAZ
------------------------
Não impede entrar, ver o painel, abrir o histórico nem baixar uma carta
já gerada: o que ela protege é a GERAÇÃO. E não olha `bool(user.phone)`
em lugar nenhum -- telefone preenchido não é telefone confirmado (ver
`accounts.confirmacao_de_telefone`).

SUPERUSUÁRIO NÃO TEM PASSE LIVRE -- NESTAS DUAS REGRAS
-------------------------------------------------------
A política vale para toda conta que gera carta, inclusive a de quem
administra: é uma regra de negócio sobre os dados da própria conta, e não
uma permissão. Um administrador destrancado veria o assistente funcionar
enquanto todo o resto do mundo está bloqueado -- e concluiria que a
barreira não está valendo. O Backoffice continua intocado: quem
administra muda a política na tela de sempre, com a permissão de sempre.

UMA TERCEIRA PENDÊNCIA, DE OUTRA NATUREZA: A PERMISSÃO
-------------------------------------------------------
Além de e-mail e telefone, `requisitos_para_gerar` também confere
`letters.create_letter` -- e esta, sim, É uma permissão, concedida por
quem administra à CONTA ESPECÍFICA de uma pessoa (tela de Permissões em
`backoffice:user_detail`), não uma regra sobre o que a conta confirmou.

A diferença aparece no superusuário: ele tem TODA permissão por como o
Django resolve `has_perm`, então esta pendência nunca o bloqueia -- ao
contrário de e-mail/telefone, que valem até para quem administra. Isso é
intencional, não uma inconsistência: revogar `create_letter` é uma
decisão sobre UMA conta (ex.: suspeita de abuso), nunca sobre o produto
inteiro, e quem tem a permissão de administrar esta própria tela não
precisaria se autoproteger de uma decisão que ela mesma toma.

Toda conta NASCE com `create_letter` -- é o comportamento de sempre, e
só uma decisão administrativa explícita o revoga depois (ver o sinal
logo abaixo e `apps.letters.migrations.0013_permissao_para_criar_carta`,
que entregou a mesma permissão a quem já tinha conta quando a etapa
entrou no ar).
"""

from dataclasses import dataclass
from functools import wraps

from django.contrib import messages
from django.contrib.auth.models import Permission
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.shortcuts import redirect
from django.utils.translation import gettext_lazy as _

from apps.letters import lifecycle
from apps.letters.models import LetterPolicy

# O destino de quem esbarra na barreira: a tela que tem o botão, o aviso
# e o caminho para confirmar.
DESTINO_DO_BLOQUEIO = "core:dashboard"

# A permissão de CLIENTE que este módulo também confere -- ver "UMA
# TERCEIRA PENDÊNCIA" acima. Uma constante, e não a string solta em cada
# consumidor, pelo mesmo motivo de `lifecycle.SUPERVISION_PERM`.
CREATE_LETTER_PERM = "letters.create_letter"

# A permissão que abre `letters:new_manual` -- a tela onde quem opera a
# conta digita TAMBÉM os dados de quem convida, em vez de usar os do
# próprio perfil (ver `Letter.manual_host`). Ao contrário de
# `CREATE_LETTER_PERM`, ninguém nasce com ela: é uma capacidade NOVA,
# sem comportamento anterior a preservar, então o padrão de fábrica é
# não ter -- quem administra concede, pessoa por pessoa, na mesma tela
# de Permissões de sempre.
CREATE_LETTER_FOR_OTHERS_PERM = "letters.create_letter_for_others"


@receiver(post_save, sender="accounts.User", dispatch_uid="letters-permissao-padrao-de-geracao")
def _conceder_permissao_padrao_a_conta_nova(sender, instance, created, **kwargs):
    """
    Toda conta nasce podendo gerar carta -- o comportamento de sempre.

    Ouve a CRIAÇÃO de qualquer `User`, por qualquer caminho (cadastro
    público, Django Admin, `createsuperuser`, comando de gerência):
    é a única forma de não repetir esta concessão em cada um desses
    lugares, e de nenhum lugar novo nascer destrancado por esquecimento.

    Fica em `apps.letters`, e não em `apps.accounts`, porque é este app
    que possui a pergunta "quem pode gerar carta" -- `accounts` não
    precisa saber que esta permissão existe. Registrado em
    `LettersConfig.ready()`.

    Silencioso se a permissão ainda não existir no banco (ambiente muito
    novo, entre criar o primeiro `User` e o `post_migrate` que cria as
    permissões do Django): a conta nasce sem ela, e ganha na primeira
    alteração de permissões que passar por ela -- nunca é um erro que
    derruba o cadastro.

    PULA O SUPERUSUÁRIO, DE PROPÓSITO
    ----------------------------------
    `has_perm` já devolve `True` para ele em qualquer permissão, sem
    consultar `user_permissions` -- conceder esta aqui não mudaria nada
    de verdade, só deixaria uma linha supérflua na tabela. E quebraria a
    suposição de outros cantos do projeto de que `createsuperuser` sai
    sem NENHUMA permissão explícita atribuída (ver
    `apps.core.tests.test_atalho_do_backoffice`).
    """
    if not created or instance.is_superuser:
        return
    permissao = Permission.objects.filter(
        content_type__app_label="letters", codename="create_letter"
    ).first()
    if permissao is not None:
        instance.user_permissions.add(permissao)


@dataclass(frozen=True)
class Requisitos:
    """
    O que falta para ESTA conta gerar uma carta, segundo a política
    vigente -- e, agora, segundo a permissão da conta. Objeto pequeno de
    propósito: template não faz conta.
    """

    politica: str
    falta_email: bool
    falta_telefone: bool
    sem_permissao: bool = False

    @property
    def pode_gerar(self):
        return not (self.falta_email or self.falta_telefone or self.sem_permissao)

    @property
    def mensagem(self):
        """
        A frase em vermelho, dizendo exatamente o que falta -- vazia
        quando não falta nada.

        `sem_permissao` vem PRIMEIRO: é a única pendência sem botão de
        resolver (não há "reenviar" nem "confirmar" para uma decisão
        administrativa) e, ao contrário das outras duas, não se combina
        com elas na prática -- quem administra usa uma barreira ou outra,
        não as duas ao mesmo tempo sobre a mesma conta.
        """
        if self.sem_permissao:
            return _(
                "Sua conta não está autorizada a gerar carta convite. "
                "Fale com o suporte."
            )
        if self.falta_email and self.falta_telefone:
            return _("Confirme seu e-mail e seu telefone para gerar a carta convite.")
        if self.falta_email:
            return _("Confirme seu e-mail para gerar a carta convite.")
        if self.falta_telefone:
            return _("Confirme seu telefone para gerar a carta convite.")
        return ""

    @property
    def exige_telefone(self):
        """A política em vigor pede telefone? (a tela decide o que oferecer)"""
        return self.politica == LetterPolicy.GenerationRequirement.EMAIL_E_TELEFONE


LIBERADO = Requisitos(
    politica=LetterPolicy.GenerationRequirement.NENHUMA,
    falta_email=False,
    falta_telefone=False,
    sem_permissao=False,
)


def requisitos_para_gerar(user):
    """
    Os requisitos pendentes de `user`, já cruzados com a política e com
    a permissão `letters.create_letter` (ver "UMA TERCEIRA PENDÊNCIA" no
    topo do módulo).

    Visitante anônimo recebe `LIBERADO`: quem tranca o assistente para
    quem não entrou é o `login_required` de sempre, e não esta regra --
    dois guardas para a mesma porta se contradizem um dia.
    """
    if user is None or not user.is_authenticated:
        return LIBERADO

    politica = lifecycle.policy().generation_requirement
    exige_email = politica in (
        LetterPolicy.GenerationRequirement.EMAIL,
        LetterPolicy.GenerationRequirement.EMAIL_E_TELEFONE,
    )
    exige_telefone = politica == LetterPolicy.GenerationRequirement.EMAIL_E_TELEFONE

    return Requisitos(
        politica=politica,
        falta_email=exige_email and not user.email_confirmado,
        falta_telefone=exige_telefone and not user.telefone_confirmado,
        sem_permissao=not user.has_perm(CREATE_LETTER_PERM),
    )


def exige_requisitos_para_gerar(view):
    """
    Tranca uma rota do assistente no SERVIDOR.

    Esconder o botão não protege nada -- a URL continua sendo digitável,
    e é por ela que alguém tentaria. Sem os requisitos, a pessoa volta ao
    painel com a mesma frase que o aviso mostra: o bloqueio explica-se
    sozinho, em vez de parecer um erro.

    Fica DEPOIS de `login_required` na pilha de decoradores, para que
    quem não entrou veja a tela de login, e não uma mensagem sobre
    confirmar e-mail.
    """

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        pendentes = requisitos_para_gerar(request.user)
        if not pendentes.pode_gerar:
            messages.error(request, pendentes.mensagem)
            return redirect(DESTINO_DO_BLOQUEIO)
        return view(request, *args, **kwargs)

    return wrapper
