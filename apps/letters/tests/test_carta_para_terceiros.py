"""
Criar carta para terceiros -- preenchimento manual do anfitrião.

O QUE ESTA SUÍTE EXISTE PARA IMPEDIR
------------------------------------
1. **Que qualquer conta alcance a tela.** `letters.create_letter_for_others`
   não é concedida a ninguém por padrão -- ao contrário de
   `letters.create_letter`, não há comportamento anterior a preservar.
2. **Que a Etapa 3 vaze o perfil de quem opera a conta.** Numa carta
   `manual_host` a tela pergunta os dados de quem convida; não mostra,
   nem usa, nome/endereço/telefone/nascimento/nacionalidade/documento
   de `request.user`.
3. **Que o perfil incompleto do OPERADOR bloqueie uma carta de
   terceiros.** A regra que existe para a carta comum
   (`missing_host_profile_fields`) não faz sentido aqui -- quem opera a
   conta não precisa ter perfil completo nenhum.
4. **Que revogar a permissão não trave um rascunho em andamento.** Cada
   etapa reconfere, do mesmo jeito que `letters.create_letter` já fazia.
5. **Que o documento final mostre os dados errados.** O snapshot, o
   contexto do PDF e a revisão (Etapa 6) usam o que foi DIGITADO -- nunca
   o perfil de quem operou a tela.
6. **Que a carta comum mude de comportamento.** Uma carta sem
   `manual_host` continua exatamente como antes: perfil read-only,
   `host_confirm`, bloqueio por perfil incompleto.

Ver `apps/letters/tests/test_validacao_para_gerar.py` (política de
e-mail/telefone) e `test_permissao_para_criar_carta.py`
(`letters.create_letter`) para as outras duas pendências do mesmo
módulo `apps.letters.requisitos` -- cada uma com a sua suíte, pelo
mesmo motivo que elas já têm.
"""

import datetime

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse

from apps.letters import requisitos, services
from apps.letters.models import Letter

pytestmark = pytest.mark.django_db

PERM = requisitos.CREATE_LETTER_FOR_OTHERS_PERM

NOVA = reverse("letters:new")
NOVA_TERCEIROS = reverse("letters:new_manual")
PAINEL = reverse("core:dashboard")

VALID_GUEST_STEP = {
    "guest_name": "Maria Santos da Silva",
    "guest_nationality": "Brasileira",
    "guest_birth_date": "15/08/1990",
    "guest_passport": "FA123456",
}

VALID_HOST_MANUAL = {
    "host_full_name": "Jean Dupont",
    "host_nationality": "Belga",
    "host_birth_date": "10/05/1975",
    "host_document_number": "590123456789",
    "host_address": "Rue des Exemple 25",
    "host_city": "Bruxelas",
    "host_phone": "+32 470 11 22 33",
    "host_email": "jean.dupont@exemplo.be",
}


@pytest.fixture(autouse=True)
def _nacionalidades_de_teste(nacionalidade_factory):
    nacionalidade_factory("Brasileira")
    nacionalidade_factory("Belga")


def permissao():
    return Permission.objects.get(
        content_type__app_label="letters", codename="create_letter_for_others"
    )


def autorizar(user):
    user.user_permissions.add(permissao())
    return get_user_model().objects.get(pk=user.pk)


def desautorizar(user):
    user.user_permissions.remove(permissao())
    return get_user_model().objects.get(pk=user.pk)


def avancar_etapas_1_e_2(carta):
    """
    Grava 1 (convidado) e 2 (viagem) como já válidos -- o que falta para
    a Etapa 3 ficar ALCANÇÁVEL (ver `services.blocking_step_before`, que
    `wizard_step` consulta em toda requisição, GET ou POST). Sem isto,
    pedir a Etapa 3 direto numa carta recém-criada volta para a 1.
    """
    services.save_step_data(
        carta,
        1,
        {
            "guest_name": "Maria Santos da Silva",
            "guest_nationality": "Brasileira",
            "guest_birth_date": datetime.date(1990, 8, 15),
            "guest_passport": "FA123456",
        },
    )
    services.save_step_data(
        carta,
        2,
        {
            "stay_arrival": datetime.date(2027, 1, 10),
            "stay_departure": datetime.date(2027, 1, 20),
        },
    )
    return carta


@pytest.fixture
def carta_na_etapa_3(user, modelos_oficiais_prontos):
    """
    Uma carta `manual_host`, já autorizada e com as etapas 1-2 válidas:
    a Etapa 3 está alcançável e é ela que a maioria dos testes quer
    examinar.
    """
    autorizar(user)
    carta = services.start_manual_draft(user, "fr")
    avancar_etapas_1_e_2(carta)
    return carta


# ===========================================================================
# 1. Padrão de fábrica: ninguém tem a permissão
# ===========================================================================


class TestPadraoDeFabrica:
    def test_conta_nova_nao_tem_a_permissao(self, user):
        assert not user.has_perm(PERM)

    def test_staff_comum_tambem_nao_tem(self, staff_user):
        assert not staff_user.has_perm(PERM)

    def test_a_permissao_esta_no_catalogo(self):
        from apps.accounts import admin_permissions

        chaves = {p.chave for p in admin_permissions.todas()}

        assert PERM in chaves


# ===========================================================================
# 2. A porta da tela
# ===========================================================================


class TestAcesso:
    def test_anonimo_vai_para_o_login(self, client):
        resposta = client.get(NOVA_TERCEIROS)

        assert resposta.status_code == 302
        assert reverse("accounts:login") in resposta.url

    def test_usuario_sem_a_permissao_e_recusado(self, auth_client):
        assert auth_client.get(NOVA_TERCEIROS).status_code == 403

    def test_post_sem_a_permissao_nao_cria_carta(self, auth_client):
        resposta = auth_client.post(NOVA_TERCEIROS, VALID_GUEST_STEP)

        assert resposta.status_code == 403
        assert not Letter.objects.filter(manual_host=True).exists()

    def test_usuario_com_a_permissao_alcanca_a_tela(
        self, auth_client, user, modelos_oficiais_prontos
    ):
        autorizar(user)

        assert auth_client.get(NOVA_TERCEIROS).status_code == 200

    def test_sem_letters_create_letter_continua_bloqueado(self, auth_client, user):
        """
        `create_letter_for_others` não substitui `create_letter` -- as
        duas pendências de `requisitos` continuam valendo.
        """
        autorizar(user)
        user.user_permissions.remove(
            Permission.objects.get(content_type__app_label="letters", codename="create_letter")
        )

        resposta = auth_client.get(NOVA_TERCEIROS, follow=True)

        assert resposta.redirect_chain[-1][0].endswith(PAINEL)

    def test_o_cartao_so_aparece_no_painel_com_a_permissao(self, auth_client, user):
        assert "Criar carta para terceiros" not in auth_client.get(PAINEL).content.decode()

        autorizar(user)

        corpo = auth_client.get(PAINEL).content.decode()
        assert "Criar carta para terceiros" in corpo
        assert f'href="{NOVA_TERCEIROS}"' in corpo


# ===========================================================================
# 3. A carta nasce `manual_host`
# ===========================================================================


class TestNascimentoDaCarta:
    def test_a_carta_criada_aqui_e_manual_host(
        self, auth_client, user, modelos_oficiais_prontos
    ):
        autorizar(user)

        auth_client.post(NOVA_TERCEIROS, VALID_GUEST_STEP)

        carta = Letter.objects.get(user=user)
        assert carta.manual_host is True

    def test_a_carta_do_fluxo_comum_nao_e_manual_host(
        self, auth_client, user, modelos_oficiais_prontos
    ):
        auth_client.post(NOVA, VALID_GUEST_STEP)

        carta = Letter.objects.get(user=user)
        assert carta.manual_host is False


# ===========================================================================
# 4. Etapa 3: campos editáveis, nunca o perfil de quem opera
# ===========================================================================


class TestEtapaDoAnfitriao:
    def test_mostra_os_campos_em_vez_do_perfil(self, auth_client, carta_na_etapa_3):
        corpo = auth_client.get(
            reverse("letters:step", args=[carta_na_etapa_3.uuid, 3])
        ).content.decode()

        assert 'name="host_full_name"' in corpo
        assert 'name="host_nationality"' in corpo
        assert 'name="host_birth_date"' in corpo
        assert 'name="host_document_number"' in corpo
        assert 'name="host_address"' in corpo
        assert 'name="host_city"' in corpo
        assert 'name="host_phone"' in corpo
        assert 'name="host_email"' in corpo

    def test_nao_mostra_os_dados_do_perfil_de_quem_opera(
        self, auth_client, user, carta_na_etapa_3
    ):
        corpo = auth_client.get(
            reverse("letters:step", args=[carta_na_etapa_3.uuid, 3])
        ).content.decode()

        assert user.full_name not in corpo
        assert user.document_number not in corpo
        assert "Confirmo que estes são os meus dados" not in corpo
        assert "Editar meus dados" not in corpo

    def test_o_titulo_da_etapa_e_outro(self, auth_client, carta_na_etapa_3):
        corpo = auth_client.get(
            reverse("letters:step", args=[carta_na_etapa_3.uuid, 3])
        ).content.decode()

        assert "Dados de quem convida" in corpo
        assert "não usa os dados da sua conta" in corpo

    def test_post_valido_grava_e_avanca(self, auth_client, carta_na_etapa_3):
        resposta = auth_client.post(
            reverse("letters:step", args=[carta_na_etapa_3.uuid, 3]), VALID_HOST_MANUAL
        )

        carta_na_etapa_3.refresh_from_db()
        assert resposta.status_code == 302
        assert carta_na_etapa_3.data["host_full_name"] == "Jean Dupont"
        assert carta_na_etapa_3.data["host_nationality"] == "Belga"
        assert carta_na_etapa_3.data["host_city"] == "Bruxelas"

    def test_campo_obrigatorio_faltando_nao_avanca(self, auth_client, carta_na_etapa_3):
        incompleto = {**VALID_HOST_MANUAL, "host_email": ""}

        resposta = auth_client.post(
            reverse("letters:step", args=[carta_na_etapa_3.uuid, 3]), incompleto
        )

        assert resposta.status_code == 200
        carta_na_etapa_3.refresh_from_db()
        assert "host_email" not in carta_na_etapa_3.data

    def test_perfil_incompleto_de_quem_opera_nao_bloqueia(
        self, auth_client, user, carta_na_etapa_3
    ):
        """
        O ponto central: a Etapa 3 manual não pergunta NADA sobre
        `request.user`, então um perfil vazio dele não é motivo de
        bloqueio aqui -- ao contrário da carta comum.
        """
        user.full_name = ""
        user.document_number = ""
        user.city = ""
        user.save(update_fields=["full_name", "document_number", "city"])

        resposta = auth_client.post(
            reverse("letters:step", args=[carta_na_etapa_3.uuid, 3]), VALID_HOST_MANUAL
        )

        assert resposta.status_code == 302
        corpo_seguinte = auth_client.get(resposta.url).content.decode()
        assert "perfil-incompleto" not in corpo_seguinte


# ===========================================================================
# 5. Revogar a permissão no meio do caminho
# ===========================================================================


class TestRevogacaoNoMeioDoCaminho:
    def test_qualquer_etapa_tranca_se_a_permissao_sai(
        self, auth_client, user, carta_na_etapa_3
    ):
        url_etapa_3 = reverse("letters:step", args=[carta_na_etapa_3.uuid, 3])
        assert auth_client.get(url_etapa_3).status_code == 200

        desautorizar(user)

        assert auth_client.get(url_etapa_3).status_code == 403

    def test_carta_comum_nunca_precisou_desta_permissao(self, auth_client, user, letter):
        """`letter` (conftest) é uma carta comum -- `manual_host=False`."""
        assert not letter.manual_host
        assert not user.has_perm(PERM)

        resposta = auth_client.get(reverse("letters:step", args=[letter.uuid, 1]))

        assert resposta.status_code == 200


# ===========================================================================
# 6. O documento final usa o que foi digitado
# ===========================================================================


class TestFinalizacao:
    def _finalizar(self, client, carta):
        client.post(reverse("letters:step", args=[carta.uuid, 3]), VALID_HOST_MANUAL)
        client.post(
            reverse("letters:step", args=[carta.uuid, 4]),
            {"notice_informal": "on", "notice_prise_en_charge": "on"},
        )
        client.post(reverse("letters:step", args=[carta.uuid, 5]), {"language": "fr"})
        return client.post(reverse("letters:step", args=[carta.uuid, 6]), {})

    def test_o_snapshot_usa_os_dados_digitados(self, auth_client, carta_na_etapa_3):
        self._finalizar(auth_client, carta_na_etapa_3)

        carta_na_etapa_3.refresh_from_db()
        # GENERATED, e nao COMPLETED: `services.generate_pdf` reescreve o
        # status apos produzir o arquivo com sucesso -- ver
        # `test_ciclo_de_vida_nas_telas.py` para a cobertura geral disso.
        assert carta_na_etapa_3.status == Letter.Status.GENERATED
        assert carta_na_etapa_3.snapshot["host"]["full_name"] == "Jean Dupont"
        assert carta_na_etapa_3.snapshot["host"]["city"] == "Bruxelas"
        assert carta_na_etapa_3.snapshot["host"]["email"] == "jean.dupont@exemplo.be"
        assert carta_na_etapa_3.snapshot["nationalities"]["host_nationality"]

    def test_o_contexto_do_documento_nao_usa_o_email_de_quem_operou(
        self, auth_client, user, carta_na_etapa_3
    ):
        self._finalizar(auth_client, carta_na_etapa_3)

        carta_na_etapa_3.refresh_from_db()
        contexto = services.build_document_context(carta_na_etapa_3)
        assert contexto["anfitriao.email"] == "jean.dupont@exemplo.be"
        assert contexto["anfitriao.nome"] == "Jean Dupont"
        assert contexto["anfitriao.cidade"] == "Bruxelas"
        assert user.email not in contexto["anfitriao.email"]

    def test_a_revisao_mostra_os_dados_digitados(self, auth_client, carta_na_etapa_3):
        auth_client.post(
            reverse("letters:step", args=[carta_na_etapa_3.uuid, 3]), VALID_HOST_MANUAL
        )
        auth_client.post(
            reverse("letters:step", args=[carta_na_etapa_3.uuid, 4]),
            {"notice_informal": "on", "notice_prise_en_charge": "on"},
        )
        auth_client.post(
            reverse("letters:step", args=[carta_na_etapa_3.uuid, 5]), {"language": "fr"}
        )

        corpo = auth_client.get(
            reverse("letters:step", args=[carta_na_etapa_3.uuid, 6])
        ).content.decode()

        assert "Jean Dupont" in corpo
        assert "Bruxelas" in corpo
        assert "Confirmo que estes são os meus dados" not in corpo


# ===========================================================================
# 7. A carta comum continua exatamente como antes
# ===========================================================================


class TestRegressaoDaCartaComum:
    def test_a_etapa_3_continua_mostrando_o_perfil(self, auth_client, user, letter):
        avancar_etapas_1_e_2(letter)

        corpo = auth_client.get(
            reverse("letters:step", args=[letter.uuid, 3])
        ).content.decode()

        assert user.full_name in corpo
        assert "Confirmo que estes são os meus dados" in corpo
        assert 'name="host_full_name"' not in corpo

    def test_perfil_incompleto_ainda_bloqueia_carta_comum(self, auth_client, user, letter):
        avancar_etapas_1_e_2(letter)
        user.document_number = ""
        user.save(update_fields=["document_number"])

        resposta = auth_client.post(
            reverse("letters:step", args=[letter.uuid, 3]), {"host_confirm": "on"}
        )

        assert resposta.status_code == 302
        assert resposta.url == reverse("letters:step", args=[letter.uuid, 3])

    def test_grouped_review_de_carta_comum_nao_muda(self, letter):
        """Regressão direta do refactor de `all_fields`/`fields_for_section`."""
        letter.data = {**letter.data, "host_confirm": True}
        letter.save(update_fields=["data"])

        secoes = {s["key"]: s for s in services.grouped_review(letter)}

        assert "anfitriao" in secoes
        rotulos = [item["label"] for item in secoes["anfitriao"]["items"]]
        assert any("meus dados" in str(r) for r in rotulos)
