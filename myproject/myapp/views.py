from pathlib import Path
import re

from django.conf import settings
from django.contrib import messages
from django.http import FileResponse, Http404, HttpResponse, StreamingHttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from .download_audio import AUDIO_FILENAME_RE, baixar_video

RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")
CONTENT_TYPE_BY_EXT = {
    ".m4a": "audio/mp4",
    ".webm": "audio/webm",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
}
STREAM_CHUNK_SIZE = 64 * 1024


def _resolver_caminho_audio(nome_arquivo: str) -> Path | None:
    """Valida o nome do arquivo e garante que o caminho permanece dentro de MEDIA_ROOT."""
    if not nome_arquivo or not AUDIO_FILENAME_RE.fullmatch(nome_arquivo):
        return None

    media_root = Path(settings.MEDIA_ROOT).resolve()
    caminho = (media_root / nome_arquivo).resolve()

    if caminho.parent != media_root or not caminho.is_file():
        return None

    return caminho


def _iterar_intervalo(caminho: Path, inicio: int, tamanho: int):
    """Lê um intervalo específico de bytes do arquivo em blocos."""
    restante = tamanho
    with caminho.open("rb") as arquivo:
        arquivo.seek(inicio)
        while restante > 0:
            bloco = arquivo.read(min(STREAM_CHUNK_SIZE, restante))
            if not bloco:
                break
            restante -= len(bloco)
            yield bloco


@require_http_methods(["GET", "POST"])
def home(request):
    if request.method == "POST":
        url_digitada = request.POST.get("url_digitada", "").strip()

        if not url_digitada:
            request.session.pop("url_digitada", None)
            messages.warning(request, "Por favor, informe uma URL do YouTube.")
            return redirect("home")

        resultado = baixar_video(url_digitada)

        if resultado.sucesso:
            request.session["ultimo_audio"] = resultado.to_session_dict()
            request.session.pop("url_digitada", None)
            messages.success(request, "Download realizado com sucesso!")
        else:
            request.session["url_digitada"] = url_digitada
            messages.error(request, resultado.erro or "Não foi possível realizar o download.")

        return redirect("home")

    url_digitada = request.session.pop("url_digitada", "")
    audio_baixado = request.session.get("ultimo_audio")

    if audio_baixado:
        if not _resolver_caminho_audio(audio_baixado.get("nome_arquivo", "")):
            request.session.pop("ultimo_audio", None)
            audio_baixado = None

    context = {
        "url_digitada": url_digitada,
        "audio_baixado": audio_baixado,
    }
    return render(request, "index.html", context)


@require_GET
def servir_audio(request, nome_arquivo: str):
    """Serve o arquivo de áudio com suporte a HTTP Range (seek em todos os navegadores)."""
    caminho = _resolver_caminho_audio(nome_arquivo)
    if caminho is None:
        raise Http404("Áudio não encontrado.")

    tamanho_arquivo = caminho.stat().st_size
    content_type = CONTENT_TYPE_BY_EXT.get(caminho.suffix.lower(), "application/octet-stream")
    range_header = request.headers.get("Range", "").strip()

    if range_header:
        match = RANGE_RE.fullmatch(range_header)
        if not match:
            response = HttpResponse(status=416)
            response["Content-Range"] = f"bytes */{tamanho_arquivo}"
            return response

        inicio_str, fim_str = match.groups()
        if inicio_str == "" and fim_str == "":
            response = HttpResponse(status=416)
            response["Content-Range"] = f"bytes */{tamanho_arquivo}"
            return response

        if inicio_str == "":
            sufixo = int(fim_str)
            if sufixo <= 0:
                response = HttpResponse(status=416)
                response["Content-Range"] = f"bytes */{tamanho_arquivo}"
                return response
            inicio = max(tamanho_arquivo - sufixo, 0)
            fim = tamanho_arquivo - 1
        else:
            inicio = int(inicio_str)
            fim = int(fim_str) if fim_str else tamanho_arquivo - 1

        if inicio >= tamanho_arquivo or fim < inicio:
            response = HttpResponse(status=416)
            response["Content-Range"] = f"bytes */{tamanho_arquivo}"
            return response

        fim = min(fim, tamanho_arquivo - 1)
        tamanho_conteudo = fim - inicio + 1

        response = StreamingHttpResponse(
            _iterar_intervalo(caminho, inicio, tamanho_conteudo),
            status=206,
            content_type=content_type,
        )
        response["Content-Length"] = str(tamanho_conteudo)
        response["Content-Range"] = f"bytes {inicio}-{fim}/{tamanho_arquivo}"
        response["Accept-Ranges"] = "bytes"
        return response

    response = FileResponse(caminho.open("rb"), content_type=content_type)
    response["Content-Length"] = str(tamanho_arquivo)
    response["Accept-Ranges"] = "bytes"
    return response


@require_GET
def baixar_arquivo(request, nome_arquivo: str):
    """Força o download do áudio com o nome amigável baseado no título do vídeo."""
    caminho = _resolver_caminho_audio(nome_arquivo)
    if caminho is None:
        raise Http404("Áudio não encontrado.")

    ultimo_audio = request.session.get("ultimo_audio") or {}
    if ultimo_audio.get("nome_arquivo") == nome_arquivo and ultimo_audio.get("nome_download"):
        nome_download = ultimo_audio["nome_download"]
    else:
        nome_download = f"audiobaixado{caminho.suffix}"

    content_type = CONTENT_TYPE_BY_EXT.get(caminho.suffix.lower(), "application/octet-stream")
    return FileResponse(
        caminho.open("rb"),
        as_attachment=True,
        filename=nome_download,
        content_type=content_type,
    )
