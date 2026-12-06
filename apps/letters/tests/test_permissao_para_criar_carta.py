"""
Permissão para gerar carta convite -- `letters.create_letter`.

O QUE ESTA SUÍTE EXISTE PARA IMPEDIR
------------------------------------
1. **Que instalar a novidade tranque alguém.** Toda conta que já existia
   nasce de novo, nesta etapa, com a permissão concedida (migration
   `0013_permissao_para_criar_carta`) -- nada muda para ninguém até que
   uma pessoa específica tenha a permissão retirada;
2. **Que conta nova nasça destrancada por esquecimento.** O sinal em
   `apps.letters.requisitos` concede a permissão em QUALQUER caminho de
   criação de `User`, não só no cadastro público;
3. **Que o bloqueio dependa do botão.** Esconder o botão não protege a
   rota: o assistente é trancado no SERVIDOR, pelo mesmo decorador que já
   tranca por e-mail/telefone (`requisitos.exige_requisitos_para_gerar`);
4. **Que o botão suma.** Ele continua na tela, desabilitado, com o aviso
   vermelho ao lado -- mesma regra de sempre, mensagem nova;
5. **Que o superusuário fique sem passe livre aqui.** Diferente de
   e-mail/telefone, uma PERMISSÃO dá passe livre a quem a tem
   implicitamente (superusuário) -- é a diferença de natureza entre as
   duas pendências, e este arquivo prova as duas direções;
6. **Que a permissão não apareça para quem administra.** Ela precisa
   estar no catálogo (`admin_permissions`) e na tela de Permissões de
   cada pessoa, do mesmo jeito que qualquer outra permissão do produto;
7. **Que retirar a permissão tranque mais do que a geração.** Histórico
   e carta já pronta continuam alcançáveis -- a regra protege só a
   GERAÇÃO, igual à de `test_validacao_para_gerar.py`.

Ver `apps/letters/tests/test_validacao_para_gerar.py` para a suíte da
OUTRA pendência (política de e-mail/telefone) -- são regras de natureza
diferente (ver o módulo `apps.letters.requisitos`) e por isso vivem em
arquivos separados.
"""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse

from apps.letters import requisitos
from apps.letters.models import Letter

pytestmark = pytest.mark.django_db

PERM = requisitos.CREATE_LETTER_PERM
FRASE = "Sua conta não está autorizada a gerar carta convite. Fale com o suporte."

NOVA = reverse("letters:new")
PAINEL = reverse("core:dashboard")

VALID_STEP_1 = {
    "guest_name": "Maria Santos da Silva",
    "guest_nationality": "Brasileira",
    "guest_birth_date": "15/08/1990",
    "guest_passport": "FA123456",
}


@pytest.fixture(autouse=True)
def _nacionalidades_de_teste(nacionalidade_factory):
    nacionalidade_factory("Brasileira")
    nacionalidade_factory("Belga")


def permissao():
    return Permission.objects.get(content_type__app_label="letters", codename="create_letter")


def revogar(user):
    """Tira a permissão desta conta -- o que o Backoffice faria."""
    user.user_permissions.remove(permissao())
    return get_user_model().objects.get(pk=user.pk)


# ===========================================================================
# 1. O padrão de fábrica: toda conta nasce liberada
# ===========================================================================


class TestPadraoDeFabrica:
    def test_a_permissao_existe_no_banco(self):
        """Criada explicitamente pela migration -- não depende do `post_migrate`."""
        assert Permission.objects.filter(
            content_type__app_label="letters", codename="create_letter"
        ).exists()

    def test_conta_criada_por_create_user_nasce_com_a_permissao(self, user):
        assert user.has_perm(PERM)

    def test_conta_criada_direto_pelo_model_tambem_nasce_com_a_permissao(self, db):
        """
        O sinal ouve `post_save`, não um caminho específico: cobre tanto
        `objects.create_user(...)` quanto um `User(...)` + `.save()` cru,
        como o Django Admin ou o `createsuperuser` fazem.
        """
        novo = get_user_model()(email="nova@exemplo.be", full_name="Nova Conta")
        novo.set_password("senha-qualquer-123")
        novo.save()

        assert novo.has_perm(PERM)

    def test_sem_configuracao_o_assistente_abre_para_conta_nova(
        self, auth_client, modelos_oficiais_prontos
    ):
        assert auth_client.get(NOVA).status_code == 200


# ===========================================================================
# 2. A regra, sozinha
# ===========================================================================


class TestRegra:
    def test_com_a_permissao_pode_gerar(self, user):
        assert requisitos.requisitos_para_gerar(user).pode_gerar

    def test_sem_a_permissao_nao_pode_gerar(self, user):
        revogar(user)

        pendentes = requisitos.requisitos_para_gerar(user)

        assert not pendentes.pode_gerar
        assert pendentes.sem_permissao
        assert str(pendentes.mensagem) == FRASE

    def test_sem_a_permissao_nao_mente_sobre_email_e_telefone(self, user):
        """A pendência é a permissão -- as outras duas continuam como estavam."""
        revogar(user)

        pendentes = requisitos.requisitos_para_gerar(user)

        assert not pendentes.falta_email
        assert not pendentes.falta_telefone

    def test_devolver_a_permissao_libera_de_novo(self, user):
        revogar(user)
        assert not requisitos.requisitos_para_gerar(user).pode_gerar

        user.user_permissions.add(permissao())
        user = get_user_model().objects.get(pk=user.pk)

        assert requisitos.requisitos_para_gerar(user).pode_gerar

    def test_anonimo_nao_e_assunto_desta_regra(self, client):
        """Quem tranca a porta para quem não entrou é o `login_required`."""
        resposta = client.get(PAINEL)

        assert requisitos.requisitos_para_gerar(resposta.wsgi_request.user).pode_gerar


# ===========================================================================
# 3. A diferença de natureza: superusuário TEM passe livre aqui
# ===========================================================================


class TestSuperusuario:
    def test_superusuario_gera_mesmo_sem_a_permissao_atribuida(self, staff_user):
        """
        `has_perm` devolve True para todo superusuário, com ou sem a
        linha em `user_permissions` -- diferente da política de
        e-mail/telefone, que é regra de dados e vale para todo mundo
        (ver `test_validacao_para_gerar.py::test_a_politica_vale_tambem_para_superusuario`).
        """
        staff_user.is_superuser = True
        staff_user.save(update_fields=["is_superuser"])

        assert requisitos.requisitos_para_gerar(staff_user).pode_gerar

    def test_quem_tem_a_permissao_tambem_gera(self, other_user):
        other_user.user_permissions.add(permissao())
        other_user = get_user_model().objects.get(pk=other_user.pk)

        assert requisitos.requisitos_para_gerar(other_user).pode_gerar


# ===========================================================================
# 4. O bloqueio no servidor -- a URL digitada à mão
# ===========================================================================


class TestServidor:
    def test_get_do_assistente_bloqueado_volta_ao_painel_com_a_frase(self, auth_client, user):
        revogar(user)

        resposta = auth_client.get(NOVA, follow=True)

        assert resposta.redirect_chain[-1][0].endswith(PAINEL)
        assert FRASE in resposta.content.decode()

    def test_post_bloqueado_nao_cria_carta(self, auth_client, user):
        revogar(user)

        resposta = auth_client.post(NOVA, VALID_STEP_1)

        assert resposta.status_code == 302
        assert not Letter.objects.exists()

    def test_etapa_do_assistente_tambem_e_trancada(self, auth_client, user, letter):
        """Revogar a meio da redação tranca também o rascunho em andamento."""
        revogar(user)

        resposta = auth_client.get(reverse("letters:step", args=[letter.uuid, 1]))

        assert resposta.status_code == 302
        assert resposta.url == PAINEL

    def test_o_que_ja_existe_continua_alcancavel(self, auth_client, user, letter):
        """A regra protege a GERAÇÃO -- não tranca histórico nem carta pronta."""
        revogar(user)

        assert auth_client.get(reverse("letters:history")).status_code == 200
        assert auth_client.get(reverse("letters:detail", args=[letter.uuid])).status_code == 200

    def test_devolver_a_permissao_destranca_na_hora(
        self, auth_client, user, modelos_oficiais_prontos
    ):
        revogar(user)
        assert auth_client.get(NOVA).status_code == 302

        user.user_permissions.add(permissao())

        assert auth_client.get(NOVA).status_code == 200


# ===========================================================================
# 5. O botão e o aviso na tela
# ===========================================================================


class TestInterface:
    def test_liberado_o_botao_e_um_link_para_o_assistente(self, auth_client):
        corpo = auth_client.get(PAINEL).content.decode()

        assert f'href="{NOVA}"' in corpo

    def test_bloqueado_o_botao_continua_desabilitado_com_o_aviso(self, auth_client, user):
        revogar(user)

        corpo = auth_client.get(PAINEL).content.decode()

        assert "Começar" in corpo
        assert f'href="{NOVA}"' not in corpo
        assert "<button type=\"button\" class=\"btn btn-primary\" disabled" in corpo
        assert "notice notice-error" in corpo
        assert FRASE in corpo

    def test_bloqueado_nao_oferece_reenvio_nem_confirmacao(self, auth_client, user):
        """
        Não há self-service para uma decisão administrativa -- dentro do
        PRÓPRIO aviso. A faixa da área logada tem um lembrete de e-mail
        à parte (a conta de teste nasce sem e-mail confirmado), por isso
        a verificação é recortada ao bloco `aviso-para-gerar`, e não à
        página inteira.
        """
        revogar(user)

        corpo = auth_client.get(PAINEL).content.decode()
        inicio = corpo.index('id="aviso-para-gerar"')
        aviso = corpo[inicio : corpo.index("</div>", inicio)]

        assert reverse("accounts:email_confirm_resend") not in aviso
        assert reverse("accounts:phone_confirm") not in aviso

    def test_o_historico_bloqueia_do_mesmo_jeito(self, auth_client, user):
        revogar(user)

        corpo = auth_client.get(reverse("letters:history")).content.decode()

        assert f'href="{NOVA}"' not in corpo
        assert FRASE in corpo


# ===========================================================================
# 6. A permissão no catálogo administrável
# ===========================================================================


class TestCatalogo:
    def test_a_permissao_esta_no_catalogo(self):
        from apps.accounts import admin_permissions

        chaves = {p.chave for p in admin_permissions.todas()}

        assert PERM in chaves

    def test_aparece_na_tela_de_permissoes_de_uma_pessoa(self, client, staff_user, user):
        staff_user.user_permissions.add(
            Permission.objects.get(content_type__app_label="accounts", codename="manage_users")
        )
        client.force_login(staff_user)

        corpo = client.get(reverse("backoffice:user_detail", args=[user.pk])).content.decode()

        assert "Criar carta convite" in corpo

    def test_quem_administra_pode_retirar_pela_tela(self, client, staff_user, user):
        staff_user.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="accounts", codename="manage_users"
            ),
            permissao(),
        )
        client.force_login(staff_user)
        assert user.has_perm(PERM)

        client.post(
            reverse("backoffice:user_permissions", args=[user.pk]),
            {"permissoes": []},
        )

        assert not get_user_model().objects.get(pk=user.pk).has_perm(PERM)
