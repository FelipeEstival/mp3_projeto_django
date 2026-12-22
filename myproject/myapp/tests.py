import os
from pathlib import Path
import tempfile
import time
from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings
from django.urls import reverse
from pytubefix import exceptions as pytube_exceptions

from myapp.download_audio import (
    ResultadoDownload,
    baixar_video,
    formatar_duracao,
    limpar_arquivos_antigos,
    sanitizar_nome_arquivo,
    validar_url_youtube,
)


class DownloadAudioUnitTests(TestCase):
    def test_validar_url_youtube_aceita_urls_validas(self):
        urls_validas = [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "http://youtube.com/watch?v=dQw4w9WgXcQ&t=42s",
            "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ?si=abc123",
            "https://www.youtube.com/shorts/dQw4w9WgXcQ",
            "https://www.youtube.com/embed/dQw4w9WgXcQ",
            "https://www.youtube.com/live/dQw4w9WgXcQ",
        ]
        for url in urls_validas:
            with self.subTest(url=url):
                self.assertTrue(validar_url_youtube(url))

    def test_validar_url_youtube_rejeita_urls_invalidas(self):
        urls_invalidas = [
            "",
            "   ",
            "nao-e-url",
            "https://example.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/",
            "https://www.youtube.com/watch",
            "https://www.youtube.com/watch?v=",
            "https://youtu.be/",
            "ftp://youtube.com/watch?v=dQw4w9WgXcQ",
            "javascript:alert(1)",
        ]
        for url in urls_invalidas:
            with self.subTest(url=url):
                self.assertFalse(validar_url_youtube(url))

    def test_sanitizar_nome_arquivo(self):
        self.assertEqual(
            sanitizar_nome_arquivo('Minha Música: Ao Vivo / 2026?*', "m4a"),
            "Minha Música Ao Vivo 2026.m4a",
        )
        self.assertEqual(sanitizar_nome_arquivo("   ...   ", "m4a"), "audiobaixado.m4a")
        nome_longo = sanitizar_nome_arquivo("a" * 200, "webm")
        self.assertTrue(nome_longo.endswith(".webm"))
        self.assertLessEqual(len(nome_longo), 125)

    def test_formatar_duracao(self):
        self.assertEqual(formatar_duracao(None), "")
        self.assertEqual(formatar_duracao(0), "")
        self.assertEqual(formatar_duracao(65), "1:05")
        self.assertEqual(formatar_duracao(3661), "1:01:01")

    def test_limpar_arquivos_antigos_remove_apenas_expirados(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            diretorio = Path(tmp_dir)
            antigo = diretorio / f"{'a' * 32}.m4a"
            recente = diretorio / f"{'b' * 32}.m4a"
            outro = diretorio / "nao_apagar.txt"

            antigo.write_bytes(b"old")
            recente.write_bytes(b"new")
            outro.write_bytes(b"keep")

            tempo_antigo = time.time() - 7200
            os.utime(antigo, (tempo_antigo, tempo_antigo))
            os.utime(outro, (tempo_antigo, tempo_antigo))

            removidos = limpar_arquivos_antigos(diretorio, max_idade_segundos=3600)

            self.assertEqual(removidos, 1)
            self.assertFalse(antigo.exists())
            self.assertTrue(recente.exists())
            self.assertTrue(outro.exists())

    def test_baixar_video_rejeita_url_invalida_sem_chamar_youtube(self):
        with patch("myapp.download_audio.YouTube") as mock_yt:
            resultado = baixar_video("https://example.com/video")
            self.assertFalse(resultado.sucesso)
            self.assertTrue(resultado.erro)
            mock_yt.assert_not_called()

    def test_baixar_video_sucesso_gera_arquivo_unico_e_metadados(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            with override_settings(MEDIA_ROOT=Path(tmp_dir)):
                mock_stream = MagicMock()
                mock_stream.subtype = "mp4"

                def fake_download(output_path, filename, skip_existing=False):
                    destino = Path(output_path) / filename
                    destino.write_bytes(b"fake-m4a-audio-bytes")
                    return str(destino)

                mock_stream.download.side_effect = fake_download

                mock_yt_instance = MagicMock()
                mock_yt_instance.title = "Música de Teste: Oficial"
                mock_yt_instance.author = "Canal Teste"
                mock_yt_instance.length = 185
                (
                    mock_yt_instance.streams.filter.return_value
                    .order_by.return_value
                    .desc.return_value
                    .first.return_value
                ) = mock_stream

                with patch("myapp.download_audio.YouTube", return_value=mock_yt_instance):
                    resultado = baixar_video("https://www.youtube.com/watch?v=dQw4w9WgXcQ")

                self.assertTrue(resultado.sucesso)
                self.assertEqual(resultado.mime_type, "audio/mp4")
                self.assertEqual(resultado.titulo, "Música de Teste: Oficial")
                self.assertEqual(resultado.autor, "Canal Teste")
                self.assertEqual(resultado.duracao_formatada, "3:05")
                self.assertEqual(resultado.nome_download, "Música de Teste Oficial.m4a")
                self.assertTrue((Path(tmp_dir) / resultado.nome_arquivo).is_file())

    def test_baixar_video_nao_confunde_bot_detection_com_video_indisponivel(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            with override_settings(MEDIA_ROOT=Path(tmp_dir)):
                with patch(
                    "myapp.download_audio.YouTube",
                    side_effect=pytube_exceptions.BotDetection("A0e9nJPtpbc"),
                ):
                    resultado = baixar_video("https://www.youtube.com/watch?v=A0e9nJPtpbc")

                self.assertFalse(resultado.sucesso)
                self.assertIn("bot", resultado.erro.lower())
                self.assertNotIn("indisponível ou foi removido", resultado.erro.lower())

    def test_baixar_video_trata_video_indisponivel_exato(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            with override_settings(MEDIA_ROOT=Path(tmp_dir)):
                with patch(
                    "myapp.download_audio.YouTube",
                    side_effect=pytube_exceptions.VideoUnavailable("A0e9nJPtpbc"),
                ):
                    resultado = baixar_video("https://www.youtube.com/watch?v=A0e9nJPtpbc")

                self.assertFalse(resultado.sucesso)
                self.assertIn("indisponível ou foi removido", resultado.erro.lower())


class ViewsTests(TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_dir.cleanup)
        self.media_root = Path(self.tmp_dir.name)
        self.settings_override = override_settings(MEDIA_ROOT=self.media_root)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

    def test_home_get_renderiza_pagina(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "index.html")

    def test_home_post_vazio_redireciona_com_aviso(self):
        response = self.client.post(reverse("home"), {"url_digitada": "   "}, follow=True)
        self.assertRedirects(response, reverse("home"))
        mensagens = [str(m) for m in response.context["messages"]]
        self.assertTrue(any("informe uma URL" in msg for msg in mensagens))

    def test_home_post_erro_preserva_url_e_exibe_mensagem(self):
        falha = ResultadoDownload(sucesso=False, erro="URL inválida.")
        with patch("myapp.views.baixar_video", return_value=falha):
            response = self.client.post(
                reverse("home"),
                {"url_digitada": "https://example.com/foo"},
                follow=True,
            )

        self.assertRedirects(response, reverse("home"))
        self.assertEqual(response.context["url_digitada"], "https://example.com/foo")
        mensagens = [str(m) for m in response.context["messages"]]
        self.assertIn("URL inválida.", mensagens)

    def test_home_post_sucesso_usa_prg_e_exibe_audio(self):
        nome_arquivo = f"{'c' * 32}.m4a"
        (self.media_root / nome_arquivo).write_bytes(b"0123456789")

        sucesso = ResultadoDownload(
            sucesso=True,
            nome_arquivo=nome_arquivo,
            nome_download="Teste.m4a",
            mime_type="audio/mp4",
            titulo="Teste",
            autor="Autor",
            duracao_formatada="2:10",
        )
        with patch("myapp.views.baixar_video", return_value=sucesso):
            response = self.client.post(
                reverse("home"),
                {"url_digitada": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
                follow=True,
            )

        self.assertRedirects(response, reverse("home"))
        self.assertEqual(response.context["audio_baixado"]["nome_arquivo"], nome_arquivo)
        self.assertContains(response, "Download realizado com sucesso!")
        self.assertContains(response, "Teste")
        self.assertContains(
            response,
            reverse("servir_audio", kwargs={"nome_arquivo": nome_arquivo}),
        )
        self.assertContains(
            response,
            reverse("baixar_arquivo", kwargs={"nome_arquivo": nome_arquivo}),
        )

    def test_servir_audio_completo_e_range(self):
        nome_arquivo = f"{'d' * 32}.m4a"
        conteudo = b"0123456789abcdef"
        (self.media_root / nome_arquivo).write_bytes(conteudo)

        url = reverse("servir_audio", kwargs={"nome_arquivo": nome_arquivo})

        resp_full = self.client.get(url)
        self.assertEqual(resp_full.status_code, 200)
        self.assertEqual(resp_full["Accept-Ranges"], "bytes")
        self.assertEqual(b"".join(resp_full.streaming_content), conteudo)
        resp_full.close()

        resp_range = self.client.get(url, HTTP_RANGE="bytes=2-5")
        self.assertEqual(resp_range.status_code, 206)
        self.assertEqual(resp_range["Content-Range"], f"bytes 2-5/{len(conteudo)}")
        self.assertEqual(b"".join(resp_range.streaming_content), b"2345")
        resp_range.close()

    def test_servir_audio_bloqueia_nome_invalido(self):
        url = reverse("servir_audio", kwargs={"nome_arquivo": "settings.py"})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_baixar_arquivo_retorna_anexo(self):
        nome_arquivo = f"{'e' * 32}.m4a"
        (self.media_root / nome_arquivo).write_bytes(b"audio-data")

        sucesso = ResultadoDownload(
            sucesso=True,
            nome_arquivo=nome_arquivo,
            nome_download="Minha Musica.m4a",
            mime_type="audio/mp4",
            titulo="Minha Musica",
        )
        with patch("myapp.views.baixar_video", return_value=sucesso):
            self.client.post(
                reverse("home"),
                {"url_digitada": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
            )

        url = reverse("baixar_arquivo", kwargs={"nome_arquivo": nome_arquivo})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn("Minha Musica.m4a", response["Content-Disposition"])
        self.assertEqual(b"".join(response.streaming_content), b"audio-data")
        response.close()
