from dataclasses import dataclass
import logging
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urlparse
import uuid

from django.conf import settings
from pytubefix import YouTube
from pytubefix import exceptions as pytube_exceptions

logger = logging.getLogger(__name__)

YOUTUBE_HOSTS = frozenset({
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
})

SUBTYPE_MAP = {
    "mp4": ("m4a", "audio/mp4"),
    "m4a": ("m4a", "audio/mp4"),
    "webm": ("webm", "audio/webm"),
    "mpeg": ("mp3", "audio/mpeg"),
    "mp3": ("mp3", "audio/mpeg"),
    "ogg": ("ogg", "audio/ogg"),
}

AUDIO_FILENAME_RE = re.compile(r"^[a-f0-9]{32}\.(m4a|webm|mp3|ogg)$")
INVALID_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass(frozen=True)
class ResultadoDownload:
    sucesso: bool
    nome_arquivo: str = ""
    nome_download: str = ""
    mime_type: str = "audio/mp4"
    titulo: str = ""
    autor: str = ""
    duracao_formatada: str = ""
    erro: str = ""

    def to_session_dict(self) -> dict[str, str]:
        return {
            "nome_arquivo": self.nome_arquivo,
            "nome_download": self.nome_download,
            "mime_type": self.mime_type,
            "titulo": self.titulo,
            "autor": self.autor,
            "duracao_formatada": self.duracao_formatada,
        }


def validar_url_youtube(url: str) -> bool:
    """Valida se a string informada é uma URL de vídeo válida do YouTube."""
    if not url or not isinstance(url, str):
        return False

    url_limpa = url.strip()
    if not url_limpa:
        return False

    try:
        parsed = urlparse(url_limpa)
    except ValueError:
        return False

    if parsed.scheme not in {"http", "https"}:
        return False

    host = (parsed.hostname or "").lower()
    if host not in YOUTUBE_HOSTS:
        return False

    path_parts = [parte for parte in parsed.path.split("/") if parte]

    if host in {"youtu.be", "www.youtu.be"}:
        return len(path_parts) >= 1 and bool(path_parts[0])

    if parsed.path == "/watch":
        video_ids = parse_qs(parsed.query).get("v", [])
        return any(video_id.strip() for video_id in video_ids)

    if len(path_parts) >= 2 and path_parts[0] in {"shorts", "embed", "live", "v"}:
        return bool(path_parts[1].strip())

    return False


def sanitizar_nome_arquivo(titulo: str, extensao: str) -> str:
    """Gera um nome de arquivo seguro e legível a partir do título do vídeo."""
    extensao_limpa = extensao.lstrip(".").lower() or "m4a"
    nome_base = INVALID_FILENAME_CHARS_RE.sub("", titulo or "")
    nome_base = re.sub(r"\s+", " ", nome_base).strip(" .")
    if len(nome_base) > 120:
        nome_base = nome_base[:120].rstrip(" .")
    if not nome_base:
        nome_base = "audiobaixado"
    return f"{nome_base}.{extensao_limpa}"


def formatar_duracao(segundos: int | None) -> str:
    """Formata a duração em segundos como MM:SS ou HH:MM:SS."""
    if not segundos or segundos <= 0:
        return ""
    total = int(segundos)
    horas, resto = divmod(total, 3600)
    minutos, segs = divmod(resto, 60)
    if horas > 0:
        return f"{horas}:{minutos:02d}:{segs:02d}"
    return f"{minutos}:{segs:02d}"


def limpar_arquivos_antigos(diretorio: Path, max_idade_segundos: int | None = None) -> int:
    """Remove arquivos de áudio gerados anteriormente que excedam o tempo limite."""
    if not diretorio.exists():
        return 0

    if max_idade_segundos is None:
        max_idade_segundos = getattr(settings, "AUDIO_MAX_AGE_SECONDS", 3600)

    limite = time.time() - max_idade_segundos
    removidos = 0

    for item in diretorio.iterdir():
        if not item.is_file() or not AUDIO_FILENAME_RE.fullmatch(item.name):
            continue
        try:
            if item.stat().st_mtime < limite:
                item.unlink()
                removidos += 1
        except OSError:
            logger.warning("Não foi possível remover arquivo antigo: %s", item.name)

    return removidos


def _erro_amigavel(erro: Exception) -> str:
    """Traduz exceções conhecidas do pytubefix para mensagens claras em português."""
    # Ordem importa: várias exceções específicas do pytubefix herdam de VideoUnavailable.
    mapa_excecoes = (
        (
            "BotDetection",
            "O YouTube bloqueou a requisição por detecção de bot. "
            "Atualize o pytubefix (pip install --upgrade pytubefix) ou tente novamente mais tarde.",
        ),
        (
            "PoTokenRequired",
            "O YouTube exigiu verificação adicional (PO Token) para esta requisição. "
            "Atualize o pytubefix (pip install --upgrade pytubefix) ou tente novamente mais tarde.",
        ),
        ("LoginRequired", "Este vídeo exige login no YouTube para ser acessado."),
        ("MembersOnly", "Este vídeo é exclusivo para membros do canal."),
        ("VideoPrivate", "Este vídeo é privado e não pode ser baixado."),
        ("AgeRestrictedError", "Este vídeo possui restrição de idade e não pode ser baixado."),
        ("AgeCheckRequiredError", "Este vídeo possui restrição de idade e não pode ser baixado."),
        ("AgeCheckRequiredAccountError", "Este vídeo possui restrição de idade e exige conta verificada."),
        ("VideoRegionBlocked", "Este vídeo está bloqueado para a sua região."),
        ("VideoBlockedByCopyright", "Este vídeo está bloqueado por direitos autorais."),
        ("LiveStreamError", "Transmissões ao vivo não são suportadas para download."),
        ("LiveStreamOffline", "Esta transmissão ao vivo está offline."),
        ("LiveStreamEnded", "Esta transmissão ao vivo já foi encerrada e não possui gravação disponível."),
        ("VideoRemovedByUploader", "Este vídeo foi removido pelo autor."),
        ("VideoRemovedByYouTubeForViolatingTOS", "Este vídeo foi removido pelo YouTube."),
        ("AccountTerminated", "O canal deste vídeo foi encerrado."),
        (
            "RegexMatchError",
            "Não foi possível interpretar a resposta do YouTube. "
            "Atualize o pytubefix (pip install --upgrade pytubefix) e tente novamente.",
        ),
        (
            "ExtractError",
            "Não foi possível extrair os dados de áudio do YouTube. "
            "Atualize o pytubefix (pip install --upgrade pytubefix) e tente novamente.",
        ),
    )

    for nome_cls, mensagem in mapa_excecoes:
        cls = getattr(pytube_exceptions, nome_cls, None)
        if cls is not None and isinstance(erro, cls):
            return mensagem

    video_unavailable_cls = getattr(pytube_exceptions, "VideoUnavailable", None)
    if video_unavailable_cls is not None and type(erro) is video_unavailable_cls:
        return "Este vídeo está indisponível ou foi removido."

    return "Não foi possível realizar o download. Verifique a URL ou tente novamente."


def baixar_video(url: str) -> ResultadoDownload:
    """Baixa apenas a faixa de áudio de um vídeo do YouTube e retorna os metadados."""
    url_limpa = (url or "").strip()
    if not validar_url_youtube(url_limpa):
        return ResultadoDownload(
            sucesso=False,
            erro="Informe uma URL válida de um vídeo do YouTube (ex: https://www.youtube.com/watch?v=...).",
        )

    diretorio = Path(settings.MEDIA_ROOT)
    diretorio.mkdir(parents=True, exist_ok=True)
    limpar_arquivos_antigos(diretorio)

    try:
        yt = YouTube(url_limpa)

        # Prefere streams MP4/M4A pela maior compatibilidade entre navegadores (incluindo Safari)
        audio = (
            yt.streams.filter(only_audio=True, subtype="mp4")
            .order_by("abr")
            .desc()
            .first()
        )
        if not audio:
            audio = yt.streams.get_audio_only()

        if not audio:
            return ResultadoDownload(
                sucesso=False,
                erro="Nenhum stream de áudio disponível para este vídeo.",
            )

        subtype = (getattr(audio, "subtype", None) or "mp4").lower()
        extensao, mime_type = SUBTYPE_MAP.get(subtype, ("m4a", "audio/mp4"))
        nome_arquivo = f"{uuid.uuid4().hex}.{extensao}"

        caminho_baixado = audio.download(
            output_path=str(diretorio),
            filename=nome_arquivo,
            skip_existing=False,
        )

        caminho_final = Path(caminho_baixado) if caminho_baixado else diretorio / nome_arquivo
        if not caminho_final.is_file() or caminho_final.stat().st_size == 0:
            if caminho_final.is_file():
                caminho_final.unlink(missing_ok=True)
            return ResultadoDownload(
                sucesso=False,
                erro="O download foi concluído, mas o arquivo de áudio está vazio.",
            )

        titulo = (getattr(yt, "title", None) or "Áudio do YouTube").strip()
        autor = (getattr(yt, "author", None) or "").strip()
        duracao_formatada = formatar_duracao(getattr(yt, "length", None))
        nome_download = sanitizar_nome_arquivo(titulo, extensao)

        return ResultadoDownload(
            sucesso=True,
            nome_arquivo=caminho_final.name,
            nome_download=nome_download,
            mime_type=mime_type,
            titulo=titulo,
            autor=autor,
            duracao_formatada=duracao_formatada,
        )
    except Exception as erro:
        logger.exception("Falha ao baixar áudio da URL '%s': %s", url_limpa, erro)
        return ResultadoDownload(sucesso=False, erro=_erro_amigavel(erro))
