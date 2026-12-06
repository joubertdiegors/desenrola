"""
Fechar o cadastro de clientes novos -- Sistema > `signup_disabled`.

O QUE ESTA SUÍTE EXISTE PARA IMPEDIR
------------------------------------
1. **Que só o botão suma.** Esconder o link não protege a rota: quem
   digita `/accounts/signup/` direto precisa encontrar a mesma porta
   fechada -- isso é testado em `apps/accounts/tests/test_views.py`,
   que cobre o lado da VIEW. Esta suíte cobre o lado do TEMPLATE: todo
   ponto do site que levava ao cadastro.
2. **Que algum botão fique esquecido.** "Criar minha conta" aparece em
   até onze lugares (barra de navegação, duas vezes; tela de entrar;
   e até sete desenhos de banner da Home, mais a faixa de chamada do
   fim da página) -- todos precisam obedecer a mesma bandeira.
3. **Que fechar o cadastro feche a porta de ENTRAR.** `login` nunca
   depende de `signup_disabled`: quem já tem conta não é afetado.
4. **Que o padrão mude o comportamento de hoje.** `signup_disabled`
   nasce `False` -- instalar a novidade não esconde nada até alguém
   ligar a chave.
"""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client
from django.urls import reverse

from apps.content.models import SiteSettings

pytestmark = pytest.mark.django_db

HOME = reverse("core:home")
LOGIN = reverse("accounts:login")
TELA_SISTEMA = reverse("backoffice:system")
CRIAR_CONTA = "Criar minha conta"


def config():
    return SiteSettings.load()


def fechar():
    atual = config()
    atual.signup_disabled = True
    atual.save(update_fields=["signup_disabled"])
    return atual


@pytest.fixture
def editora(db):
    """Entra no Backoffice E pode mudar as configurações -- mesma fixture de test_sistema.py."""
    pessoa = get_user_model().objects.create_user(
        email="editora2@mail.com", password="x", full_name="Clara Dias"
    )
    for app_label, codename in (
        ("core", "access_backoffice"),
        ("content", "change_sitesettings"),
    ):
        pessoa.user_permissions.add(
            Permission.objects.get(content_type__app_label=app_label, codename=codename)
        )
    return get_user_model().objects.get(pk=pessoa.pk)


@pytest.fixture
def cliente(editora):
    c = Client()
    c.force_login(editora)
    return c


class TestPadrao:
    def test_por_padrao_o_botao_aparece_na_home(self, client):
        corpo = client.get(HOME).content.decode()

        assert CRIAR_CONTA in corpo
        assert f'href="{reverse("accounts:signup")}"' in corpo

    def test_por_padrao_o_botao_aparece_na_barra(self, client):
        corpo = client.get(HOME).content.decode()

        assert corpo.count(f'href="{reverse("accounts:signup")}"') >= 1

    def test_por_padrao_a_tela_de_entrar_oferece_o_link(self, client):
        corpo = client.get(LOGIN).content.decode()

        assert CRIAR_CONTA in corpo


class TestFechado:
    def test_a_home_deixa_de_oferecer_o_botao(self, client):
        fechar()

        corpo = client.get(HOME).content.decode()

        assert f'href="{reverse("accounts:signup")}"' not in corpo

    def test_a_tela_de_entrar_deixa_de_oferecer_o_link(self, client):
        fechar()

        corpo = client.get(LOGIN).content.decode()

        assert "Criar minha conta" not in corpo
        assert "Não tem conta?" not in corpo

    def test_a_tela_de_entrar_continua_funcionando(self, client, user):
        """Fechar cadastro não é fechar login."""
        from conftest import SENHA

        fechar()

        corpo = client.get(LOGIN).content.decode()
        assert 'name="username"' in corpo
        assert 'name="password"' in corpo

        resposta = client.post(LOGIN, {"username": user.email, "password": SENHA})
        assert resposta.status_code == 302

    def test_reabrir_devolve_o_botao(self, client):
        atual = fechar()
        assert "Criar minha conta" not in client.get(LOGIN).content.decode()

        atual.signup_disabled = False
        atual.save(update_fields=["signup_disabled"])

        assert "Criar minha conta" in client.get(LOGIN).content.decode()


class TestTelaDeSistema:
    def test_o_campo_aparece_na_tela(self, cliente):
        corpo = cliente.get(TELA_SISTEMA).content.decode()

        assert "Encerrar o cadastro de clientes novos" in corpo
        assert 'name="signup_disabled"' in corpo
